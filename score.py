"""Step 2: score every account and give it a tier. Rules only, no AI.

Run:  python score.py            (writes scores and tiers to Accounts)
      python score.py --dry-run  (prints results, writes nothing)

Reads Accounts, Signals and People. Writes only fit_score, timing_score, total_score,
tier, score_flags (and last_updated on rows whose scores changed). Weights live in config.py.
Unknown values score 0, never guessed. Timing decays, so re-run weekly.
"""

import argparse
import datetime
import re
from collections import Counter

import config
import sheet
from build_universe import same

TODAY = datetime.date.today()
SCORE_FIELDS = ["fit_score", "timing_score", "total_score", "tier", "score_flags"]
CLOSE_TRIGGERS = {"first_close", "second_close"}
FUND_EVENTS = {"fund_launch", "new_vehicle", "first_close", "second_close", "final_close"}
ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8,
         "ix": 9, "x": 10}


def number(value):
    """Sheet value -> float, or None when blank / not a number."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fund_number_from_text(value):
    """'2', 'II', 'Fund III' -> 2, 2, 3; anything else -> None."""
    text = str(value or "").strip().lower()
    if not text:
        return None
    if number(text) is not None:
        return int(float(text))
    last = text.split()[-1]
    return ROMAN.get(last)


def signals_by_account():
    """Usable signals per account, newest first. needs_review signals are not trusted."""
    _, rows = sheet.read_tab("Signals")
    out = {}
    for s in rows:
        if s.get("match_status") == "needs_review" or not s.get("account_id"):
            continue
        out.setdefault(s["account_id"], []).append(s)
    # Newest first. On the same date a final close sorts after any other event, so
    # outlets disagreeing about one event never knock a raising firm out of the tiers.
    for sigs in out.values():
        sigs.sort(key=lambda s: (str(s.get("event_date") or ""),
                                 s.get("trigger_type") != "final_close"), reverse=True)
    return out


def accounts_with_ir_staff():
    _, people = sheet.read_tab("People")
    ids = set()
    for p in people:
        title = str(p.get("title") or "")
        if any(w in title.lower() for w in config.IR_TITLE_WORDS) or any(
                re.search(rf"\b{a}\b", title) for a in config.IR_TITLE_ABBREVIATIONS):
            ids.add(p["account_id"])
    return ids


def fund_number(account, signals):
    """The fund being raised: newest signal that states it, else funds_closed + 1
    when PitchBook shows a fund open. Otherwise unknown (None)."""
    for s in signals:
        n = fund_number_from_text(s.get("fund_number"))
        if n:
            return n
    open_funds, closed = number(account.get("open_funds")), number(account.get("funds_closed"))
    if open_funds and open_funds >= 1 and closed is not None:
        return int(closed) + 1
    return None


def fit_score(account, signals, ir_accounts):
    score = 0
    n = fund_number(account, signals)
    if n is not None:
        score += config.FIT_FUND_II_PLUS if n >= 2 else config.FIT_FUND_I

    country = account.get("hq_country", "")
    # All in-scope European countries score the same, Italy and Spain included.
    if account.get("sub_region") in config.REGIONS or country in config.EUROPE_COUNTRIES \
            or country in config.EXTRA_COUNTRIES:
        score += config.FIT_GEO_EUROPE
    elif country in config.US_COUNTRIES:
        score += config.FIT_GEO_US

    if account["account_id"] in ir_accounts:
        score += config.FIT_IR_STAFF

    # Tie-breakers: an actively investing firm with a real team.
    investments = number(account.get("investments_12m"))
    if investments and investments > 0:
        score += config.TB_INVESTED_LAST_12M
    team = number(account.get("investment_professionals"))
    if team is not None and team >= config.TB_TEAM_MIN:
        score += config.TB_TEAM_SIZE
    return score


def years_since_last_close(account):
    try:
        closed = datetime.date.fromisoformat(str(account.get("last_closed_fund_close_date"))[:10])
    except ValueError:
        return None
    return (TODAY - closed).days / 365.25


def open_fund_freshness(account):
    """(timing adjustment, flag) for a PitchBook open fund, judged by the last close.

    Funds come roughly every 3 years, so an open fund 2-4 years after the last close
    is very likely a live raise; 5+ years after suggests PitchBook's "open" is stale.
    """
    open_funds = number(account.get("open_funds"))
    age = years_since_last_close(account)
    if not open_funds or open_funds < 1 or age is None:
        return 0, ""
    if age >= config.TB_STALE_MIN_YEARS:
        return config.TB_OPEN_FUND_STALE, "verify"
    if config.TB_FRESH_MIN_YEARS <= age <= config.TB_FRESH_MAX_YEARS:
        return config.TB_OPEN_FUND_FRESH, ""
    return 0, ""


def months_ago(iso_date):
    try:
        return (TODAY - datetime.date.fromisoformat(str(iso_date)[:10])).days / 30.44
    except ValueError:
        return None


def timing_score(account, signals):
    """Returns (score, final_closed). most_likely_fundraising deliberately scores 0."""
    fund_events = [s for s in signals if s.get("trigger_type") in FUND_EVENTS]
    if fund_events and fund_events[0]["trigger_type"] == "final_close":
        return 0, True  # raise finished; the next fund is years away

    closes = [s for s in fund_events if s["trigger_type"] in CLOSE_TRIGGERS]
    if closes:
        age = months_ago(closes[0].get("event_date"))
        if age is not None and age <= 6:
            return config.TIMING_CLOSE_0_6_MONTHS, False
        if age is not None and age <= 12:
            return config.TIMING_CLOSE_6_12_MONTHS, False
        return 0, False

    open_funds = number(account.get("open_funds"))
    if (open_funds and open_funds >= 1) or account.get("status") == "raising_now":
        return config.TIMING_FUND_OPEN, False
    if account.get("status") == "likely_raising_soon":
        return config.TIMING_LIKELY_SOON, False
    return 0, False


def tier_for(total, timing):
    if total >= config.TIER_A_MIN_TOTAL and timing >= config.TIER_A_MIN_TIMING:
        return "A"
    if total >= config.TIER_B_MIN_TOTAL:
        return "B"
    return "C"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    run(dry_run=args.dry_run)


def run(dry_run=False, report=True):
    """Score every account; returns {account_id: tier} after scoring.

    report=False skips the long printout (monitor.py prints its own digest).
    """
    header, accounts = sheet.read_tab("Accounts")
    signals = signals_by_account()
    ir_accounts = accounts_with_ir_staff()

    changed = 0
    final_closed = 0
    for acc in accounts:
        before = {f: acc.get(f, "") for f in SCORE_FIELDS}
        if acc.get("status") == "excluded":
            new = {f: "" for f in SCORE_FIELDS}  # excluded rows get no scores or tier
        else:
            sigs = signals.get(acc["account_id"], [])
            fit = fit_score(acc, sigs, ir_accounts)
            timing, is_final = timing_score(acc, sigs)
            adjust, flag = (0, "") if is_final else open_fund_freshness(acc)
            timing += adjust
            total = fit + timing
            final_closed += is_final
            new = {"fit_score": fit, "timing_score": timing, "total_score": total,
                   "tier": "" if is_final else tier_for(total, timing),
                   "score_flags": flag}
        if any(not same(before[f], new[f]) for f in SCORE_FIELDS):
            acc.update(new)
            acc["last_updated"] = TODAY.isoformat()
            changed += 1

    scored = [a for a in accounts if a.get("status") != "excluded"]
    if not report:
        _write(header, accounts, changed, dry_run, quiet=True)
        return {a["account_id"]: a.get("tier", "") for a in accounts}
    tiers = Counter(a["tier"] or "(none)" for a in scored)
    print(f"Accounts: {len(accounts)}; scored: {len(scored)}; "
          f"excluded (no score): {len(accounts) - len(scored)}")
    print(f"Signals used: {sum(len(s) for s in signals.values())}; "
          f"firms with IR staff: {len(ir_accounts)}; final-closed (no tier): {final_closed}")
    print("\nTier counts:")
    for t in ["A", "B", "C", "(none)"]:
        print(f"  {t:7} {tiers.get(t, 0)}")
    print("\nScore spread (total -> firms):",
          dict(sorted(Counter(a["total_score"] for a in scored).items(), reverse=True)))

    top = sorted((a for a in scored if a["tier"] == "A"),
                 key=lambda a: (-a["total_score"], -a["timing_score"], a["firm_name"].lower()))
    print(f"\nTop 30 Tier A (of {len(top)}):")
    print(f'  {"#":>2}  {"firm":32} {"country":14} {"fund":>4} {"fit":>4} {"timing":>6} '
          f'{"total":>5} {"inv12m":>6} {"team":>4}  last close')
    for i, a in enumerate(top[:30], 1):
        n = fund_number(a, signals.get(a["account_id"], []))
        print(f'  {i:>2}  {a["firm_name"][:32]:32} {a["hq_country"][:14]:14} '
              f'{n or "?":>4} {a["fit_score"]:>4} {a["timing_score"]:>6} {a["total_score"]:>5} '
              f'{str(a.get("investments_12m", "")):>6} {str(a.get("investment_professionals", "")):>4}  '
              f'{a.get("last_closed_fund_close_date", "")}')
    print(f"\nFlagged verify (open fund, last close {config.TB_STALE_MIN_YEARS}+ years ago): "
          f'{sum(1 for a in scored if a.get("score_flags") == "verify")}')

    _write(header, accounts, changed, dry_run)
    return {a["account_id"]: a.get("tier", "") for a in accounts}


def _write(header, accounts, changed, dry_run, quiet=False):
    if dry_run:
        message = "Dry run: nothing written."
    elif changed:
        sheet.write_tab("Accounts", header, accounts)
        message = "Accounts tab written."
    else:
        message = "Nothing changed; Sheet not touched."
    if not quiet:
        print(f"\nRows with changed scores: {changed}")
        print(message)


if __name__ == "__main__":
    main()
