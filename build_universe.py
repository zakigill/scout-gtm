"""Step 1: build the Accounts tab from the PitchBook seed export.

Run:  python build_universe.py            (writes to the Sheet)
      python build_universe.py --dry-run  (prints what would change, writes nothing)

Safe to re-run: rows are keyed on account_id, existing rows are updated in place,
and a row's last_updated only moves when something in it actually changed.
"""

import argparse
import datetime
import re
from collections import Counter

import pandas as pd

import config
import review
import sheet
from matching import domain_from_email, match_firm, normalise_domain, normalise_name

TODAY = datetime.date.today()

# Columns this script owns: refreshed from PitchBook on every run.
SEED_FIELDS = [
    "firm_name", "hq_country", "sub_region", "open_funds", "funds_closed",
    "last_closed_fund_name", "last_closed_fund_close_date", "last_closed_fund_size_m",
    "median_fund_size_m", "most_likely_fundraising", "stage_focus", "sector_focus",
    "investment_professionals", "investments_12m",
]
# Columns set only when a row is first created. Later steps (scoring, the signal
# monitor, enrichment) own them afterwards, so a re-run must not reset them.
NEW_ROW_DEFAULTS = {
    "first_source": "pitchbook_seed",
    "needs_enrichment": "no",
    "signal_count": 0,
}


def load_pitchbook():
    df = pd.read_excel(
        config.PITCHBOOK_EXPORT,
        sheet_name=config.PITCHBOOK_SHEET,
        header=config.PITCHBOOK_HEADER_ROW - 1,
        dtype=str,
    )
    # The last rows are a blank line and a PitchBook copyright note.
    return df[df["Investors"].notna() & df["Investor ID"].notna()]


def is_in_icp(row):
    if row["Primary Investor Type"] not in config.INVESTOR_TYPES:
        return False
    if row["HQ Global Sub Region"] not in config.REGIONS \
            and row["HQ Country/Territory/Region"] not in config.EXTRA_COUNTRIES:
        return False
    status = row["Investor Status"] if isinstance(row["Investor Status"], str) else ""
    return not any(word in status.lower() for word in config.DEAD_STATUS_WORDS)


def clean(value):
    return "" if pd.isna(value) else str(value).strip()


def to_number(value):
    """PitchBook text -> int or float (2 dp); blank stays blank, never guessed."""
    text = clean(value)
    if not text:
        return ""
    num = round(float(text), 2)
    return int(num) if num.is_integer() else num


def to_iso_date(value):
    text = clean(value)
    return text[:10] if text else ""


def years_since(iso_date):
    if not iso_date:
        return None
    return (TODAY - datetime.date.fromisoformat(iso_date)).days / 365.25


def seed_status(account):
    """Raising status from PitchBook fund data alone (before exclusions)."""
    if account["open_funds"] not in ("", 0):
        return "raising_now"
    age = years_since(account["last_closed_fund_close_date"])
    if age is not None and config.NEXT_FUND_MIN_YEARS <= age <= config.NEXT_FUND_MAX_YEARS:
        return "likely_raising_soon"
    return "not_raising"


def account_from_pitchbook(row):
    return {
        "account_id": f"pb_{clean(row['Investor ID'])}",
        "firm_name": clean(row["Investors"]),
        "website_domain": normalise_domain(clean(row["Website"]))
        or domain_from_email(clean(row["HQ Email"])),
        "hq_country": clean(row["HQ Country/Territory/Region"]),
        "sub_region": clean(row["HQ Global Sub Region"]),
        "open_funds": to_number(row["# Funds Open"]),
        "funds_closed": to_number(row["# Funds Closed"]),
        "last_closed_fund_name": clean(row["Last Closed Fund Name"]),
        "last_closed_fund_close_date": to_iso_date(row["Last Closed Fund Close Date"]),
        "last_closed_fund_size_m": to_number(row["Last Closed Fund Size"]),
        "median_fund_size_m": to_number(row["Median Fund Size"]),
        "most_likely_fundraising": clean(row["Most Likely Fundraising"]).lower(),
        "stage_focus": clean(row["Preferred Investment Types"]),
        "sector_focus": clean(row["Preferred Verticals"]),
        "investment_professionals": to_number(row["# of Investment Professionals"]),
        "investments_12m": to_number(row["Investments in the last 12 months"]),
    }


def load_exclusions():
    _, rows = sheet.read_tab("Exclusions")
    return [
        {"norm": normalise_name(r["firm_name"]),
         "domain": normalise_domain(r.get("website_domain", "")),
         "record": r}
        for r in rows if r.get("firm_name")
    ]


def exclusion_for(account, exclusions, decided=None, pending=None):
    """Return excluded_reason text, or '' if the firm is not excluded.

    decided: {review_id: Review row} with Zaki's decisions on possible matches.
    pending: list that collects new Review items for unsure matches.
    """
    status, rec = match_firm(account["firm_name"], account["website_domain"], exclusions)
    if status == "matched":
        return rec["reason"]
    if status != "needs_review":
        return ""

    rid = review.review_id(review.EXCLUSION_MATCH, account["firm_name"], rec["firm_name"])
    decision = (decided or {}).get(rid, {}).get("decision", "")
    if decision == "same as possible match":
        return rec["reason"]
    if decision == "approve as new firm":
        return ""
    if decision == "not a VC":
        return "not a VC"
    # Undecided or "ignore": keep it out of outreach. Contacting a customer or
    # Francesca's pipeline by mistake costs more than skipping one prospect.
    if pending is not None and not decision:
        pending.append({
            "type": review.EXCLUSION_MATCH,
            "firm_name": account["firm_name"],
            "account_id": account["account_id"],
            "possible_match": rec["firm_name"],
            "reason": f"Name close to an Exclusions row ({rec['reason']})",
            "source_link": "Exclusions tab",
        })
    return f"review: possible match to {rec['firm_name']} ({rec['reason']})"


def public_fund_evidence(pb_row):
    """Why this PitchBook firm looks like a public / government fund, or '' if it doesn't."""
    found = []
    name = clean(pb_row["Investors"])
    for p in config.PUBLIC_FUND_NAME_PATTERNS:
        m = re.search(p, name, re.IGNORECASE)
        if m:
            found.append(f"name '{m.group(0)}'")
            break
    description = clean(pb_row["Description"])
    for p in config.PUBLIC_FUND_DESCRIPTION_PATTERNS:
        m = re.search(p, description, re.IGNORECASE)
        if m:
            found.append(f"description '{m.group(0)}'")
            break
    types = clean(pb_row["Other Investor Types"])
    for t in config.PUBLIC_FUND_INVESTOR_TYPES:
        if t in types:
            found.append(f"investor type '{t}'")
            break
    return ("PitchBook " + ", ".join(found)) if found else ""


def public_fund_exclusion(account, pb_row, decided, pending):
    """'public fund' if Zaki decided to exclude this firm, else ''.

    Not auto-excluded: an undecided candidate keeps its normal status and is
    queued in the Review tab once.
    """
    evidence = public_fund_evidence(pb_row)
    if not evidence:
        return ""
    rid = review.review_id(review.PUBLIC_FUND, account["firm_name"], "")
    decision = decided.get(rid, {}).get("decision", "")
    if decision == "exclude":
        return "public fund"
    if not decision:
        pending.append({
            "type": review.PUBLIC_FUND,
            "firm_name": account["firm_name"],
            "account_id": account["account_id"],
            "possible_match": "",
            "reason": "possible public fund",
            "source_link": evidence,
        })
    return ""


def same(a, b):
    """Compare a Sheet value with a new value, ignoring 140 vs 140.0 vs '140'."""
    def norm(v):
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return str(v).strip()
    return norm(a) == norm(b)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    df = load_pitchbook()
    in_icp = df[df.apply(is_in_icp, axis=1)]
    print(f"PitchBook firms: {len(df)}; in ICP (VC, {', '.join(config.REGIONS + config.EXTRA_COUNTRIES)}, "
          f"alive): {len(in_icp)}")

    exclusions = load_exclusions()
    if not args.dry_run:
        review.ensure_tab()
    decided = review.decisions(review.EXCLUSION_MATCH) if _tab_exists() else {}
    decided_public = review.decisions(review.PUBLIC_FUND) if _tab_exists() else {}
    pending = []
    header, existing_rows = sheet.read_tab("Accounts")
    existing = {r["account_id"]: r for r in existing_rows}
    print(f"Exclusions rows: {len(exclusions)}; Accounts rows already in Sheet: {len(existing)}")

    seed_ids = set()
    created, updated = 0, 0
    unsure = []
    for _, pb_row in in_icp.iterrows():
        new = account_from_pitchbook(pb_row)
        acc_id = new["account_id"]
        seed_ids.add(acc_id)
        current = existing.get(acc_id)
        row = dict(current) if current else {col: "" for col in header}
        if not current:
            row.update(NEW_ROW_DEFAULTS)
            row["account_id"] = acc_id

        for field in SEED_FIELDS:
            row[field] = new[field]
        # Keep a domain someone has already corrected or enriched.
        if not row.get("website_domain"):
            row["website_domain"] = new["website_domain"]

        excluded_reason = exclusion_for(row, exclusions, decided, pending)
        if not excluded_reason:
            excluded_reason = public_fund_exclusion(row, pb_row, decided_public, pending)
        row["excluded_reason"] = excluded_reason
        if excluded_reason:
            row["status"] = "excluded"
            if excluded_reason.startswith("review:"):
                unsure.append((row["firm_name"], excluded_reason))
        elif current and current.get("status") and current["status"] != "excluded" \
                and str(current.get("signal_count") or 0) not in ("", "0"):
            # A real signal from the monitor beats the October snapshot.
            pass
        else:
            row["status"] = seed_status(row)

        if current is None:
            row["last_updated"] = TODAY.isoformat()
            existing[acc_id] = row
            created += 1
        elif any(not same(current.get(c, ""), row.get(c, "")) for c in header
                 if c != "last_updated"):
            row["last_updated"] = TODAY.isoformat()
            existing[acc_id] = row
            updated += 1

    # PitchBook rows the current filter no longer keeps (manual accounts don't count).
    untouched = [r for k, r in existing.items()
                 if k not in seed_ids and k.startswith("pb_")]
    final_rows = list(existing.values())

    counts = Counter(r["status"] for r in final_rows if r["account_id"] in seed_ids)
    print("\nStatus counts (seed firms):")
    for status in ["raising_now", "likely_raising_soon", "not_raising", "excluded"]:
        print(f"  {status:22} {counts.get(status, 0)}")
    reasons = Counter(r["excluded_reason"].split(":")[0] for r in final_rows
                      if r.get("excluded_reason"))
    print("Excluded by reason:", dict(reasons))
    if unsure:
        print(f"\nUnsure exclusion matches ({len(unsure)}), please check:")
        for name, reason in sorted(unsure):
            print(f"  {name:40} -> {reason}")
    public = [p for p in pending if p["type"] == review.PUBLIC_FUND]
    if public:
        print(f"\nPossible public funds awaiting a decision ({len(public)}), not excluded yet:")
        for p in sorted(public, key=lambda p: p["firm_name"].lower()):
            print(f"  {p['firm_name'][:45]:45} {p['source_link']}")
    if untouched:
        print(f"\nRows in Accounts not in the current seed filter (left as they are): {len(untouched)}")

    print(f"\nNew rows: {created}; changed rows: {updated}; unchanged: "
          f"{len(seed_ids) - created - updated}")
    applied = [rid for rid, r in {**decided, **decided_public}.items()
               if not r.get("decided_at")]
    added = review.add_items(pending, dry_run=args.dry_run)
    print(f"Review tab: {added} new item(s) added, {len(applied)} decision(s) applied")

    if args.dry_run:
        print("Dry run: nothing written.")
    elif created or updated:
        sheet.write_tab("Accounts", header, final_rows)
        print("Accounts tab written.")
    else:
        print("Nothing changed; Accounts not touched.")
    review.mark_applied(applied, dry_run=args.dry_run)


def _tab_exists():
    return review.TAB in [ws.title for ws in sheet.spreadsheet().worksheets()]


if __name__ == "__main__":
    main()
