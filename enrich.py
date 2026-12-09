"""Fill in missing websites in Accounts (website_domain).

Why: firms added from SEC Form D filings or approved from the Review tab, and ~250
PitchBook rows, have no website, so people.py cannot read their team page
("needs_people_research: no website in Accounts").

How, per firm: Sonnet with web search names the official site (given any guess we
already have as a hint), then plain code loads the page and checks it names the
firm and reads like an investor (website._page_is_firm). Guessing domains alone is
not safe (london.com for London Technology Club, oss.capital for OSS Ventures).
Only a blank website_domain is ever filled; a found website is never overwritten.

Run:  python enrich.py --dry-run          (shows what it would fill; Sonnet still runs)
      python enrich.py                    (signal priority + Tier A/B firms)
      python enrich.py --tiers A,B,C --limit 50
monitor.py calls fill() for new and signal-priority firms on every run.
"""

import argparse
import json
import re

import anthropic
import gspread
import requests

import config
import sheet
import website
from matching import normalise_domain
from sources import USER_AGENT

MAX_SEARCHES = 3   # web searches per firm (each costs about $0.01)
SEARCH_PRICE = 0.01

SCHEMA = {
    "type": "object",
    "properties": {
        "domain": {"type": "string"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "evidence": {"type": "string"},
    },
    "required": ["domain", "confidence", "evidence"],
    "additionalProperties": False,
}

SYSTEM = """You find the official website of a venture capital firm.
Return its domain only (e.g. acme.vc, no https:// or path), or "" if you cannot tell.
If you are not certain, search the web before answering; answer from memory only
when you are sure. Firms with similar names are common: match on
the country and the fund details given. A guessed domain, if given, may be wrong.
Never return a news site, LinkedIn, Crunchbase, PitchBook or a parent company's
general site unless the venture arm truly has no site of its own."""


def hint_from_review(firm_name):
    """A domain the monitor suggested for this firm on the Review tab, if any."""
    _, rows = sheet.read_tab("Review")
    for r in rows:
        if str(r.get("firm_name", "")).strip().lower() == firm_name.strip().lower():
            m = re.search(r"(?:possible website|Website:) (\S+?)[\s,;)]", str(r["reason"]) + " ")
            if m:
                return normalise_domain(m.group(1))
    return ""


PARKED = re.compile(r"/lander|domain (is )?for sale|buy this domain|parked (free|domain)|"
                    r"sedoparking|this domain may be for sale|godaddy", re.I)


def _exists(domain):
    """The firm's site is real even though the page check saw nothing: either it
    blocks scripts (balderton.com and ipgroupplc.com answer 403), or it loads with
    real content. A parked domain does not count: nextechvc.com only redirects to a
    "/lander" for-sale page, and Sonnet was wrongly sure of it."""
    try:
        r = requests.get(f"https://{domain}", headers={"User-Agent": USER_AGENT},
                         timeout=8, allow_redirects=True)
    except requests.RequestException:
        return False
    if r.status_code in (401, 403, 429):
        return True
    return (r.status_code == 200 and len(r.text) > 2000
            and not PARKED.search(r.url + " " + r.text[:20000]))


def find(account, hint=""):
    """(domain or "", how, cost). how explains the result for the printout."""
    details = [f'Firm: "{account["firm_name"]}"']
    for col, label in (("hq_country", "Country"), ("last_closed_fund_name", "Last fund"),
                       ("priority_reason", "Recent signal"), ("first_source", "Found via")):
        if str(account.get(col, "")).strip():
            details.append(f"{label}: {account[col]}")
    if hint:
        details.append(f"Guessed domain (unconfirmed): {hint}")
    response = anthropic.Anthropic().messages.create(
        model=config.MODEL_DRAFT,
        max_tokens=4000,
        system=SYSTEM,
        tools=[{"type": "web_search_20260209", "name": "web_search",
                "max_uses": MAX_SEARCHES}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": "\n".join(details)}],
    )
    u = response.usage
    searches = getattr(getattr(u, "server_tool_use", None), "web_search_requests", 0) or 0
    cost = (u.input_tokens * config.SONNET_PRICE_IN_PER_M
            + u.output_tokens * config.SONNET_PRICE_OUT_PER_M) / 1_000_000 \
        + searches * SEARCH_PRICE
    if response.stop_reason == "refusal":
        return "", "Claude declined", cost
    # With web search on, the answer is split into text pieces around its citations:
    # join every piece after the last search.
    blocks = list(response.content)
    last_tool = max([i for i, b in enumerate(blocks) if b.type != "text"], default=-1)
    result = json.loads("".join(b.text for b in blocks[last_tool + 1:] if b.type == "text"))
    domain = normalise_domain(result["domain"])
    if not domain:
        return "", "not found", cost
    if hint and domain == hint:
        # Two independent routes agree: the guess already passed the page check.
        return domain, "confirmed (Sonnet agrees with the page-checked guess)", cost
    if result["confidence"] == "low":
        return "", f"low confidence ({domain})", cost
    if website._page_is_firm(domain, account["firm_name"]):
        return domain, "confirmed (page names the firm)", cost
    # Some sites block scripts or draw everything with JavaScript, so the page check
    # sees nothing: trust Sonnet only when it is sure and the site exists.
    if result["confidence"] == "high" and _exists(domain):
        return domain, "Sonnet sure; page check blocked", cost
    return "", f"not confirmed ({domain}, {result['confidence']})", cost


def needs_website(account):
    return (not str(account.get("website_domain", "")).strip()
            and account.get("status") != "excluded")


def fill(accounts, hints=None, dry_run=False):
    """Fill website_domain in place on the given account dicts (callers write them).
    Returns (filled count, cost, lines for the printout)."""
    hints = hints or {}
    filled, cost, lines = 0, 0.0, []
    for a in accounts:
        if not needs_website(a):
            continue
        # A domain suggested in Review, else the free guess (likely domains whose
        # page names the firm). Either is only a hint for Sonnet.
        hint = hints.get(a["account_id"]) or hint_from_review(a["firm_name"])
        if not hint:
            hint, _ = website.find_website(a["firm_name"])
        try:
            domain, how, c = find(a, hint)
        except anthropic.APIError as e:
            domain, how, c = "", f"API error: {type(e).__name__}", 0.0
        cost += c
        lines.append(f"{a['firm_name'][:40]:40} -> {domain or '-':28} {how}")
        if domain:
            filled += 1
            if not dry_run:
                a["website_domain"] = domain
    return filled, cost, lines


def write_websites(accounts):
    """Write website_domain cells only, for these accounts, and only where the Sheet
    cell is still blank (rows found by account_id just before writing)."""
    ws = sheet.tab("Accounts")
    header = ws.row_values(1)
    id_col, web_col = header.index("account_id") + 1, header.index("website_domain") + 1
    ids, webs = ws.col_values(id_col), ws.col_values(web_col)
    updates = []
    for a in accounts:
        if a["account_id"] not in ids:
            continue
        row = ids.index(a["account_id"]) + 1
        current = webs[row - 1] if row - 1 < len(webs) else ""
        if a.get("website_domain") and not str(current).strip():
            updates.append({"range": gspread.utils.rowcol_to_a1(row, web_col),
                            "values": [[a["website_domain"]]]})
    if updates:
        ws.batch_update(updates, value_input_option="RAW")
    return len(updates)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--tiers", default="A,B", help="tiers to fill (signal priority always)")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    tiers = set(args.tiers.split(","))
    _, accounts = sheet.read_tab("Accounts")
    todo = [a for a in accounts if needs_website(a)
            and (a.get("signal_priority") == "yes" or a.get("tier") in tiers)]
    # Signal-priority firms first: they are prospected first.
    todo.sort(key=lambda a: a.get("signal_priority") != "yes")
    if args.limit:
        todo = todo[:args.limit]
    print(f"Firms without a website in scope: {len(todo)}")
    filled, cost, lines = fill(todo, dry_run=args.dry_run)
    print("\n".join(lines))
    print(f"\nFound: {filled} of {len(todo)}. Cost: ${cost:.2f}")
    if args.dry_run:
        print("Dry run: nothing written.")
    else:
        print(f"Written to Accounts: {write_websites(todo)}")


if __name__ == "__main__":
    main()
