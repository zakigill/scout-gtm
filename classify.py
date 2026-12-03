"""Classify news items and registry records with Haiku and extract fund fields.

One Haiku call per item, JSON only (enforced by a schema). Haiku may answer
"unsure"; it must also quote the words its answer rests on, and plain code checks
that quote really is in the text, so an invented quote never becomes a signal.

Run on its own to classify a few headlines:  python classify.py "headline" ...
"""

import json
import re
import sys

import anthropic

import config

CATEGORIES = ["vc_fund_event", "startup_round", "pe_or_other_fund", "other", "unsure"]
TRIGGERS = ["fund_launch", "first_close", "second_close", "final_close", "new_vehicle",
            "other", "none"]

SYSTEM = """You sort news items and company-registry records for a team that sells to \
venture capital (VC) firms raising their own funds from LPs (limited partners).

For each item decide the category:
* vc_fund_event: a VC firm (including seed funds, solo GPs, corporate VC funds raising \
from outside LPs, and venture studios with a fund) launches, raises, closes or registers \
a VC fund or fund vehicle. The firm is the fund manager, not a startup.
  A public body (EIF, EIB, British Business Bank, a national development bank) \
committing money TO a VC fund is also a vc_fund_event: the firm is the fund's manager, \
never the public body, and trigger_type is first_close unless the text says the fund \
reached its final close.
* startup_round: a company (startup or scale-up) raises money from investors. VC firms \
named as investors in a round do NOT make it a fund event.
* pe_or_other_fund: a fund event by a private equity / buyout, infrastructure, real \
estate, private credit, hedge fund, secondaries or fund-of-funds manager, or a \
government / public body launching its own programme (not a commitment to a named VC \
fund).
* other: anything else (opinion, interviews, reports, hires, exits, M&A, product news).
* unsure: you cannot tell from the text which of the above it is.

For vc_fund_event set trigger_type:
* fund_launch: a new fund is announced, launched or starts raising, no close yet
* first_close / second_close: a first or second (interim) close is announced
* final_close: the fund closed for good ("final close", "closes its fund at", "hard cap")
* new_vehicle: only a new legal vehicle is seen (e.g. a registry record), no announcement
* other: a VC fund event that fits none of these
For every other category, trigger_type is none.
A plain "X raises/closes a $80M fund" with no mention of first or final close counts as \
final_close, because the money is raised.

Registry records: only the partnership name is known. A name like "ACME VENTURES III LP" \
or "ACME TECH VI CI LP" is the manager's new fund vehicle (category vc_fund_event, \
trigger new_vehicle) only if the name or your knowledge shows a VC manager. The manager's \
name is the part before the fund strategy and vehicle words (TECH, GROWTH, OPPORTUNITY, \
SEED, CO-INVEST, CI, FEEDER, numbers): "NAUTA TECH VI CI LP" -> firm "Nauta", fund "Nauta \
Tech VI". Known PE, \
property, infrastructure or family vehicles are pe_or_other_fund or other. If the name \
alone does not show what it is, answer unsure.

Fields:
* firm_name: the fund manager's name as written, without fund numbers or "LP" \
("Passion Capital", not "Passion Capital Growth I LP"); "" if there is none.
* fund_name: the fund's name if given, else "". fund_number: the fund's number as \
written ("II", "3"), else "".
* amount_m: money raised so far, in millions of the currency; target_m: the target in \
millions; currency: ISO code (EUR, GBP, USD). Use null / "" when not stated. Never guess.
* firm_country: the manager's HQ country in English ("United Kingdom", "Germany"). \
Use the text first ("Lagos-based", "the Toronto firm"); if the text does not say, use \
your own knowledge of the firm (Andreessen Horowitz -> "United States"). "" only if \
neither tells you.
* evidence: a short exact quote (copied character for character) from the item text \
that supports your category. Never paraphrase.
* summary: one plain sentence saying what happened."""

SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": CATEGORIES},
        "trigger_type": {"type": "string", "enum": TRIGGERS},
        "firm_name": {"type": "string"},
        "fund_name": {"type": "string"},
        "fund_number": {"type": "string"},
        "amount_m": {"anyOf": [{"type": "number"}, {"type": "null"}]},
        "target_m": {"anyOf": [{"type": "number"}, {"type": "null"}]},
        "currency": {"type": "string"},
        "firm_country": {"type": "string"},
        "evidence": {"type": "string"},
        "summary": {"type": "string"},
    },
    "required": ["category", "trigger_type", "firm_name", "fund_name", "fund_number",
                 "amount_m", "target_m", "currency", "firm_country", "evidence", "summary"],
    "additionalProperties": False,
}

_client = None


def client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def item_text(item):
    parts = [f"Source: {item.get('source_name', '')}", f"Title: {item.get('title', '')}"]
    if item.get("summary"):
        parts.append(f"Text: {item['summary']}")
    return "\n".join(parts)


def _squash(text):
    return " ".join(re.sub(r"[‘’“”\"']", "'", text or "").lower().split())


def evidence_found(evidence, item):
    """True if the quote really appears in the item (ignoring case, spaces, quote marks).

    A quote shortened with "..." passes if every piece appears word for word, in order.
    """
    text = _squash(item_text(item))
    pieces = [p.strip() for p in re.split(r"\.\.\.|…", _squash(evidence)) if p.strip()]
    position = 0
    for piece in pieces:
        found = text.find(piece, position)
        if found < 0:
            return False
        position = found + len(piece)
    return bool(pieces)


def classify_item(item):
    """Returns (result dict, usage). Unverifiable quotes downgrade the answer to unsure."""
    response = client().messages.create(
        model=config.MODEL_EXTRACT,
        max_tokens=1024,
        system=SYSTEM,
        output_config={"effort": "low",
                       "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": item_text(item)}],
    )
    usage = response.usage
    if response.stop_reason == "refusal":
        return {"category": "unsure", "trigger_type": "none", "firm_name": "",
                "fund_name": "", "fund_number": "", "amount_m": None, "target_m": None,
                "currency": "", "firm_country": "", "evidence": "",
                "summary": "Haiku declined to classify this item.",
                "check": "refused"}, usage
    text = next(b.text for b in response.content if b.type == "text")
    result = json.loads(text)
    result["check"] = ""
    if result["category"] != "unsure" and not evidence_found(result["evidence"], item):
        result["check"] = f"evidence not found, was {result['category']}"
        result["category"] = "unsure"
    if result["category"] != "vc_fund_event":
        result["trigger_type"] = "none"
    return result, usage


def classify_items(items, progress=True):
    """Classify a list of items. Returns (results in the same order, cost in US$)."""
    results, tokens_in, tokens_out = [], 0, 0
    for n, item in enumerate(items, 1):
        try:
            result, usage = classify_item(item)
            tokens_in += usage.input_tokens
            tokens_out += usage.output_tokens
        except anthropic.APIError as e:
            # One failed call should not sink the run; the item is retried next week
            # because nothing is written for it.
            result = {"category": "error", "trigger_type": "none", "summary": str(e)[:200],
                      "check": "api error"}
        results.append(result)
        if progress and n % 10 == 0:
            print(f"    classified {n}/{len(items)}")
    cost = (tokens_in * config.HAIKU_PRICE_IN_PER_M
            + tokens_out * config.HAIKU_PRICE_OUT_PER_M) / 1_000_000
    print(f"  Haiku: {len(items)} calls, {tokens_in} input + {tokens_out} output tokens, "
          f"cost ${cost:.4f}")
    return results, cost


if __name__ == "__main__":
    import sheet  # noqa: F401  (loads .env)
    for headline in sys.argv[1:]:
        r, _ = classify_item({"source_name": "manual", "title": headline})
        print(json.dumps(r, indent=2))
