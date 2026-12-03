"""Step 1 (part 2): import earlier prospect lists and outreach, so nobody is contacted twice.

Reads (from ~/Documents/Scout, read only):
  * Claude outputs/fund2_people.csv               -> People (145 prospects, 38 firms)
  * Claude outputs/Clay_T1_LinkedIn_messages.xlsx  -> People with t1_draft (sent: TBC)
  * Claude outputs/Fund2_Currently_Raising_Clay_Import.csv, Slush list, Swedish list,
    Finnish list -> firms missing from Accounts are added (first_source = manual)

The LinkedIn data export (08 LinkedIn Export/) is not handled yet: it arrives separately.

Run:  python import_prior.py --dry-run   then   python import_prior.py
Safe to re-run: accounts and people are keyed on stable ids and never duplicated.
"""

import argparse
import hashlib
from collections import Counter
from pathlib import Path

import pandas as pd

import config
import review
import sheet
from build_universe import (TODAY, exclusion_for, is_in_icp, load_exclusions,
                            load_pitchbook, same)
from matching import match_firm, normalise_domain, normalise_name
from people import first_name_of

SCOUT = Path.home() / "Documents/Scout"
FUND2_PEOPLE = SCOUT / "Claude outputs/fund2_people.csv"
FUND2_FIRMS = SCOUT / "Claude outputs/Fund2_Currently_Raising_Clay_Import.csv"
T1_DRAFTS = SCOUT / "Claude outputs/Clay_T1_LinkedIn_messages.xlsx"
SLUSH = SCOUT / "07 Events/Slush 2026/Slush_VC_Target_List.xlsx"
SWEDISH = SCOUT / "03 Prospecting Lists/Nordics/Swedish_VC_Targets.xlsx"
FINNISH = SCOUT / "03 Prospecting Lists/Nordics/Finnish_VC_Scout_Contacts.xlsx"

# fund2_people "Role in a Scout deal" -> People.role_bucket.
# Partners hold the network and sign, so they count as budget holders.
ROLE_MAP = {
    "Daily user (IR/fundraising)": "fundraising_ir",
    "Oversight / budget holder": "partner_budget_holder",
    "Connected partner (network holder)": "partner_budget_holder",
    "Possible wider use (investment team)": "junior_daily_user",
}


def clean(value):
    return "" if pd.isna(value) else str(value).strip()


def short_hash(text):
    return hashlib.sha1(text.encode()).hexdigest()[:8]


# --- Firms -------------------------------------------------------------------

def firms_from_lists():
    """Every firm named in the prior lists: name, domain, country, raising flag, source file."""
    firms = []

    f2 = pd.read_csv(FUND2_FIRMS, dtype=str)
    for _, r in f2.iterrows():
        # This file is the "currently raising" Fund II shortlist.
        firms.append(dict(name=clean(r["Firm"]), domain=clean(r["Website"]),
                          country=clean(r["Country"]), raising=True, source="fund2 list"))

    people = pd.read_csv(FUND2_PEOPLE, dtype=str)
    for _, r in people.drop_duplicates("Fund").iterrows():
        firms.append(dict(name=clean(r["Fund"]), domain=clean(r["Website"]),
                          country="", raising=True, source="fund2 list"))

    slush = pd.read_excel(SLUSH, sheet_name="Slush VC Targets", dtype=str)
    for _, r in slush.iterrows():
        open_funds = clean(r["Total Funds Open"])
        firms.append(dict(name=clean(r["Investors"]), domain=clean(r["Website"]),
                          country=clean(r["Country"]),
                          raising=bool(open_funds) and float(open_funds) > 0,
                          source="Slush list"))

    swedish = pd.read_excel(SWEDISH, sheet_name="Swedish VC Targets", dtype=str)
    for _, r in swedish.iterrows():
        firms.append(dict(name=clean(r["Firm"]), domain="", country="Sweden",
                          raising=clean(r["Priority group"]) == "Confirmed raising",
                          source="Swedish list"))

    finnish = pd.read_excel(FINNISH, sheet_name="Fund verdicts", dtype=str)
    for _, r in finnish.iterrows():
        firms.append(dict(name=clean(r["Fund"]), domain="", country="Finland",
                          raising=False, source="Finnish list"))

    t1 = pd.read_excel(T1_DRAFTS, sheet_name="T1 messages", dtype=str)
    for _, r in t1[t1["Full name"].notna()].drop_duplicates("Fund").iterrows():
        firms.append(dict(name=clean(r["Fund"]), domain="", country="",
                          raising=False, source="T1 drafts"))

    return [f for f in firms if f["name"]]


def account_candidates(accounts):
    return [{"norm": normalise_name(a["firm_name"]),
             "domain": normalise_domain(a.get("website_domain", "")),
             "record": a} for a in accounts]


def pitchbook_dropped():
    """PitchBook firms step 1 filtered out on purpose (dead, CVC, outside REGIONS)."""
    df = load_pitchbook()
    dropped = df[~df.apply(is_in_icp, axis=1)]
    return [{"norm": normalise_name(r["Investors"]), "domain": "",
             "record": {"firm_name": r["Investors"],
                        "why": f'{r["Primary Investor Type"]}, {r["HQ Global Sub Region"]}, '
                               f'{r["Investor Status"]}'}}
            for _, r in dropped.iterrows()]


def new_account(firm, header, exclusions):
    domain = normalise_domain(firm["domain"])
    row = {col: "" for col in header}
    row.update({
        "account_id": "ac_" + short_hash(domain or normalise_name(firm["name"])),
        "firm_name": firm["name"],
        "website_domain": domain,
        "hq_country": firm["country"],
        # Known raising from the list; otherwise unknown (blank), never guessed.
        "status": "raising_now" if firm["raising"] else "",
        "first_source": "manual",
        "needs_enrichment": "yes",
        "signal_count": 0,
        "last_updated": TODAY.isoformat(),
    })
    reason = exclusion_for(row, exclusions)
    if reason:
        row["status"], row["excluded_reason"] = "excluded", reason
    return row


# --- People ------------------------------------------------------------------

def people_from_lists():
    """(firm name, person fields) for fund2_people and the T1 drafts."""
    out = []
    f2 = pd.read_csv(FUND2_PEOPLE, dtype=str)
    for _, r in f2.iterrows():
        notes = [clean(r["Notes (fill in)"])]
        if clean(r["Contacted? (fill in)"]):
            notes.append(f'Contacted? {clean(r["Contacted? (fill in)"])}')
        out.append((clean(r["Fund"]), {
            "full_name": clean(r["Name"]),
            "title": clean(r["Title"]),
            "role_bucket": ROLE_MAP.get(clean(r["Role in a Scout deal"]), ""),
            "linkedin_url": clean(r["LinkedIn URL"]),
            "linkedin_url_source": "manual" if clean(r["LinkedIn URL"]) else "",
            "notes": "; ".join(n for n in notes if n),
        }))

    t1 = pd.read_excel(T1_DRAFTS, sheet_name="T1 messages", dtype=str)
    for _, r in t1[t1["Full name"].notna()].iterrows():
        out.append((clean(r["Fund"]), {
            "full_name": clean(r["Full name"]),
            "t1_draft": clean(r["T1 LinkedIn message"]),
            "notes": "T1 drafted in Clay; sent status TBC",
        }))
    return out


def merge_people(added_people, fills):
    """People as they are NOW, plus this script's changes.

    Other jobs write to People while this runs (the daily "LinkedIn URL lookup: Scout
    then Clay" task fills linkedin_url and adds scout_checked / clay_checked notes;
    people.py appends rows). So People is re-read just before writing and only our
    own changes go on top: new people appended, and blank cells filled. A non-blank
    cell, a linkedin_url or a note marker is never overwritten.
    """
    _, fresh = sheet.read_tab("People")
    present = {p["person_id"] for p in fresh}
    for p in fresh:
        for k, v in fills.get(p["person_id"], {}).items():
            if not str(p.get(k, "")).strip():
                p[k] = v
    return fresh + [row for pid, row in added_people.items() if pid not in present]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    exclusions = load_exclusions()
    acc_header, accounts = sheet.read_tab("Accounts")
    dropped = pitchbook_dropped()

    # 1. Firms: link each listed firm to an account, creating missing ones.
    firm_to_account = {}  # listed firm name -> account_id
    added, unsure, skipped = [], [], []
    decided = review.decisions(review.FIRM_MATCH)
    pending, applied = [], []
    for firm in firms_from_lists():
        if firm["name"] in firm_to_account:
            continue
        status, rec = match_firm(firm["name"], firm["domain"], account_candidates(accounts))
        if status == "matched":
            firm_to_account[firm["name"]] = rec["account_id"]
            continue
        if status == "needs_review":
            rid = review.review_id(review.FIRM_MATCH, firm["name"], rec["firm_name"])
            decision = decided.get(rid, {}).get("decision", "")
            if decision and not decided[rid].get("decided_at"):
                applied.append(rid)
            if decision == "same as possible match":
                firm_to_account[firm["name"]] = rec["account_id"]
                continue
            if decision != "approve as new firm":
                # Undecided, "not a VC" or "ignore": do not add it.
                if not decision:
                    unsure.append(f'{firm["name"]} ({firm["source"]}) ~ {rec["firm_name"]}')
                    pending.append({
                        "type": review.FIRM_MATCH,
                        "firm_name": firm["name"],
                        "account_id": rec["account_id"],
                        "possible_match": rec["firm_name"],
                        "reason": f"Firm from {firm['source']} has a name close to an "
                                  f"existing account; not added until decided",
                        "source_link": firm["source"],
                    })
                firm_to_account[firm["name"]] = None
                continue
            # "approve as new firm": fall through and create it below.
        # Only an exact match counts here: a loose one must not block a real firm.
        pb_status, pb_rec = match_firm(firm["name"], "", dropped)
        if pb_status == "matched":
            skipped.append(f'{firm["name"]} ({firm["source"]}) ~ PitchBook '
                           f'"{pb_rec["firm_name"]}": {pb_rec["why"]}')
            firm_to_account[firm["name"]] = None
            continue
        row = new_account(firm, acc_header, exclusions)
        accounts.append(row)
        added.append(row)
        firm_to_account[firm["name"]] = row["account_id"]

    # 2. People: one row per person, keyed on account + normalised name.
    ppl_header, people = sheet.read_tab("People")
    by_id = {p["person_id"]: p for p in people}
    new_people, changed_people, unlinked = 0, 0, []
    added_people, fills = {}, {}  # this script's own changes, re-applied at write time
    for firm_name, fields in people_from_lists():
        account_id = firm_to_account.get(firm_name)
        if not account_id:
            unlinked.append(f'{fields["full_name"]} ({firm_name})')
            continue
        account = next(a for a in accounts if a["account_id"] == account_id)
        person_id = "p_" + short_hash(account_id + normalise_name(fields["full_name"]))
        current = by_id.get(person_id)
        if current is None:
            row = {col: "" for col in ppl_header}
            row.update({
                "person_id": person_id,
                "account_id": account_id,
                "firm_name": account["firm_name"],
                "first_name": first_name_of(fields["full_name"]),  # never "Dr"
                "outreach_status": "not_contacted",
                "t1_approved": False,
            })
            row.update(fields)
            by_id[person_id] = row
            added_people[person_id] = row
            new_people += 1
        else:
            # Only fill blanks: outreach fields may have moved on since.
            row = dict(current)
            for k, v in fields.items():
                if v and not str(row.get(k, "")).strip():
                    row[k] = v
            if any(not same(current.get(c, ""), row.get(c, "")) for c in ppl_header):
                by_id[person_id] = row
                fills[person_id] = {k: v for k, v in fields.items() if v}
                changed_people += 1

    # 3. Report.
    print(f"Accounts added: {len(added)}")
    for a in added:
        print(f'  + {a["firm_name"]:38} {a["account_id"]}  status={a["status"] or "(unknown)"}'
              f'{"  excluded: " + a["excluded_reason"] if a["excluded_reason"] else ""}')
    if unsure:
        print(f"\nUnsure firm matches, sent to the Review tab ({len(unsure)}):")
        print("\n".join("  ? " + r for r in unsure))
    new_items = review.add_items(pending, dry_run=args.dry_run)
    print(f"Review tab: {new_items} new item(s) added, {len(applied)} decision(s) applied")
    if skipped:
        print(f"\nIn PitchBook but filtered out by step 1, not added ({len(skipped)}):")
        print("\n".join("  - " + s for s in skipped))
    print(f"\nPeople: {new_people} new, {changed_people} updated, "
          f"{len(by_id)} total in People")
    print(" role_bucket:", dict(Counter(p["role_bucket"] or "(blank)" for p in by_id.values())))
    if unlinked:
        print(f"People not imported because their firm is not linked ({len(unlinked)}):")
        print("\n".join("  - " + u for u in unlinked))

    if args.dry_run:
        print("\nDry run: nothing written.")
        return
    if added:
        sheet.write_tab("Accounts", acc_header, accounts)
        print("\nAccounts tab written.")
    if new_people or changed_people:
        sheet.write_tab("People", ppl_header, merge_people(added_people, fills))
        print("People tab written.")
    if not (added or new_people or changed_people):
        print("\nNothing changed; Accounts and People not touched.")
    review.mark_applied(applied)


if __name__ == "__main__":
    main()
