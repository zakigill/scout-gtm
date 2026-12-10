"""Step 5: message suggestions for the outreach app (T1 drafted, T2 / T3 fixed).

T2 and T3 are Zaki's fixed wording (config.T2_TEMPLATE / T3_TEMPLATE): free.
T1 is one Sonnet call per person, only when Zaki clicks "Suggest T1" for someone who
has accepted. Sonnet gets docs/scout-context.md (the single source of the messaging
rules and Zaki's real examples), the person, their firm's latest signal, their recent
LinkedIn posts if fetched from Clay, and short profiles of the current customers to
pick 2 to 3 name-drops from. No Scout connection checks (decided 9 Dec 2026).

Customer list: the Exclusions tab (reason "customer", refreshed from Scout's
CURRENT_CUSTOMERS board on the 1st and 15th), minus config.NEVER_NAME_DROP. Profiles
(stage, sectors, fund maturity) are looked up once per customer from public sources
(Sonnet + web search, ~3 cents each) and cached in data/customer_profiles.json.

Run:  python drafts.py --profiles     (build / refresh missing customer profiles)
"""

import argparse
import json
import os
import re
from datetime import date

import anthropic

import config
import sheet
from matching import normalise_name

HERE = os.path.dirname(os.path.abspath(__file__))
CONTEXT_FILE = os.path.join(HERE, "docs", "scout-context.md")
PROFILES_FILE = os.path.join(HERE, "data", "customer_profiles.json")
# Websites from Scout for customers whose Exclusions row has none (local data file).
WEBSITES_FILE = os.path.join(HERE, "data", "customer_websites.json")
SEARCH_PRICE = 0.01  # US$ per web search


def _s(value):
    return str(value or "").strip()


def first_name(person):
    return _s(person.get("first_name")) or _s(person.get("full_name")).split(" ")[0]


def t2(person):
    return config.T2_TEMPLATE.format(first_name=first_name(person))


def t3(person):
    return config.T3_TEMPLATE


def _cost(usage):
    searches = getattr(getattr(usage, "server_tool_use", None), "web_search_requests", 0) or 0
    cached = (getattr(usage, "cache_read_input_tokens", 0) or 0) * 0.1 \
        + (getattr(usage, "cache_creation_input_tokens", 0) or 0) * 1.25
    return ((usage.input_tokens + cached) * config.SONNET_PRICE_IN_PER_M
            + usage.output_tokens * config.SONNET_PRICE_OUT_PER_M) / 1_000_000 \
        + searches * SEARCH_PRICE


def _json_reply(response):
    """The JSON answer. With web search on, the answer arrives split into several text
    pieces around its citations, so join every text piece after the last search."""
    blocks = list(response.content)
    last_tool = max([i for i, b in enumerate(blocks) if b.type != "text"], default=-1)
    return json.loads("".join(b.text for b in blocks[last_tool + 1:] if b.type == "text"))


# --- Customers to name-drop ---------------------------------------------------

def current_customers():
    """[{firm_name, website_domain}] from the Exclusions tab, never-name firms removed."""
    never = {normalise_name(n) for n in config.NEVER_NAME_DROP}
    _, rows = sheet.read_tab("Exclusions")
    return [{"firm_name": _s(r["firm_name"]), "website_domain": _s(r["website_domain"])}
            for r in rows if _s(r["reason"]) == "customer"
            and normalise_name(r["firm_name"]) not in never]


PROFILE_SCHEMA = {
    "type": "object",
    "properties": {
        "hq_country": {"type": "string"},
        "stage": {"type": "string"},
        "sectors": {"type": "string"},
        "fund_maturity": {"type": "string"},
        "structure": {"type": "string"},
        "one_line": {"type": "string"},
    },
    "required": ["hq_country", "stage", "sectors", "fund_maturity", "structure", "one_line"],
    "additionalProperties": False,
}


def profile_customer(firm_name, domain):
    """Short public profile of one customer: (profile dict, cost)."""
    response = anthropic.Anthropic().messages.create(
        model=config.MODEL_DRAFT,
        max_tokens=3000,
        system=("Profile a venture capital firm from public sources (its website first). "
                "Search the web if you are not sure. Write 'unknown' for anything you "
                "cannot find; never guess. fund_maturity: e.g. 'Fund I (2023)', 'Fund IV, "
                "multi-fund platform'. structure: fund, evergreen, CVC, angel network, "
                "single-LP spinout. one_line: what kind of VC it is, in under 15 words."),
        tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 2}],
        output_config={"effort": "low",
                       "format": {"type": "json_schema", "schema": PROFILE_SCHEMA}},
        messages=[{"role": "user", "content": f"{firm_name} ({domain or 'website unknown'})"}],
    )
    profile = _json_reply(response)
    # Web-search answers sometimes end a field with stray markup ("...checks.}</...");
    # keep the text before it.
    profile = {k: re.split(r"[}<]", str(v))[0].strip().rstrip('"\u201d') for k, v in profile.items()}
    return profile, _cost(response.usage)


def customer_profiles(customers=None, refresh=False, log=print):
    """{firm_name: profile} for the current customers. Only customers without a
    cached profile cost anything; former customers are simply not returned."""
    customers = current_customers() if customers is None else customers
    cache = {}
    if os.path.exists(PROFILES_FILE) and not refresh:
        with open(PROFILES_FILE) as f:
            cache = json.load(f)
    websites = {}
    if os.path.exists(WEBSITES_FILE):
        with open(WEBSITES_FILE) as f:
            websites = json.load(f)
    cost = 0.0
    for c in customers:
        if c["firm_name"] in cache:
            continue
        domain = c["website_domain"] or websites.get(c["firm_name"], "")
        try:
            cache[c["firm_name"]], each = profile_customer(c["firm_name"], domain)
        except (anthropic.APIError, ValueError) as e:
            log(f"  {c['firm_name']}: profile failed ({type(e).__name__}), tried next time")
            continue
        cache[c["firm_name"]]["profiled_on"] = date.today().isoformat()
        cost += each
        log(f"  {c['firm_name']}: {cache[c['firm_name']]['one_line']} (${each:.3f})")
        # Saved after each one, so a failure later never loses what was paid for.
        os.makedirs(os.path.dirname(PROFILES_FILE), exist_ok=True)
        with open(PROFILES_FILE, "w") as f:
            json.dump(cache, f, indent=1, ensure_ascii=False)
    return {c["firm_name"]: cache[c["firm_name"]] for c in customers
            if c["firm_name"] in cache}, cost


# --- T1 -------------------------------------------------------------------------

T1_SCHEMA = {
    "type": "object",
    "properties": {
        "message": {"type": "string"},
        "openers": {"type": "array", "items": {
            "type": "object",
            "properties": {"text": {"type": "string"}, "why": {"type": "string"}},
            "required": ["text", "why"], "additionalProperties": False}},
        "name_drops": {"type": "array", "items": {"type": "string"}},
        "name_drop_why": {"type": "string"},
        "hook_source": {"type": "string"},
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["message", "openers", "name_drops", "name_drop_why", "hook_source",
                 "warnings"],
    "additionalProperties": False,
}

T1_TASK = """You draft Zaki's first LinkedIn message (T1) to one person who has just
accepted his connection request. Follow section 8 of the Scout context above exactly,
and model the style on Zaki's real T1s there.

* Line 1 is the only part that changes much: "Hi {first name}," then a hook specific
  to this person, using the highest rung available from what you are given: a recent
  fund launch / first or second close / new vehicle from the signal; a line from one
  of their own recent posts (not reposts), quoted or paraphrased closely; firm or
  portfolio news; otherwise a natural fundraising question. Use only facts given
  below. Never invent closes, LPs, events or meetings. A signal or post older than
  about 3 months is a weak hook: reframe it toward what is next or use another rung.
* Then the Scout paragraph with 2 to 3 name-drops picked ONLY from the customer list
  given (match on stage, fund maturity, geography and sector; for large multi-fund
  firms lead with established customers, never small Fund I ones; for emerging
  managers lead with similar first-time funds).
* Then a light P3 ask in Zaki's wording.
* Short: 3 short paragraphs, under about 80 words in total, plain and human. No em
  dashes, no hype, no exclamation marks except where Zaki's own examples use one.
* openers: 2 or 3 alternative first lines (the best one is in message), each with
  one short reason. hook_source: what the hook is based on (e.g. "signal: first
  close, Sifted, 2 Dec 2026" or "post of 3 Dec"). warnings: anything Zaki should
  check before sending (stale hook, unsure fact, no posts fetched)."""


def _context():
    with open(CONTEXT_FILE) as f:
        return f.read()


def _facts(person, account, signal, posts, profiles, today):
    lines = [f"Today: {today}",
             f"Person: {_s(person.get('full_name'))} (first name {first_name(person)}), "
             f"{_s(person.get('title')) or 'title unknown'} at {_s(person.get('firm_name'))}"]
    if account:
        open_funds = _s(account.get("open_funds"))
        closed = _s(account.get("funds_closed"))
        lines.append("Firm: " + "; ".join(x for x in [
            f"country {_s(account.get('hq_country'))}" if account.get("hq_country") else "",
            f"funds closed {closed}" if closed else "",
            f"funds open {open_funds}" if open_funds else "",
            f"last closed fund {_s(account.get('last_closed_fund_name'))}"
            if account.get("last_closed_fund_name") else "",
            f"stage {_s(account.get('stage_focus'))}" if account.get("stage_focus") else "",
            f"sectors {_s(account.get('sector_focus'))}" if account.get("sector_focus") else "",
        ] if x))
    if signal:
        lines.append(f"Latest fund signal: {_s(signal.get('trigger_type')).replace('_', ' ')}"
                     f", fund {_s(signal.get('fund_name')) or 'name not given'}, dated "
                     f"{_s(signal.get('event_date'))[:10]}, source {_s(signal.get('source_name'))}"
                     f": {_s(signal.get('trigger_summary'))}")
    else:
        lines.append("Latest fund signal: none")
    if posts:
        lines.append("Their recent LinkedIn posts (newest first):")
        for p in posts[:10]:
            kind = "repost" if p.get("is_repost") else "own post"
            lines.append(f"* {p.get('date') or 'date unknown'} ({kind}): "
                         f"{_s(p.get('text'))[:800]}")
    else:
        lines.append("Their recent LinkedIn posts: not fetched")
    lines.append("Current Scout customers you may name-drop (no others):")
    for name, prof in profiles.items():
        lines.append(f"* {name}: {prof.get('one_line')}; {prof.get('hq_country')}; stage "
                     f"{prof.get('stage')}; {prof.get('fund_maturity')}; sectors "
                     f"{prof.get('sectors')}")
    return "\n".join(lines)


def paragraphs(text):
    """Split a message into paragraphs: blank lines first, single line breaks if the
    message has no blank lines (Zaki's sent T1s use either)."""
    text = str(text or "").strip()
    parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(parts) < 2:
        parts = [p.strip() for p in text.split("\n") if p.strip()]
    return parts


def firm_rest(person, people, touches):
    """Paragraphs 2 and 3 already written for this person's firm, so Sonnet picks the
    name-drops once per firm and colleagues reuse them for free.
    Returns (text, where it came from) or ("", ""). A colleague's SENT T1 (Touches)
    wins over a draft, so Zaki's own edits are what gets reused."""
    pid, aid = _s(person.get("person_id")), _s(person.get("account_id"))
    names = {_s(p.get("person_id")): _s(p.get("full_name")) for p in people}
    sent = sorted((t for t in touches if t.get("touch_type") == "t1"
                   and _s(t.get("account_id")) == aid and _s(t.get("person_id")) != pid
                   and _s(t.get("message_text"))), key=lambda t: _s(t.get("date")), reverse=True)
    candidates = [(t["message_text"], f"{names.get(_s(t['person_id']), 'a colleague')}'s "
                   f"sent T1 ({_s(t.get('date'))[:10]})") for t in sent]
    candidates += [(p["t1_draft"], f"{_s(p.get('full_name'))}'s drafted T1") for p in people
                   if _s(p.get("account_id")) == aid and _s(p.get("person_id")) != pid
                   and _s(p.get("t1_draft"))]
    for text, source in candidates:
        parts = paragraphs(text)
        if len(parts) >= 2:
            return "\n\n".join(parts[1:]), source
    return "", ""


FIRST_LINE_TASK = """Paragraphs 2 and 3 of this T1 are already fixed for this firm (given
below, reused from a colleague's message). Write ONLY paragraph 1: "Hi {first name},"
plus the personal hook, so it flows into the fixed paragraphs. Put it in message.
openers: 2 or 3 alternative first paragraphs. Return name_drops as [] and
name_drop_why as "". Zaki has already approved the fixed paragraphs: do not comment
on them or their name-drops in warnings; warnings are about paragraph 1 only."""


def draft_t1(person, account, signal, posts, profiles, rest=""):
    """One Sonnet call. With rest (paragraphs 2 and 3 reused from a colleague at the
    same firm) Sonnet writes only paragraph 1, which is shorter and cheaper.
    Returns (result dict, cost); result["message"] is always the whole T1."""
    facts = _facts(person, account, signal, posts, {} if rest else profiles,
                   date.today().isoformat())
    if rest:
        facts += "\n\nFixed paragraphs 2 and 3 for this firm:\n" + rest
    response = anthropic.Anthropic().messages.create(
        model=config.MODEL_DRAFT,
        max_tokens=4000,
        # The context file is the same for every draft: cached, so drafting several
        # people in a row costs a tenth for that part.
        system=[{"type": "text", "text": "# Scout context\n\n" + _context(),
                 "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": T1_TASK}]
        + ([{"type": "text", "text": FIRST_LINE_TASK}] if rest else []),
        output_config={"effort": "low",
                       "format": {"type": "json_schema", "schema": T1_SCHEMA}},
        messages=[{"role": "user", "content": facts}],
    )
    cost = _cost(response.usage)
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude declined to draft this message")
    result = _json_reply(response)
    if rest:
        # Keep only Sonnet's first paragraph, then the firm's fixed paragraphs.
        result["message"] = paragraphs(result["message"])[0] + "\n\n" + rest
    # House style and guardrails, checked in code rather than trusted.
    result["message"] = result["message"].replace("—", ",").replace("–", ",")
    allowed = {normalise_name(n) for n in profiles}
    bad = [n for n in result["name_drops"] if normalise_name(n) not in allowed]
    if bad:
        result["warnings"].append("Not on the customer list, remove: " + ", ".join(bad))
    for never in config.NEVER_NAME_DROP:
        if never.lower() in result["message"].lower():
            result["warnings"].append(f"Mentions {never}: never name-drop them")
    return result, cost


EDIT_SCHEMA = {
    "type": "object",
    "properties": {"message": {"type": "string"}, "changed": {"type": "string"},
                   "warnings": {"type": "array", "items": {"type": "string"}}},
    "required": ["message", "changed", "warnings"],
    "additionalProperties": False,
}

EDIT_TASK = """Zaki is editing a LinkedIn message to one prospect and tells you how to
change it. Apply his instruction to the message and return the whole revised
message. Change only what he asks; keep everything else as it is, including line
breaks. Keep to section 8 of the Scout context: his tone, no em dashes, no hype,
never invent facts (use only the facts given), and name-drop only customers on the
list given. If the instruction asks for something the rules forbid or the facts do not
support, do the closest safe thing and say so in warnings. changed: one short sentence
on what you changed. Any customer on the list may be name-dropped (Zaki has cleared
them): do not warn about whose relationship a customer is."""


def edit_message(message, instruction, person, account, signal, posts, profiles):
    """One Sonnet call that rewrites the current message as Zaki instructs.
    Returns (result dict with message / changed / warnings, cost)."""
    facts = _facts(person, account, signal, posts, profiles, date.today().isoformat())
    response = anthropic.Anthropic().messages.create(
        model=config.MODEL_DRAFT,
        max_tokens=3000,
        system=[{"type": "text", "text": "# Scout context\n\n" + _context(),
                 "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": EDIT_TASK}],
        output_config={"effort": "low",
                       "format": {"type": "json_schema", "schema": EDIT_SCHEMA}},
        messages=[{"role": "user", "content": f"{facts}\n\nCurrent message:\n{message}"
                                              f"\n\nZaki's instruction: {instruction}"}],
    )
    cost = _cost(response.usage)
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude declined this edit")
    result = _json_reply(response)
    result["message"] = result["message"].replace("\u2014", ",").replace("\u2013", ",")
    for never in config.NEVER_NAME_DROP:
        if never.lower() in result["message"].lower():
            result["warnings"].append(f"Mentions {never}: never name-drop them")
    return result, cost


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profiles", action="store_true", help="build missing customer profiles")
    ap.add_argument("--refresh", action="store_true", help="redo every profile")
    args = ap.parse_args()
    if args.profiles:
        customers = current_customers()
        print(f"Current customers (Exclusions tab, minus never-name): {len(customers)}")
        profiles, cost = customer_profiles(customers, refresh=args.refresh)
        print(f"Profiles: {len(profiles)} of {len(customers)}. Cost ${cost:.2f}")


if __name__ == "__main__":
    main()
