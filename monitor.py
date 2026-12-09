"""Step 3: weekly signal monitor.

Run:  python monitor.py              (writes Signals, Accounts, Review; then rescores)
      python monitor.py --dry-run    (fetches and classifies, shows what WOULD be
                                      written; the Sheet is not touched. Haiku still
                                      runs, so a dry run costs the same few cents.)
      python monitor.py --days 14    (look further back than config.MONITOR_LOOKBACK_DAYS)

For each source: fetch -> keyword filter -> dedupe against Signals.source_url ->
classify and extract with Haiku -> match to Accounts -> append to Signals and update
the account -> rescore -> digest.

How a classified item is handled:
* VC fund event, firm in Accounts         -> signal "matched", account updated
* VC fund event, firm name close but not
  certain                                 -> signal "needs_review" + Review item
* VC fund event, new firm, website found  -> new account + signal "new_account"
* VC fund event, new firm, no website     -> signal "needs_review" + Review item
* Haiku unsure                            -> signal "needs_review" + Review item
* startup round, PE fund, other news      -> nothing written
Signals is append only. A Review decision on a needs_review signal appends a new,
resolved copy of it (the original row stays as history).
"""

import argparse
import datetime
import hashlib
import os
import re
import sys
from collections import Counter

import config
import enrich
import people
import priority
import review
import score
import sheet
from build_universe import exclusion_for, load_exclusions
from classify import classify_items
from matching import match_firm, normalise_domain, normalise_name
from sources import (bbb, clay_inbox, companies_house, eif, google_alerts, realdeals,
                     rss, sec_form_d)
from website import find_website

TODAY = datetime.date.today()
SOURCES = {"rss": rss, "realdeals": realdeals, "companies_house": companies_house,
           "google_alerts": google_alerts, "sec_form_d": sec_form_d, "eif": eif,
           "bbb": bbb, "clay_inbox": clay_inbox}
# Sources whose items skip the keyword filter: registry names, structured filings and
# alerts Zaki has already chosen in Clay.
NO_KEYWORD_FILTER = {"companies_house", "sec_form_d", "clay_alert"}

# What a signal does to the account's status. "other" leaves it alone.
STATUS_FOR_TRIGGER = {
    "fund_launch": "raising_now", "first_close": "raising_now",
    "second_close": "raising_now", "new_vehicle": "raising_now",
    "final_close": "not_raising",  # the next fund is roughly 3 years away
}
IN_SCOPE_COUNTRIES = config.EUROPE_COUNTRIES | set(config.EXTRA_COUNTRIES) \
    | config.US_COUNTRIES
# Articles within this many days about the same firm are treated as one event
# (Sifted, Tech.eu and EU-Startups often cover the same fund close).
SAME_EVENT_DAYS = 7


def pitchbook_dropped():
    """Firms step 1 filtered out on purpose (CVC, dead, outside the regions), so the
    monitor does not quietly re-add them. Needs the PitchBook file, which only exists
    on Zaki's Mac; GitHub Actions runs skip this check."""
    if not os.path.exists(config.PITCHBOOK_EXPORT):
        return []
    from import_prior import pitchbook_dropped as dropped
    return dropped()


def handling_order(pair):
    """Final closes last, so when outlets disagree on one event the "still raising"
    reading is the one kept (the duplicate check then skips the final close).
    Items with no firm name go after those with one, so when several outlets cover
    one story, the Review row is the one that names the firm."""
    _, res = pair
    final = res.get("category") == "vc_fund_event" and res.get("trigger_type") == "final_close"
    return (final, not (res.get("firm_name") or "").strip())


def short_hash(text):
    return hashlib.sha1(text.encode()).hexdigest()[:8]


def candidates(accounts):
    return [{"norm": normalise_name(a["firm_name"]),
             "domain": normalise_domain(a.get("website_domain", "")),
             "record": a} for a in accounts]


def passes_keywords(item):
    if item["source_type"] in NO_KEYWORD_FILTER:
        return True
    text = f"{item['title']} {item['summary']}"
    return any(re.search(p, text, re.IGNORECASE) for p in config.NEWS_KEYWORD_PATTERNS)


def latest_year_if_old(item):
    """For Google Alerts: the newest year in the link and headline, if it is two or
    more years ago; else None.

    Google dates an alert item by when it found the page, so old pages (a 2018 story
    on Sitara Capital) arrive looking like today's news. News feeds carry the real
    publication date, so this only applies to Google Alerts. The snippet is not
    used: current stories often mention earlier years ("its debut fund closed in 2023").
    """
    if item.get("source_type") != "google_alert":
        return None
    text = " ".join([item.get("url", ""), item.get("title", "")])
    years = [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", text)]
    if years and max(years) <= TODAY.year - 2:
        return max(years)
    return None


def signal_row(item, res, account_id, match_status):
    summary = res.get("summary", "")
    if res.get("evidence"):
        summary += f' Evidence: "{res["evidence"]}"'
    if res.get("check"):
        summary += f" [{res['check']}]"
    return {
        "signal_id": "sg_" + short_hash(f"{item['url']}|{account_id}|{TODAY}"),
        "account_id": account_id,
        "firm_name_raw": res.get("firm_name", ""),
        "match_status": match_status,
        "source_type": item["source_type"],
        "source_name": item["source_name"],
        "source_url": item["url"],
        "event_date": item["published"],
        "found_date": TODAY.isoformat(),
        "trigger_type": "" if res.get("trigger_type") == "none" else res.get("trigger_type", ""),
        "fund_name": res.get("fund_name", ""),
        "fund_number": res.get("fund_number", ""),
        "amount_m": "" if res.get("amount_m") is None else res["amount_m"],
        "target_m": "" if res.get("target_m") is None else res["target_m"],
        "currency": res.get("currency", ""),
        "trigger_summary": summary,
        "_source": item.get("_source", ""),  # for the digest only; not a Sheet column
    }


def apply_signal(account, signal):
    """Update an account for a signal it now has (status, signal date and count)."""
    new_status = STATUS_FOR_TRIGGER.get(signal["trigger_type"])
    if new_status and account.get("status") != "excluded":
        # Only a newer event may change the status (an old final close must not
        # undo a fresh first close).
        if str(signal["event_date"]) >= str(account.get("latest_signal_date") or ""):
            account["status"] = new_status
    if str(signal["event_date"]) > str(account.get("latest_signal_date") or ""):
        account["latest_signal_date"] = signal["event_date"]
    account["signal_count"] = int(float(account.get("signal_count") or 0)) + 1
    account["last_updated"] = TODAY.isoformat()
    priority.mark(account, signal)  # fund launch / close / new vehicle -> prospect first


def new_account(header, firm_name, domain, country, source_type, trigger, exclusions):
    row = {col: "" for col in header}
    row.update({
        "account_id": "ac_" + short_hash(domain or normalise_name(firm_name)),
        "firm_name": firm_name,
        "website_domain": domain,
        "hq_country": country,
        "status": STATUS_FOR_TRIGGER.get(trigger, ""),
        "first_source": source_type,
        "needs_enrichment": "yes",
        "signal_count": 0,
        "last_updated": TODAY.isoformat(),
    })
    reason = exclusion_for(row, exclusions)
    if reason:
        row["status"], row["excluded_reason"] = "excluded", reason
    return row


def review_item(firm_name, account_id, possible_match, reason, url):
    return {"type": review.FIRM_MATCH, "firm_name": firm_name, "account_id": account_id,
            "possible_match": possible_match, "reason": reason, "source_link": url}


class Run:
    """Everything one monitor run reads, decides and (unless dry run) writes."""

    def __init__(self, dry_run):
        self.dry_run = dry_run
        self.acc_header, self.accounts = sheet.read_tab("Accounts")
        self.by_id = {a["account_id"]: a for a in self.accounts}
        self.sig_header, self.signals = sheet.read_tab("Signals")
        self.seen_urls = {s["source_url"] for s in self.signals if s.get("source_url")}
        self.exclusions = load_exclusions()
        self.tiers_before = {a["account_id"]: a.get("tier", "") for a in self.accounts}
        self.priority_before = {a["account_id"]: a.get("signal_priority", "")
                                for a in self.accounts}
        self.priority_results = {}  # account_id -> people found / needs research
        self.people_cost = 0.0
        self.people_error = ""
        self.website_hints = {}     # account_id -> domain suggested on the Review tab
        self.website_lines, self.websites_filled, self.website_cost = [], 0, 0.0
        self.new_signals, self.new_accounts, self.review_items = [], [], []
        self.applied_reviews = []
        self.skipped = Counter()
        self.unclear_registry = []
        self.form_d_not_written = Counter()  # SEC VC funds outside targets (US expansion)
        self.form_d_name_only = []           # ...whose name matches an account anyway
        self.clay_rows = {}                  # Clay Inbox row -> signal_id ("" if none)
        # Per source: fetched, new (not already in Signals), passed the keyword filter,
        # classified by Haiku.
        self.stats = {}
        self.failed = {}  # source -> short error message
        self.cost = 0.0
        self._dropped = None

    # --- Review decisions from earlier runs ---------------------------------

    def apply_review_decisions(self):
        """Resolve needs_review signals Zaki has decided on in the Review tab.

        One Review row can stand for several signals about the same firm (e.g. two new
        vehicles of one manager in a week), so the decision applies to all of them.
        """
        resolved = {s["source_url"] for s in self.signals
                    if s.get("match_status") in ("matched", "new_account")}
        open_signals = [s for s in self.signals if s.get("match_status") == "needs_review"
                        and s["source_url"] not in resolved]
        for rid, item in review.decisions(review.FIRM_MATCH).items():
            if item.get("decided_at"):
                continue
            firm = str(item.get("firm_name", "")).lower()
            sigs = [s for s in open_signals if s["source_url"] == item.get("source_link")
                    or (firm and str(s.get("firm_name_raw", "")).lower() == firm)]
            if not sigs:
                continue  # a firm_match from import_prior.py, handled there
            self.applied_reviews.append(rid)
            decision = item["decision"]
            if decision == "same as possible match" and item.get("account_id") in self.by_id:
                account, status = self.by_id[item["account_id"]], "matched"
            elif decision == "approve as new firm" and sigs[0].get("firm_name_raw"):
                # A website Zaki has written into the reason ("Website: acme.vc") is used.
                site = re.search(r"Website: (\S+?)[\s,;)]", str(item.get("reason", "")) + " ")
                domain = normalise_domain(site.group(1)) if site else ""
                account = new_account(self.acc_header, sigs[0]["firm_name_raw"], domain, "",
                                      sigs[0]["source_type"], sigs[0]["trigger_type"],
                                      self.exclusions)
                # The monitor's own guess ("possible website x") is not trusted as is,
                # but goes to fill_websites() as a hint (it used to be dropped).
                guess = re.search(r"possible website (\S+)", str(item.get("reason", "")))
                if guess and not domain:
                    self.website_hints[account["account_id"]] = normalise_domain(guess.group(1))
                self._add_account(account)
                status = "new_account"
            else:
                continue  # "not a VC" / "ignore": nothing is added
            for sig in sigs:
                copy = dict(sig, account_id=account["account_id"], match_status=status,
                            found_date=TODAY.isoformat(),
                            signal_id="sg_" + short_hash(f"{sig['source_url']}|"
                                                         f"{account['account_id']}|{TODAY}"))
                self.new_signals.append(copy)
                apply_signal(account, copy)
                resolved.add(sig["source_url"])

    # --- New items ------------------------------------------------------------

    def fetch(self, since, source_names):
        items = []
        for name in source_names:
            self.stats[name] = Counter()
            try:
                got = SOURCES[name].fetch(since)
            except Exception as e:  # one broken source must not stop the others
                # Query strings are cut from the message so a key in a URL never
                # reaches the log or the job summary.
                reason = re.sub(r"\?\S*", "", f"{type(e).__name__}: {e}")[:200]
                print(f"  {name}: FAILED ({reason})")
                self.stats[name]["failed"] = 1
                self.failed[name] = reason
                continue
            for it in got:
                it["_source"] = name
            self.stats[name]["fetched"] = len(got)
            items += got
        fresh, urls = [], set()
        for it in items:
            if not it["url"] or it["url"] in self.seen_urls or it["url"] in urls:
                self.skipped["already in Signals / duplicate"] += 1
                if "clay_row" in it:
                    self.clay_rows[it["clay_row"]] = ""  # nothing new: mark it read
                continue
            urls.add(it["url"])
            self.stats[it["_source"]]["new"] += 1
            if not passes_keywords(it):
                self.skipped["no fund keywords"] += 1
                continue
            old = latest_year_if_old(it)
            if old:
                self.skipped[f"old article (newest year mentioned {old})"] += 1
                continue
            self.stats[it["_source"]]["passed filter"] += 1
            fresh.append(it)
        return fresh

    def handle(self, item, res):
        cat = res["category"]
        if cat == "error":
            self.skipped["Haiku error (retried next run)"] += 1
            return
        if cat in ("startup_round", "pe_or_other_fund", "other"):
            self.skipped[f"classified {cat}"] += 1
            return
        firm = (res.get("firm_name") or "").strip()
        cands = candidates(self.accounts)

        if "firm_candidates" in item:
            self._handle_form_d(item, res, cands)
            return

        if (cat == "unsure" or not firm) and item["source_type"] == "companies_house":
            # A bare registry name is usually PE, property or family money; asking
            # Zaki about each one every week is noise. Listed in the digest instead.
            self.unclear_registry.append(item["title"])
            return
        country = res.get("firm_country", "")
        out_of_scope = bool(country) and country not in IN_SCOPE_COUNTRIES
        if cat == "unsure" or not firm:
            status, rec = match_firm(firm, "", cands) if firm else ("none", None)
            if out_of_scope and status != "matched":
                # An unclear Indian or Nigerian fund story is not worth a Review row.
                self.skipped[f"unsure, outside target geography ({country})"] += 1
                return
            if self._review_repeat(item, firm):
                return
            self._needs_review(item, res, firm or item["title"][:80], rec,
                               f"Unsure if VC fund news: {res.get('summary', '')}")
            return

        status, rec = match_firm(firm, "", cands)
        if status == "matched":
            self._matched(item, res, rec)
            return
        if status == "needs_review":
            self._needs_review(item, res, firm, rec, "Firm name close to an existing account")
            return

        # Not in Accounts: check the website (and match again on it) before adding.
        if out_of_scope:
            self.skipped[f"VC fund event outside target geography ({country})"] += 1
            return
        if self._review_repeat(item, firm):
            return
        if self._dropped is None:
            self._dropped = pitchbook_dropped()
        status, rec = match_firm(firm, "", self._dropped)
        if status != "none":
            self._needs_review(item, res, firm, None,
                               f"PitchBook lists {rec['firm_name']} ({rec['why']}), "
                               "dropped in step 1: add anyway?")
            return
        domain, how = find_website(firm, item.get("links", []))
        if domain and how == "guess":
            self._needs_review(item, res, firm, None,
                               f"New VC firm; possible website {domain} (guessed, not "
                               "confirmed): check before adding")
        elif domain:
            status, rec = match_firm(firm, domain, cands)
            if status == "matched":
                self._matched(item, res, rec)
                return
            account = new_account(self.acc_header, firm, domain, country,
                                  item["source_type"], res["trigger_type"], self.exclusions)
            self._add_account(account)
            sig = signal_row(item, res, account["account_id"], "new_account")
            self.new_signals.append(sig)
            apply_signal(account, sig)
        else:
            self._needs_review(item, res, firm, None,
                               "New VC firm, website not confirmed: check before adding")

    def _handle_form_d(self, item, res, cands):
        """SEC Form D. Only filings with a European link (fund or a related person with
        an address in a target country) can become signals; the rest are counted.
        Within those: an exact manager match -> matched signal, otherwise Review."""
        if not item["european_link"]:
            key = "US" if item["us_address"] else (item["country"].title() or "unknown")
            self.form_d_not_written[key] += 1
            for name in item["firm_candidates"]:
                if match_firm(name, "", cands)[0] == "matched":
                    self.form_d_name_only.append(f"{item['title']} ({item['country'].title()})")
                    break
            return
        close = None
        for name in item["firm_candidates"]:
            status, rec = match_firm(name, "", cands)
            if status == "matched":
                self._matched(item, dict(res, firm_name=name), rec)
                return
            if status == "needs_review" and close is None:
                close = (name, rec)
        firm = item["firm_candidates"][0] if item["firm_candidates"] else item["title"]
        where = ", ".join(item["european_link"])
        if close:
            self._needs_review(item, dict(res, firm_name=close[0]), close[0], close[1],
                               f"Form D VC fund ({where} address): manager name close "
                               "to an existing account")
        else:
            self._needs_review(item, res, firm, None,
                               f"Form D VC fund ({where} address): manager not in Accounts")

    def _same_event_seen(self, account_id, event_date):
        """True if this firm already has a signal within SAME_EVENT_DAYS of this one."""
        try:
            day = datetime.date.fromisoformat(str(event_date)[:10])
        except ValueError:
            return False
        for s in self.signals + self.new_signals:
            if s.get("account_id") != account_id:
                continue
            try:
                other = datetime.date.fromisoformat(str(s.get("event_date"))[:10])
            except ValueError:
                continue
            if abs((day - other).days) <= SAME_EVENT_DAYS:
                return True
        return False

    def _review_repeat(self, item, firm):
        """True if this firm is already waiting in Review from a story within
        SAME_EVENT_DAYS (e.g. three outlets on Porsche Ventures' new fund).

        Not used for SEC Form D: each filing there is a separate fund vehicle.
        When Haiku gave no firm name, the firm is looked for in the headline and
        snippet instead ("Porsche Spins Off Its Venture Arm...", or a round-up that
        mentions the same news).
        """
        def mentions(text, key):
            # Whole words only, and not very short keys ("ap", "ta") that match anything.
            return len(key) >= 4 and f" {key} " in f" {text} "

        key = normalise_name(firm) if firm else ""
        headline = normalise_name(f"{item.get('title', '')} {item.get('summary', '')}")
        try:
            day = datetime.date.fromisoformat(str(item["published"])[:10])
        except ValueError:
            return False
        for s in self.signals + self.new_signals:
            if s.get("match_status") != "needs_review" or s.get("source_type") == "sec_form_d":
                continue
            other_key = normalise_name(str(s.get("firm_name_raw", "")))
            if other_key:
                same = (other_key == key) if key else mentions(headline, other_key)
            else:
                # An earlier unnamed Review item: look for this firm in its summary.
                same = bool(key) and mentions(normalise_name(s.get("trigger_summary", "")),
                                              key)
            if not same:
                continue
            try:
                other = datetime.date.fromisoformat(str(s.get("event_date"))[:10])
            except ValueError:
                continue
            if abs((day - other).days) <= SAME_EVENT_DAYS:
                self.skipped["same story already waiting in Review"] += 1
                return True
        return False

    def _matched(self, item, res, account):
        if self._same_event_seen(account["account_id"], item["published"]):
            self.skipped["same event already in Signals (other outlet)"] += 1
            return
        sig = signal_row(item, res, account["account_id"], "matched")
        self.new_signals.append(sig)
        apply_signal(account, sig)

    def _needs_review(self, item, res, firm, rec, reason):
        self.new_signals.append(signal_row(item, res, "", "needs_review"))
        self.review_items.append(review_item(
            firm, rec["account_id"] if rec else "", rec["firm_name"] if rec else "",
            reason, item["url"]))

    def _add_account(self, account):
        self.accounts.append(account)
        self.by_id[account["account_id"]] = account
        self.new_accounts.append(account)

    def fill_websites(self):
        """Find websites for new firms and signal-priority firms that have none, so
        people.py can read their team pages (enrich.py: Sonnet + page check)."""
        firms = [a for a in self.accounts if enrich.needs_website(a)
                 and (a in self.new_accounts or a.get("signal_priority") == "yes")]
        if not firms:
            return
        print(f"\nFinding websites for {len(firms)} firms (Sonnet + page check):")
        try:
            self.websites_filled, self.website_cost, self.website_lines = enrich.fill(
                firms, self.website_hints, self.dry_run)
        except Exception as e:  # report, carry on: the firm stays without a website
            self.website_lines = [f"website step FAILED ({type(e).__name__})"]
        for line in self.website_lines:
            print("  " + line)

    # --- Write and report -----------------------------------------------------

    def write(self):
        added = review.add_items(self.review_items, dry_run=self.dry_run)
        if self.dry_run:
            return added
        if self.new_signals:
            rows = [[s.get(c, "") for c in self.sig_header] for s in self.new_signals]
            sheet.tab("Signals").append_rows(rows, value_input_option="RAW",
                                             table_range="A1")
        if self.new_signals or self.new_accounts or self.websites_filled:
            sheet.write_tab("Accounts", self.acc_header, self.accounts)
        review.mark_applied(self.applied_reviews)
        clay_inbox.mark_processed(self.clay_rows)
        return added

    def new_priorities(self):
        return [a for a in self.accounts if a.get("signal_priority") == "yes"
                and self.priority_before.get(a["account_id"]) != "yes"]

    def find_people(self):
        """Prospect signal-priority firms not yet checked against their website
        (new ones from this run, and any left from earlier runs)."""
        firms = people.priority_targets(self.accounts)
        if not firms:
            return
        print(f"\nFinding people at {len(firms)} signal-priority firms (Sonnet):")
        try:
            self.priority_results, self.people_cost = people.run(
                firms, people.MODELS[config.PEOPLE_MODEL], self.dry_run)
        except Exception as e:  # the signals are already written: report, carry on
            self.people_error = re.sub(r"\?\S*", "", f"{type(e).__name__}: {e}")[:200]
            print(f"  people step FAILED ({self.people_error})")

    def digest(self, review_added, tiers_after):
        print("\n=== Digest ===")
        new = self.new_priorities()
        print(f"New signal priorities: {len(new)}")
        for a in new:
            print(f"  {a['firm_name'][:30]:30} {a.get('priority_reason', '')[:60]:60} "
                  f"{self.priority_results.get(a['account_id'], 'people not run')}")
        print(f"New signals: {len(self.new_signals)}")
        for s in self.new_signals:
            name = self.by_id.get(s["account_id"], {}).get("firm_name") or s["firm_name_raw"]
            print(f"  [{s['match_status']:12}] {s['event_date']} {name[:35]:35} "
                  f"{s['trigger_type'] or '-':13} {s['source_name']}: {s['source_url']}")
        print(f"New accounts: {len(self.new_accounts)}")
        for a in self.new_accounts:
            print(f"  {a['account_id']} {a['firm_name']} ({a['website_domain'] or 'no website'}, "
                  f"{a['hq_country'] or 'country unknown'}) status {a['status'] or '-'}")
        if tiers_after is not None:
            changes = [(i, self.tiers_before.get(i, ""), t) for i, t in tiers_after.items()
                       if self.tiers_before.get(i, "") != t]
            print(f"Tier changes: {len(changes)}")
            for acc_id, before, after in changes:
                name = self.by_id.get(acc_id, {}).get("firm_name", acc_id)
                print(f"  {name}: {before or 'new'} -> {after or 'none'}")
        print(f"Needing review (Review tab): {len(self.review_items)} "
              f"({review_added} new rows)")
        for r in self.review_items:
            print(f"  {r['firm_name'][:40]:40} {r['reason'][:70]}")
        if self.unclear_registry:
            print(f"Unclear Companies House names, not written ({len(self.unclear_registry)}): "
                  + "; ".join(self.unclear_registry))
        if self.form_d_not_written:
            us = self.form_d_not_written.get("US", 0)
            other = {k: v for k, v in self.form_d_not_written.items() if k != "US"}
            print(f"SEC Form D, not written: {us} US VC Form Ds in this window "
                  f"(kept for the US expansion)" + (f"; elsewhere: {other}" if other else ""))
            if self.form_d_name_only:
                print(f"  of which the name matches an account but no address is in a "
                      f"target country ({len(self.form_d_name_only)}, not written): "
                      + "; ".join(self.form_d_name_only))
        print("Not written:", dict(self.skipped) or "nothing")

        print("\nPer source:")
        print(f"  {'source':16} {'fetched':>7} {'new':>5} {'passed':>6} {'Haiku':>5} "
              f"{'signals':>7} {'review':>6}")
        for name, st in self.stats.items():
            sigs = [s for s in self.new_signals if s.get("_source") == name]
            written = sum(1 for s in sigs if s["match_status"] != "needs_review")
            review_n = sum(1 for s in sigs if s["match_status"] == "needs_review")
            note = "  FAILED" if st.get("failed") else ""
            print(f"  {name:16} {st['fetched']:>7} {st['new']:>5} {st['passed filter']:>6} "
                  f"{st['classified']:>5} {written:>7} {review_n:>6}{note}")
        print(f"Run cost: Haiku ${self.cost:.4f}, people (Sonnet) ${self.people_cost:.4f}, "
              f"websites (Sonnet) ${self.website_cost:.4f}")

    def summary_markdown(self, review_added, tiers_after, problems):
        """The digest as markdown for the GitHub job summary (private to the repo).

        Only names, links, our own one-line reasons and counts: never article text
        or anything from .env.
        """
        def cell(text):
            return str(text or "").replace("|", "/").replace("\n", " ").strip()

        lines = [f"# Weekly fund monitor, {TODAY.isoformat()}", ""]
        if self.dry_run:
            lines += ["**Dry run: nothing was written to the Sheet.**", ""]
        if problems:
            lines += ["## ❌ Run failed", ""] + [f"* {cell(p)}" for p in problems] + [""]

        new = self.new_priorities()
        lines += [f"## New signal priorities: {len(new)}", ""]
        if new:
            lines += ["| Firm | Signal | People |", "|---|---|---|"]
            for a in new:
                lines.append(f"| {cell(a['firm_name'])} | {cell(a.get('priority_reason'))} | "
                             f"{cell(self.priority_results.get(a['account_id'], 'not run'))} |")
            lines.append("")
        if self.people_error:
            lines += [f"❌ People step failed: {cell(self.people_error)}", ""]

        lines += [f"## New signals: {len(self.new_signals)}", ""]
        if self.new_signals:
            lines += ["| Firm | Match | Trigger | Date | Source |", "|---|---|---|---|---|"]
            for s in self.new_signals:
                name = (self.by_id.get(s["account_id"], {}).get("firm_name")
                        or s["firm_name_raw"] or "(unclear)")
                lines.append(f"| {cell(name)} | {s['match_status']} | "
                             f"{s['trigger_type'] or '-'} | {s['event_date']} | "
                             f"[{cell(s['source_name'])}]({s['source_url']}) |")
            lines.append("")

        lines += [f"## New accounts: {len(self.new_accounts)}", ""]
        lines += [f"* {cell(a['firm_name'])} ({a['website_domain'] or 'no website'}, "
                  f"{a['hq_country'] or 'country unknown'})" for a in self.new_accounts]
        lines.append("")

        if tiers_after is not None:
            changes = [(i, self.tiers_before.get(i, ""), t) for i, t in tiers_after.items()
                       if self.tiers_before.get(i, "") != t]
            lines += [f"## Tier changes: {len(changes)}", ""]
            for acc_id, before, after in changes:
                name = self.by_id.get(acc_id, {}).get("firm_name", acc_id)
                lines.append(f"* {cell(name)}: {before or 'new'} → {after or 'none'}")
            lines.append("")

        review_link = review_tab_link()
        lines += [f"## Review items: {len(self.review_items)} ({review_added} new rows)", "",
                  f"Decide them in the [Review tab]({review_link}).", ""]
        lines += [f"* **{cell(r['firm_name'])[:60]}**: {cell(r['reason'])[:160]}"
                  for r in self.review_items]
        lines.append("")

        if self.unclear_registry:
            lines += [f"## Unclear Companies House registrations: "
                      f"{len(self.unclear_registry)} (not written)", "",
                      "; ".join(cell(n) for n in self.unclear_registry), ""]

        if self.form_d_not_written:
            lines += [f"SEC Form D not written: {self.form_d_not_written.get('US', 0)} US "
                      f"VC funds (kept for the US expansion).", ""]

        lines += ["## Per source", "",
                  "| Source | Fetched | New | Passed filter | Signals | Review | Status |",
                  "|---|---:|---:|---:|---:|---:|---|"]
        for name, st in self.stats.items():
            sigs = [s for s in self.new_signals if s.get("_source") == name]
            written = sum(1 for s in sigs if s["match_status"] != "needs_review")
            review_n = len(sigs) - written
            status = f"❌ {cell(self.failed[name])}" if name in self.failed else "ok"
            lines.append(f"| {name} | {st['fetched']} | {st['new']} | "
                         f"{st['passed filter']} | {written} | {review_n} | {status} |")
        if self.website_lines:
            lines += ["", f"**Websites found:** {self.websites_filled} of "
                          f"{len(self.website_lines)} firms without one"]
            lines += [f"* {cell(line)}" for line in self.website_lines]
        lines += ["", f"**Run cost:** Haiku ${self.cost:.4f}, people (Sonnet) "
                      f"${self.people_cost:.4f}, websites (Sonnet) ${self.website_cost:.4f}", ""]
        return "\n".join(lines)


def review_tab_link():
    """Link straight to the Review tab. Opening it still needs Google access."""
    try:
        gid = sheet.tab("Review").id
    except Exception:
        gid = 0
    return (f"https://docs.google.com/spreadsheets/d/{os.environ.get('GOOGLE_SHEET_ID', '')}"
            f"/edit#gid={gid}")


def write_job_summary(markdown):
    """On GitHub Actions, show the digest on the run's page. Locally, do nothing."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(markdown + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--days", type=int, default=config.MONITOR_LOOKBACK_DAYS)
    parser.add_argument("--sources", nargs="+", default=list(SOURCES),
                        choices=list(SOURCES))
    args = parser.parse_args()
    since = TODAY - datetime.timedelta(days=args.days)

    if not args.dry_run:
        # First run after step 4 adds the priority columns and tab (no-op afterwards).
        priority.ensure_account_columns()
        priority.ensure_tab()
    run = Run(args.dry_run)
    print(f"Accounts: {len(run.accounts)}; Signals: {len(run.signals)}")
    run.apply_review_decisions()

    print(f"\nFetching items since {since}:")
    items = run.fetch(since, args.sources)
    # Structured items (SEC Form D) arrive already classified; the rest go to Haiku.
    ready = [it for it in items if "result" in it]
    to_classify = [it for it in items if "result" not in it]
    print(f"\nTo classify with Haiku: {len(to_classify)} items "
          f"(+ {len(ready)} structured filings, no AI)")
    results, run.cost = classify_items(to_classify)
    for it in to_classify:
        run.stats[it["_source"]]["classified"] += 1
    pairs = list(zip(to_classify, results)) + [(it, it["result"]) for it in ready]
    for item, res in sorted(pairs, key=handling_order):
        run.handle(item, res)
        if "clay_row" in item and res.get("category") != "error":
            written = [s for s in run.new_signals if s["source_url"] == item["url"]]
            run.clay_rows[item["clay_row"]] = written[0]["signal_id"] if written else ""

    run.fill_websites()   # before write(), so found websites are saved with Accounts
    review_added = run.write()
    tiers_after = None
    if args.dry_run:
        print("\nDry run: nothing written to the Sheet, no rescore.")
    elif run.new_signals:
        print("\nRescoring...")
        tiers_after = score.run(report=False)
    # Signal priorities: rebuild the tab, then find people at priority firms.
    priority.refresh_tab(run.accounts, run.signals + run.new_signals, dry_run=args.dry_run)
    run.find_people()
    run.digest(review_added, tiers_after)

    # One broken source is reported but the run carries on. If nothing could be
    # fetched, or every Haiku call failed (e.g. a bad API key), the job must fail
    # so GitHub emails Zaki.
    problems = []
    if run.failed and len(run.failed) == len(args.sources):
        problems.append("Every source failed to fetch.")
    if results and all(r.get("category") == "error" for r in results):
        problems.append(f"Every Haiku call failed ({results[0].get('summary', '')[:150]}).")
    if not args.dry_run and not problems:
        # Only a full, successful run counts as "the last monitor run".
        print(priority.write_last_run())
    write_job_summary(run.summary_markdown(review_added, tiers_after, problems))
    if problems:
        print("\nRUN FAILED: " + " ".join(problems))
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        # A crash (Sheet unreachable, bad credentials...) still leaves a note on the
        # run's page; re-raising makes the job fail. Query strings are cut so no key
        # in a URL reaches the summary.
        message = re.sub(r"\?\S*", "", str(e))[:300]
        write_job_summary(f"# Weekly fund monitor, {TODAY.isoformat()}\n\n"
                          f"## ❌ Run crashed\n\n{type(e).__name__}: {message}\n\n"
                          "See the job log for details.")
        raise
