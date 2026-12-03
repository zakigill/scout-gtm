"""Step 4 part A: find prospects at target firms from their own websites.

Run:  python people.py --dry-run --limit 10            (show who would be added)
      python people.py --limit 10                      (append People rows)
      python people.py --compare --limit 10            (Haiku vs Sonnet on the same
                                                         pages; writes nothing)

Firms come from the "Open Funds (Pre-Signals)" tab, in its order (highest score
first): those with people_in_sheet = 0 that are not excluded in Accounts.

For each firm: home page -> links that look like a team / about / IR page -> page
text -> one Claude call picks up to 5 people (instructions adapted from the
scout-fund-team-prospects skill) -> code checks every name is really on the page.
No site, blocked site or nobody found: the firm is marked needs_people_research
in the tab's notes. Nothing is guessed; the web-search fallback comes later.
"""

import argparse
import datetime
import hashlib
import html
import json
import re
import unicodedata
from urllib.parse import urljoin, urlparse

import anthropic
import requests

import config
import sheet
from matching import normalise_domain, normalise_name
from sources import USER_AGENT

TODAY = datetime.date.today().isoformat()
TAB = "Open Funds (Pre-Signals)"
MODELS = {"haiku": config.MODEL_EXTRACT, "sonnet": config.MODEL_DRAFT}
PRICES = {  # US$ per million tokens: (input, output)
    config.MODEL_EXTRACT: (config.HAIKU_PRICE_IN_PER_M, config.HAIKU_PRICE_OUT_PER_M),
    config.MODEL_DRAFT: (config.SONNET_PRICE_IN_PER_M, config.SONNET_PRICE_OUT_PER_M),
}
MAX_PEOPLE = 5
MAX_PAGES = 3          # team page, about page, IR page
MAX_TEXT = 40_000      # characters of page text sent to Claude per firm
MIN_TEXT = 300         # less than this is a page drawn by JavaScript: unreadable

# Link words that point at the team, matched against a whole path segment
# ("/team", "/en/our-people") or the whole link text ("Team"), so blog posts such as
# "smaller-teams-more-buyers" do not count. Higher score = more likely the right page.
LINK_SCORES = [
    (re.compile(r"(our-?|the-?)?(team|teams|people|equipe|équipe|equipo|squadra|"
                r"mitarbeiter|partners)", re.I), 3),
    (re.compile(r"about|about-?us|who-?we-?are|ueber-?uns|uber-?uns|über-?uns|"
                r"chi-?siamo|nosotros|quienes-?somos|qui-?sommes-?nous", re.I), 2),
    (re.compile(r"investor-?relations|ir|investors|lps?", re.I), 1),
]
SKIP_LINKS = re.compile(r"portfolio|news|blog|press|insight|career|job|privacy|cookie|"
                        r"legal|imprint|impressum|login|\.pdf$|mailto:|tel:", re.I)


def link_score(url, label):
    segments = [seg for seg in urlparse(url).path.lower().split("/") if seg]
    label = " ".join(re.sub(r"<[^>]+>", " ", label).split()).lower()
    for pattern, score in LINK_SCORES:
        if any(pattern.fullmatch(seg) for seg in segments) or pattern.fullmatch(label):
            return score
    return 0

SYSTEM = """You pick prospects at a venture capital firm for Scout, a network \
intelligence platform for VCs raising capital: it maps the fund team's own network \
over a database of LPs, GPs and founders to show warm paths into LPs. The people who \
matter source LPs, book LP meetings and own the raise, plus the partners whose \
networks make the warm paths valuable.

You get the text of the firm's own team / about / investor relations pages. Pick at \
most 5 people, in this order of priority:
1. The fundraising / investor relations owner: Head of IR, IR director or associate, \
capital formation, a partner explicitly in charge of fundraising, or fund operations \
staff who run the raise. role_bucket fundraising_ir (any seniority, including IR \
analysts).
2. Partners and budget holders: founding / managing / general partners, CFO or COO \
with a fundraising remit. role_bucket partner_budget_holder. If the firm has many \
partners, prefer founders and managing partners.
3. One or two juniors who would use Scout daily: analysts, associates, senior \
associates, chiefs of staff, platform / operations associates. role_bucket \
junior_daily_user. Never dismiss someone because the title is junior: they are often \
the best champion.
Use role_bucket other only for someone who clearly matters but fits none of these.

Never pick: fund accounting, reporting or admin-only staff, legal, comms, marketing, \
talent, events, executive assistants, venture partners or advisers who are not on the \
fund team, board members, chairmen, or portfolio company people.

Rules:
* Only people named on these pages. Copy each full name exactly as written on the \
page. Never invent or complete a name; if only a first name is shown, skip the person.
* title: the exact title from the page ("" if none is shown).
* reason: one short sentence on why this person, from the page.
* team_listed: false if the pages do not list the firm's team at all.
* note: one short sentence on anything worth knowing (no IR person, only partners \
listed, page seems to belong to a different firm), else ""."""

SCHEMA = {
    "type": "object",
    "properties": {
        "team_listed": {"type": "boolean"},
        "people": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "full_name": {"type": "string"},
                    "title": {"type": "string"},
                    "role_bucket": {"type": "string", "enum": [
                        "fundraising_ir", "partner_budget_holder", "junior_daily_user",
                        "other"]},
                    "reason": {"type": "string"},
                },
                "required": ["full_name", "title", "role_bucket", "reason"],
                "additionalProperties": False,
            },
        },
        "note": {"type": "string"},
    },
    "required": ["team_listed", "people", "note"],
    "additionalProperties": False,
}


def short_hash(text):
    return hashlib.sha1(text.encode()).hexdigest()[:8]


def person_id(account_id, full_name):
    # Same rule as import_prior.py, so the same person is never added twice.
    return "p_" + short_hash(account_id + normalise_name(full_name))


# --- Fetching the website -----------------------------------------------------

def _get(url):
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=15,
                         allow_redirects=True)
    except requests.RequestException as e:
        return None, f"{type(e).__name__}"
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}"
    if "charset" not in r.headers.get("content-type", "").lower():
        # No declared encoding: requests then assumes Latin-1 and turns "Mård" into
        # "MÃ¥rd", which also fails the name check. Most sites are really UTF-8.
        r.encoding = "utf-8"
    return r, ""


def page_text(raw):
    """Visible text with line breaks kept, plus image alt text (some team grids put
    the names only there)."""
    raw = raw[:600_000]
    alts = " ".join(re.findall(r'<img[^>]+alt="([^"]{3,80})"', raw, re.I))
    raw = re.sub(r"<(script|style|noscript|svg)\b.*?</\1>", " ", raw, flags=re.S | re.I)
    raw = re.sub(r"<(br|/p|/div|/li|/h\d|/a|/span)\b[^>]*>", "\n", raw, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    return text + ("\n[image labels] " + html.unescape(alts) if alts else "")


def team_links(home_url, raw):
    """Links on the home page that look like team / about / IR pages, best first."""
    host = urlparse(home_url).netloc.replace("www.", "")
    scored = {}
    # Quotes can be double or single (Bullnet's menu uses href='...').
    for href, label in re.findall(r"""<a[^>]+href=["']([^"'#]+)["'][^>]*>(.*?)</a>""",
                                  raw, re.S | re.I):
        url = urljoin(home_url, html.unescape(href)).split("?")[0].rstrip("/")
        if urlparse(url).netloc.replace("www.", "") != host or SKIP_LINKS.search(url):
            continue
        score = link_score(url, label)
        if score and url != home_url.rstrip("/"):
            scored[url] = max(score, scored.get(url, 0))
    return sorted(scored, key=lambda u: -scored[u])


def fetch_pages(domain):
    """Returns (pages: list of (url, text), problem, js_team_page).

    problem is "" when readable. js_team_page is the team page's address when it
    exists but has almost no text (drawn by JavaScript), so a "team not listed"
    answer can be reported as what it really is.
    """
    if not domain:
        return [], "no website in Accounts", ""
    for url in (f"https://{domain}", f"https://www.{domain}", f"http://{domain}"):
        # Some small sites only answer on www. or have a broken certificate.
        home, problem = _get(url)
        if home is not None:
            break
    if home is None:
        return [], f"website not reachable ({problem})", ""
    home_url = home.url
    pages, js_team_page = [], ""
    for url in team_links(home_url, home.text)[:MAX_PAGES]:
        r, _ = _get(url)
        if r is not None and "html" in r.headers.get("content-type", ""):
            text = page_text(r.text)
            if len(text) >= MIN_TEXT:
                pages.append((url, text))
            elif not js_team_page and link_score(url, "") == 3:
                js_team_page = url
    if not pages:
        # Small firms often list the team on the home page itself.
        text = page_text(home.text)
        if len(text) >= MIN_TEXT:
            pages.append((home_url, text))
    if not pages:
        return [], "pages unreadable (probably drawn by JavaScript)", js_team_page
    return pages, "", js_team_page


# --- Picking people -------------------------------------------------------------

def _squash(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def name_on_page(name, text):
    """True if the full name appears on the page (ignoring case, accents, punctuation)."""
    squashed = _squash(name)
    return len(squashed.split()) >= 2 and f" {squashed} " in f" {_squash(text)} "


def pick_people(firm_name, pages, model):
    """One Claude call. Returns (people kept, names dropped, note, team_listed, cost)."""
    text = "\n\n".join(f"=== Page: {url} ===\n{t}" for url, t in pages)[:MAX_TEXT]
    response = anthropic.Anthropic().messages.create(
        model=model,
        max_tokens=8000,
        system=SYSTEM,
        output_config={"effort": "low",
                       "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": f"Firm: {firm_name}\n\n{text}"}],
    )
    price_in, price_out = PRICES[model]
    cost = (response.usage.input_tokens * price_in
            + response.usage.output_tokens * price_out) / 1_000_000
    if response.stop_reason == "refusal":
        return [], [], "Claude declined", True, cost
    result = json.loads(next(b.text for b in response.content if b.type == "text"))
    kept, dropped = [], []
    for p in result["people"]:
        if name_on_page(p["full_name"], text):
            if p["full_name"].islower():
                # Styled all-lowercase on the site (e2vc): "enis hulli" would read
                # badly in a message. The name check is case-blind, so this is safe.
                p["full_name"] = p["full_name"].title()
            kept.append(p)
        else:
            dropped.append(p["full_name"])  # not on the page: never written
    return kept[:MAX_PEOPLE], dropped, result["note"], result["team_listed"], cost


# --- Sheet --------------------------------------------------------------------

def targets(limit, redo_research=False):
    _, rows = sheet.read_tab(TAB)
    _, accounts = sheet.read_tab("Accounts")
    by_id = {a["account_id"]: a for a in accounts}
    firms = []
    for r in rows:
        acc = by_id.get(r["account_id"], {})
        if str(r.get("people_in_sheet")) not in ("0", "") or acc.get("status") == "excluded":
            continue
        note = str(r.get("notes", ""))
        redo = (redo_research and note.startswith("needs_people_research")
                and "no website" not in note)
        if str(r.get("prospected")).upper() == "TRUE" and not redo:
            continue  # already done (e.g. marked needs_people_research): not re-read

        domain = normalise_domain(str(r.get("website") or acc.get("website_domain") or ""))
        firms.append({"account_id": r["account_id"], "firm_name": r["firm_name"],
                      "domain": domain})
    return firms[:limit] if limit else firms


def people_rows(firm, people, pages, header, existing):
    rows = []
    for p in people:
        pid = person_id(firm["account_id"], p["full_name"])
        key = (firm["account_id"], normalise_name(p["full_name"]))
        if pid in existing or key in existing:
            continue
        existing.update({pid, key})
        row = {c: "" for c in header}
        row.update({
            "person_id": pid, "account_id": firm["account_id"],
            "firm_name": firm["firm_name"], "full_name": p["full_name"],
            "first_name": p["full_name"].split()[0], "title": p["title"],
            "role_bucket": p["role_bucket"], "outreach_status": "not_contacted",
            "t1_approved": False,
            "notes": f"{p['reason']} (from {urlparse(pages[0][0]).netloc}"
                     f"{urlparse(pages[0][0]).path})",
        })
        rows.append(row)
    return rows


def mark_firms(marks):
    """Set prospected / prospected_on / notes on the tab, one cell at a time, found by
    account_id (rows are never rewritten, so formulas such as people_in_sheet stay)."""
    ws = sheet.tab(TAB)
    header = ws.row_values(1)
    ids = ws.col_values(header.index("account_id") + 1)
    cells = []
    for account_id, note in marks.items():
        if account_id not in ids:
            continue
        row = ids.index(account_id) + 1
        for col, value in (("prospected", True), ("prospected_on", TODAY), ("notes", note)):
            cells.append({"range": gspread_a1(row, header.index(col) + 1),
                          "values": [[value]]})
    if cells:
        ws.batch_update(cells, value_input_option="RAW")


def gspread_a1(row, col):
    letters = ""
    while col:
        col, rem = divmod(col - 1, 26)
        letters = chr(65 + rem) + letters
    return f"{letters}{row}"


# --- Main -----------------------------------------------------------------------

def run(firms, model, dry_run):
    header, people = sheet.read_tab("People")
    existing = {p["person_id"] for p in people} | {
        (p["account_id"], normalise_name(p["full_name"])) for p in people}
    new_rows, marks, total = [], {}, 0.0
    for n, firm in enumerate(firms, 1):
        pages, problem, js_team_page = fetch_pages(firm["domain"])
        cost, picked, dropped, note = 0.0, [], [], ""
        if not problem:
            try:
                picked, dropped, note, listed, cost = pick_people(firm["firm_name"],
                                                                  pages, model)
            except anthropic.APIError as e:
                print(f"{n:>2}. {firm['firm_name']}: Claude error, retried next run ({e})")
                continue
            if not picked and js_team_page:
                problem = f"team page drawn by JavaScript ({urlparse(js_team_page).path})"
            elif not picked:
                problem = "team not listed on the site" if not listed else "nobody suitable found"
        total += cost
        if problem:
            marks[firm["account_id"]] = f"needs_people_research: {problem}"
            print(f"{n:>2}. {firm['firm_name']} ({firm['domain'] or '-'}): "
                  f"needs_people_research ({problem}) ${cost:.4f}")
            continue
        rows = people_rows(firm, picked, pages, header, existing)
        new_rows += rows
        marks[firm["account_id"]] = note
        print(f"{n:>2}. {firm['firm_name']} ({firm['domain']}): {len(rows)} new people, "
              f"${cost:.4f}" + (f"; names not on page, dropped: {dropped}" if dropped else ""))
        for r in rows:
            print(f"      {r['full_name']:28} {r['title'][:40]:40} {r['role_bucket']}")
    print(f"\n{len(new_rows)} people from {len(firms)} firms; "
          f"{sum(1 for m in marks.values() if m.startswith('needs_people'))} firms need "
          f"research. Cost ${total:.4f} ({model})")
    if dry_run:
        print("Dry run: nothing written.")
        return
    if new_rows:
        sheet.tab("People").append_rows([[r.get(c, "") for c in header] for r in new_rows],
                                        value_input_option="RAW", table_range="A1")
    mark_firms(marks)


def compare(firms):
    """Both models on the same fetched pages, side by side. Writes nothing."""
    totals = {m: 0.0 for m in MODELS}
    for n, firm in enumerate(firms, 1):
        pages, problem, _ = fetch_pages(firm["domain"])
        print(f"\n{n}. {firm['firm_name']} ({firm['domain'] or 'no website'})")
        if problem:
            print(f"   needs_people_research: {problem}")
            continue
        print("   pages: " + ", ".join(urlparse(u).path or "/" for u, _ in pages))
        for label, model in MODELS.items():
            try:
                picked, dropped, note, listed, cost = pick_people(firm["firm_name"],
                                                                  pages, model)
            except anthropic.APIError as e:
                print(f"   {label}: error {e}")
                continue
            totals[label] += cost
            print(f"   {label.upper()} (${cost:.4f}){'' if listed else ' team not listed'}"
                  f"{'; dropped (not on page): ' + ', '.join(dropped) if dropped else ''}")
            for p in picked:
                print(f"     {p['full_name'][:26]:26} {p['title'][:42]:42} {p['role_bucket']}")
            if note:
                print(f"     note: {note}")
    print("\nTotal cost: " + ", ".join(f"{m} ${c:.4f}" for m, c in totals.items()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--model", choices=list(MODELS), default=config.PEOPLE_MODEL)
    parser.add_argument("--redo-research", action="store_true",
                        help="re-read firms marked needs_people_research that have a "
                             "website (after a fix to the page finder)")
    parser.add_argument("--compare", action="store_true",
                        help="run Haiku and Sonnet on the same pages; writes nothing")
    args = parser.parse_args()
    firms = targets(args.limit, args.redo_research)
    print(f"{len(firms)} firms to prospect")
    if args.compare:
        compare(firms)
    else:
        run(firms, MODELS[args.model], args.dry_run)


if __name__ == "__main__":
    main()
