"""Step 5: the rules behind the outreach app (outreach_app.py).

Works out which queue each person is in (invite, send T1, T2 due, T3 due, replied,
waiting) from People.outreach_status and the Touches history, and logs each action:
one Touches row per message (append only) plus outreach_status / invite_date /
accepted_date on the person's People row. No other People cell is ever written.
"""

import hashlib
import re
from datetime import date, datetime, timedelta

import gspread

import config
import priority
import sheet

# Statuses where the sequence is over: never queue these people again.
CLOSED = {"not_interested", "do_not_contact", "meeting_booked"}


def load():
    """Read the tabs the app needs."""
    _, people = sheet.read_tab("People")
    _, accounts = sheet.read_tab("Accounts")
    _, touches = sheet.read_tab("Touches")
    _, signals = sheet.read_tab("Signals")
    return people, {a["account_id"]: a for a in accounts}, touches, signals


# How each source_type is shown on a card.
SOURCE_LABELS = {
    "pitchbook_seed": "PitchBook (October 2026 snapshot)",
    "clay_alert": "Clay alert", "news_rss": "News", "google_alert": "Google Alert",
    "companies_house": "Companies House", "sec_form_d": "SEC Form D",
    "eif_bbb": "EIF / British Business Bank", "linkedin_post": "LinkedIn post",
    "manual": "Prior list (manual)",
}


def firm_signals(signals):
    """{account_id: the signal to show on the card}: the newest priority signal (the
    same one the Signal Priority tab uses), else the newest matched signal of any kind."""
    latest = {}
    for s in signals:
        aid = _s(s.get("account_id"))
        if aid and s.get("match_status") in ("matched", "new_account"):
            if aid not in latest or _s(s["event_date"]) > _s(latest[aid]["event_date"]):
                latest[aid] = s
    latest.update(priority.latest_priority_signals(signals))
    return latest


def source_line(account, signal):
    """(text, link) saying where the firm's signal came from, for the card."""
    if signal:
        label = SOURCE_LABELS.get(_s(signal["source_type"]), _s(signal["source_type"]))
        name = _s(signal["source_name"])
        what = _s(signal["trigger_type"]).replace("_", " ")
        fund = _s(signal["fund_name"])
        text = f"Signal: {what}" + (f", {fund}" if fund else "") + \
               f" ({_s(signal['event_date'])[:10]}) · Source: {label}" + \
               (f", {name}" if name and name != label else "")
        return text, _s(signal["source_url"])
    first = _s(account.get("first_source"))
    return "No signal yet · Source: " + SOURCE_LABELS.get(first, first or "unknown"), ""


def _s(value):
    return str(value).strip()


def _day(text):
    try:
        return date.fromisoformat(_s(text)[:10])
    except ValueError:
        return None


def parse_day(text):
    """ISO date text -> date, or None (for the app)."""
    return _day(text)


def history(touches):
    """person_id -> that person's touches, oldest first."""
    by_person = {}
    for t in sorted(touches, key=lambda t: _s(t["date"])):
        by_person.setdefault(_s(t["person_id"]), []).append(t)
    return by_person


def last_date(person_touches, touch_type):
    days = [_day(t["date"]) for t in person_touches if t["touch_type"] == touch_type]
    days = [d for d in days if d]
    return max(days) if days else None


def firm_reason(account):
    """One line on why this firm is a target, for the card."""
    if _s(account.get("signal_priority")) == "yes":
        # The signal itself (and its source) is on the line below, from Signals.
        return "Signal priority since " + _s(account.get("signal_priority_since"))[:10]
    return "Tier {}, score {}, {}".format(_s(account.get("tier")) or "?",
                                         _s(account.get("total_score")) or "?",
                                         _s(account.get("status")).replace("_", " "))


def add_working_days(day, n):
    """The date n working days (Mon to Fri) after day. Public holidays are not
    skipped (they differ by country)."""
    while n > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day


# --- Skip / snooze ----------------------------------------------------------------

def load_skips():
    """Rows of the Skips tab ([] until the tab exists)."""
    if config.SKIPS_TAB not in [w.title for w in sheet.spreadsheet().worksheets()]:
        return []
    return sheet.read_tab(config.SKIPS_TAB)[1]


def signal_id(signal):
    return _s(signal.get("signal_id")) if signal else ""


def active_skip(person_skips, current_signal_id, today):
    """The skip or snooze that hides this person today, or None.

    Both last only while the firm's current signal is the one they were made against
    (a new signal brings the person back: for a snooze that ends it early). A snooze
    also ends on its snooze_until date. Undone ones never count."""
    for s in sorted(person_skips, key=lambda s: _s(s.get("skipped_at")), reverse=True):
        if _s(s.get("undone_at")) or _s(s.get("signal_id")) != current_signal_id:
            continue
        if _s(s.get("kind")) == "snooze":
            until = _day(s.get("snooze_until"))
            if until and today >= until:
                continue
        return s
    return None


def skip_rows(people, kind, reason, detail, snooze_until, signal):
    """Skips-tab rows for these people (one each, so each can be restored alone)."""
    now = datetime.now().isoformat(timespec="seconds")
    return [{"skip_id": "sk_" + hashlib.sha1(f"{p['person_id']}|{now}".encode()).hexdigest()[:8],
             "person_id": _s(p["person_id"]), "account_id": _s(p["account_id"]),
             "firm_name": _s(p.get("firm_name")), "full_name": _s(p.get("full_name")),
             "signal_id": signal_id(signal), "kind": kind, "reason": reason,
             "reason_detail": detail.strip(),
             "snooze_until": snooze_until.isoformat() if snooze_until else "",
             "skipped_by": config.OUTREACH_SENT_BY, "skipped_at": now,
             "undone_at": "", "undone_by": ""} for p in people]


def skip_note(row):
    """The line added to People.notes, so the reason is visible in the Sheet too."""
    what = (f"snoozed until {row['snooze_until']}" if row["kind"] == "snooze" else "skipped")
    why = row["reason"] + (f": {row['reason_detail']}" if row["reason_detail"] else "")
    return (f"{what} {row['skipped_at'][:10]} by {row['skipped_by']}: {why}"
            f" (signal {row['signal_id'] or 'none'})")


def stage(person, person_touches, today):
    """(queue, due_date) for one person.

    Touches tell us which messages went out; outreach_status tells us what the
    person did (accepted, replied). Queues: invite, t1, t2, t3, replied,
    waiting (nothing due yet), finished (sequence over).
    """
    status = _s(person["outreach_status"]) or "not_contacted"
    if status in CLOSED:
        return "finished", None
    if status == "replied":
        return "replied", None
    t3 = last_date(person_touches, "t3")
    t2 = last_date(person_touches, "t2")
    t1 = last_date(person_touches, "t1")
    if t3:
        return "finished", None          # no reply after T3: stop
    if t2:
        due = add_working_days(t2, config.T3_AFTER_DAYS)
        return ("t3" if today >= due else "waiting"), due
    if t1:
        due = add_working_days(t1, config.T2_AFTER_DAYS)
        return ("t2" if today >= due else "waiting"), due
    if status == "connected":
        return "t1", None
    if status == "invited" or last_date(person_touches, "invite"):
        return "waiting", None           # waiting for them to accept
    return "invite", None


def tracking(person, person_touches, person_skips, current_signal_id, today):
    """The People tracking columns for one person (config.PEOPLE_TRACKING_COLUMNS),
    worked out from their Touches and Skips the same way the app's pages are."""
    hist = sorted(person_touches, key=lambda t: _s(t.get("date")))
    last = hist[-1] if hist else {}
    outcomes = [t for t in hist if _s(t.get("outcome"))]
    queue, due = stage(person, hist, today)
    next_touch = "send T3" if last_date(hist, "t2") else "send T2"
    next_step = {"invite": "invite", "t1": "send T1", "t2": "send T2", "t3": "send T3",
                 "replied": "reply", "finished": "none"}.get(queue)
    if queue == "waiting":
        next_step = next_touch if due else "wait to accept"
    skippable = queue == "invite" or (queue == "waiting" and not due)
    skip = active_skip(person_skips, current_signal_id, today) if skippable else None
    reason = ""
    if skip:
        reason = _s(skip.get("reason")) + (f": {_s(skip.get('reason_detail'))}"
                                            if _s(skip.get("reason_detail")) else "")

    def sent(kind):
        d = last_date(hist, kind)
        return d.isoformat() if d else ""

    return {"last_touch": _s(last.get("touch_type")),
            "last_touch_date": _s(last.get("date"))[:10],
            "last_outcome": _s(outcomes[-1].get("outcome")) if outcomes else "",
            "next_step": next_step or "none",
            "next_step_due": due.isoformat() if due else "",
            "skip_status": ({"skip": "skipped", "snooze": "snoozed"}.get(_s(skip.get("kind")), "")
                            if skip else ""),
            "skip_reason": reason,
            "skip_until": _s(skip.get("snooze_until")) if skip else "",
            "t1_sent_date": sent("t1"), "t2_sent_date": sent("t2"), "t3_sent_date": sent("t3")}


def tracking_for(person, people_touches, skips, signals, today=None):
    """tracking() for one person from the app's in-memory data."""
    pid, aid = _s(person["person_id"]), _s(person["account_id"])
    return tracking(person, [t for t in people_touches if _s(t.get("person_id")) == pid],
                    [s for s in skips if _s(s.get("person_id")) == pid],
                    signal_id(firm_signals(signals).get(aid)), today or date.today())


def _invite_rank(person, account):
    """Sort key: signal priority (newest first), then tier A before B, by score."""
    priority = _s(account.get("signal_priority")) == "yes"
    since = _s(account.get("signal_priority_since"))
    tier = {"A": 0, "B": 1}.get(_s(account.get("tier")), 2)
    try:
        score = float(account.get("total_score") or 0)
    except ValueError:
        score = 0
    # Negate the date's characters so newer dates sort first in an ascending sort.
    since_key = tuple(-ord(c) for c in since)
    return (0 if priority else 1, since_key if priority else (), tier, -score,
            _s(account.get("firm_name")), config.ROLE_ORDER.get(_s(person["role_bucket"]), 4))


def _can_invite(person, account):
    # People with no LinkedIn URL are still shown (with a box to paste one): hiding
    # them hid Molten's IR principal, the best person at the firm.
    if not account:
        return False
    if _s(account.get("status")) == "excluded":
        return False
    if _s(account.get("signal_priority")) == "yes":
        return True
    return _s(account.get("tier")) in ("A", "B") and \
        _s(account.get("status")) in ("raising_now", "likely_raising_soon")


def team_pages(people):
    """{account_id: the firm's team page}: the page people.py found most of the firm's
    people on (their notes end "(from www.firm.com/team)")."""
    from collections import Counter
    counts = {}
    for p in people:
        for page in re.findall(r"\(from ([^)\s]+\.[^)\s]+)\)", _s(p.get("notes"))):
            counts.setdefault(_s(p["account_id"]), Counter())[page] += 1
    return {aid: "https://" + c.most_common(1)[0][0].split("://")[-1]
            for aid, c in counts.items()}


def queues(people, accounts, touches, signals, today=None, skips=()):
    """Return {queue name: [card dicts]} for the app. People with an active skip or
    snooze go to "skipped" instead of "invite"; nothing else changes for them."""
    today = today or date.today()
    by_person = history(touches)
    latest = firm_signals(signals)
    pages = team_pages(people)
    skips_by_person = {}
    for s in skips:
        skips_by_person.setdefault(_s(s.get("person_id")), []).append(s)
    out = {q: [] for q in ("invite", "t1", "t2", "t3", "replied", "waiting", "finished",
                           "skipped")}
    in_sequence = {}   # account_id -> people already contacted at that firm
    candidates = []
    for p in people:
        pid = _s(p["person_id"])
        account = accounts.get(_s(p["account_id"]), {})
        hist = by_person.get(pid, [])
        queue, due = stage(p, hist, today)
        signal = latest.get(_s(p["account_id"]))
        source, source_url = source_line(account, signal)
        card = {"person": p, "account": account, "touches": hist, "due": due,
                "reason": firm_reason(account) if account else "",
                "source": source, "source_url": source_url, "signal": signal,
                "team_page": pages.get(_s(p["account_id"]), ""),
                "website": ("https://" + _s(account.get("website_domain")))
                if account and _s(account.get("website_domain")) else ""}
        if queue == "waiting" and not due:
            # Invited, not yet accepted: can be skipped too ("Has not accepted my
            # LinkedIn request"); still counts toward the firm's cap either way.
            in_sequence[p["account_id"]] = in_sequence.get(p["account_id"], 0) + 1
            card["skip"] = active_skip(skips_by_person.get(pid, []), signal_id(signal), today)
            out["skipped" if card["skip"] else "waiting"].append(card)
        elif queue != "invite":
            in_sequence[p["account_id"]] = in_sequence.get(p["account_id"], 0) + 1
            out[queue].append(card)
        elif _can_invite(p, account):
            card["skip"] = active_skip(skips_by_person.get(pid, []), signal_id(signal), today)
            # Skipped people leave the list (the next person at the firm can take
            # their place); they are listed on the Skipped page instead.
            (out["skipped"] if card["skip"] else candidates).append(card)

    # Invite suggestions: best firms first, best role first within a firm, and no
    # more than MAX_PEOPLE_PER_FIRM per firm counting those already contacted.
    candidates.sort(key=lambda c: _invite_rank(c["person"], c["account"]))
    per_firm = dict(in_sequence)
    for c in candidates:
        aid = c["person"]["account_id"]
        if per_firm.get(aid, 0) >= config.MAX_PEOPLE_PER_FIRM:
            continue
        firms_shown = {x["person"]["account_id"] for x in out["invite"]}
        if aid not in firms_shown and len(firms_shown) >= config.INVITE_QUEUE_FIRMS:
            continue   # list is full; keep going only to finish firms already shown
        per_firm[aid] = per_firm.get(aid, 0) + 1
        out["invite"].append(c)

    out["waiting"].sort(key=lambda c: c["due"] or date.max)
    return out


def person_funnel(person, person_touches):
    """Which funnel steps one person has reached (True / False each)."""
    kinds = {_s(t.get("touch_type")) for t in person_touches}
    outcomes = {_s(t.get("outcome")) for t in person_touches}
    status = _s(person.get("outreach_status"))
    invited = "invite" in kinds or status in ("invited", "connected", "t1_sent", "replied",
                                                "meeting_booked", "not_interested")
    t1 = "t1" in kinds
    replied = "reply_in" in kinds or status in ("replied", "meeting_booked")
    return {"invited": invited,
            # Accepted: marked Accepted, or we have since messaged them.
            "accepted": bool(_s(person.get("accepted_date"))) or t1 or replied
                        or status in ("connected", "t1_sent"),
            "t1": t1, "replied": replied,
            "positive": "positive" in outcomes or "meeting_booked" in outcomes
                        or status == "meeting_booked",
            "meeting": "meeting_booked" in outcomes or status == "meeting_booked",
            "not_interested": status == "not_interested",
            "do_not_contact": status == "do_not_contact"}


def stats(people, touches, accounts=None, since=None):
    """Outreach funnel numbers for the Stats page. since: only people first invited
    on or after that date (None = all time)."""
    by_person = history(touches)
    rows = []
    for p in people:
        hist = by_person.get(_s(p["person_id"]), [])
        f = person_funnel(p, hist)
        if not f["invited"]:
            continue
        first_invite = (last_date([t for t in hist if t.get("touch_type") == "invite"], "invite")
                        or _day(p.get("invite_date")))
        if since and (not first_invite or first_invite < since):
            continue
        account = (accounts or {}).get(_s(p["account_id"]), {})
        group = ("Signal priority" if _s(account.get("signal_priority")) == "yes"
                 else f"Tier {_s(account.get('tier')) or '?'}")
        rows.append(dict(f, role=_s(p.get("role_bucket")) or "unknown", firm_type=group,
                         invite_day=first_invite))
    return rows


def rate(part, whole):
    return f"{100 * part / whole:.0f}%" if whole else "n/a"


def invites_this_week(touches, today=None):
    today = today or date.today()
    start = today - timedelta(days=6)
    return sum(1 for t in touches
               if t["touch_type"] == "invite" and (_day(t["date"]) or date.min) >= start)


# --- Writing --------------------------------------------------------------

# What each button does: (touch_type or None, new outreach_status or None,
# People date column to stamp or None).
ACTIONS = {
    "invited":        ("invite", "invited", "invite_date"),
    "accepted":       (None, "connected", "accepted_date"),
    "sent_t1":        ("t1", "t1_sent", None),
    "sent_t2":        ("t2", None, None),
    "sent_t3":        ("t3", None, None),
    "replied":        ("reply_in", "replied", None),
    "sent_reply":     ("reply_out", None, None),
    "meeting_booked": ("reply_in", "meeting_booked", None),
    "not_interested": ("reply_in", "not_interested", None),
    "do_not_contact": (None, "do_not_contact", None),
}


def touch_id(person_id, touch_type):
    stamp = datetime.now().isoformat()
    return "t_" + hashlib.sha1(f"{person_id}|{touch_type}|{stamp}".encode()).hexdigest()[:8]


def plan_action(person, action, message_text="", outcome=""):
    """What one button click changes, without touching the Sheet:
    (Touches row or None, {People column: new value}). Their replies are logged as
    an outcome only, never with their message text."""
    touch_type, new_status, date_col = ACTIONS[action]
    today = date.today().isoformat()
    pid = _s(person["person_id"])
    touch = None
    if touch_type:
        if action == "meeting_booked":
            outcome = "meeting_booked"
        elif action == "not_interested":
            outcome = "negative"
        touch = {"touch_id": touch_id(pid, touch_type), "date": today, "person_id": pid,
                 "account_id": person["account_id"], "channel": "linkedin",
                 "touch_type": touch_type,
                 "message_text": "" if touch_type == "reply_in" else message_text.strip(),
                 "opener_type": "", "name_drop_used": "", "outcome": outcome,
                 "sent_by": config.OUTREACH_SENT_BY}
    updates = {}
    if new_status:
        updates["outreach_status"] = new_status
    if date_col:
        updates[date_col] = today
    return touch, updates


def apply_in_memory(person, touches, touch, updates):
    """Show the change straight away in the app's copy of the data. Returns what is
    needed to undo it if the Sheet write then fails."""
    before = {col: person.get(col, "") for col in updates}
    person.update(updates)
    if touch:
        touches.append(touch)
    return before


def undo_in_memory(person, touches, touch, before):
    person.update(before)
    if touch and touch in touches:
        touches.remove(touch)


class Writer:
    """Writes clicks to the Sheet with as few calls as possible (2 per click).

    Opens both tabs and reads their headers and the People person_id column once,
    instead of on every click. Row numbers stay valid because People rows are only
    ever appended, never deleted or re-sorted (CLAUDE.md); a person added since
    (people.py, the daily LinkedIn task) is looked up again when first written."""

    def __init__(self):
        self.touches_ws = sheet.tab("Touches")
        self.touches_header = self.touches_ws.row_values(1)
        self.people_ws = sheet.tab("People")
        self.people_header = self.people_ws.row_values(1)
        self._load_rows()

    def _load_rows(self):
        ids = self.people_ws.col_values(self.people_header.index("person_id") + 1)
        self.row_of = {pid: i + 1 for i, pid in enumerate(ids)}

    def update_people(self, updates_by_person):
        """{person_id: {column: value}} in one request. Columns the People tab does
        not have (yet) are left out, so the app works before --sync-people adds them."""
        cells = []
        for pid, updates in updates_by_person.items():
            if pid not in self.row_of:
                self._load_rows()
            if pid not in self.row_of:
                raise ValueError(f"{pid} not found in People")
            cells += [{"range": gspread.utils.rowcol_to_a1(
                           self.row_of[pid], self.people_header.index(col) + 1),
                       "values": [[value]]}
                      for col, value in updates.items() if col in self.people_header]
        if cells:
            self.people_ws.batch_update(cells, value_input_option="RAW")

    def write_many(self, touches, updates_by_person):
        """Several people at once (e.g. a whole firm marked invited): all Touches rows
        in one append and all People cells in one request."""
        if touches:
            self.touches_ws.append_rows([[t.get(c, "") for c in self.touches_header]
                                         for t in touches],
                                        value_input_option="RAW", table_range="A1")
        if updates_by_person:
            self.update_people(updates_by_person)

    def write(self, person_id, touch, updates):
        if touch:
            self.touches_ws.append_rows([[touch.get(c, "") for c in self.touches_header]],
                                        value_input_option="RAW", table_range="A1")
        if updates:
            self.update_people({person_id: updates})


    # --- Skips ----------------------------------------------------------------

    def _skips_ws(self):
        if not hasattr(self, "skips_ws"):
            self.skips_ws = sheet.tab(config.SKIPS_TAB)
            self.skips_header = self.skips_ws.row_values(1)
        return self.skips_ws

    def add_skips(self, rows):
        """Append skip rows (one call). Never writes outreach_status."""
        ws = self._skips_ws()
        ws.append_rows([[r.get(c, "") for c in self.skips_header] for r in rows],
                       value_input_option="RAW", table_range="A1")

    def add_notes(self, notes):
        """Append a line to each person's notes ({person_id: text}). The cells are read
        just before writing, so markers the daily LinkedIn task added since the app
        loaded are kept (notes are append only)."""
        col = self.people_header.index("notes") + 1
        rows = {}
        for pid in notes:
            if pid not in self.row_of:
                self._load_rows()
            rows[pid] = self.row_of[pid]
        a1 = {pid: gspread.utils.rowcol_to_a1(r, col) for pid, r in rows.items()}
        current = self.people_ws.batch_get(list(a1.values()))
        updates = []
        for (pid, cell), value in zip(a1.items(), current):
            old = value[0][0] if value and value[0] else ""
            new = f"{old} | {notes[pid]}" if old else notes[pid]
            updates.append({"range": cell, "values": [[new]]})
        self.people_ws.batch_update(updates, value_input_option="RAW")
        return {u["range"]: u["values"][0][0] for u in updates}

    def undo_skip(self, skip_id, when):
        """Mark one skip undone (undone_at / undone_by); the row itself stays."""
        ws = self._skips_ws()
        ids = ws.col_values(self.skips_header.index("skip_id") + 1)
        if skip_id not in ids:
            raise ValueError(f"{skip_id} not found in Skips")
        row = ids.index(skip_id) + 1
        ws.batch_update([{"range": gspread.utils.rowcol_to_a1(
                              row, self.skips_header.index(col) + 1), "values": [[value]]}
                         for col, value in (("undone_at", when),
                                            ("undone_by", config.OUTREACH_SENT_BY))],
                        value_input_option="RAW")


def ensure_skips_tab():
    """Create the Skips tab with its header (approved by Zaki 9 Dec 2026)."""
    if config.SKIPS_TAB in [w.title for w in sheet.spreadsheet().worksheets()]:
        return False
    ws = sheet.spreadsheet().add_worksheet(config.SKIPS_TAB, rows=500,
                                           cols=len(config.SKIPS_HEADER))
    ws.update([config.SKIPS_HEADER], "A1", value_input_option="RAW")
    ws.format("1:1", {"textFormat": {"bold": True}})
    ws.freeze(rows=1)
    return True


def log_action(person, action, message_text="", outcome=""):
    """Plan and write one action in one go (for scripts; the app uses the parts)."""
    touch, updates = plan_action(person, action, message_text, outcome)
    Writer().write(_s(person["person_id"]), touch, updates)


def set_linkedin_url(person, url):
    """Save a LinkedIn URL Zaki pasted. Only fills a blank linkedin_url (the daily
    lookup task and earlier finds are never overwritten)."""
    url = url.strip()
    if not re.match(r"https?://([a-z]+\.)?linkedin\.com/in/", url):
        raise ValueError("That does not look like a LinkedIn profile link (linkedin.com/in/...)")
    ws = sheet.tab("People")
    header = ws.row_values(1)
    ids = ws.col_values(header.index("person_id") + 1)
    row = ids.index(_s(person["person_id"])) + 1
    current = ws.cell(row, header.index("linkedin_url") + 1).value
    if _s(current or ""):
        raise ValueError(f"Already has a LinkedIn URL: {current}")
    _update_person(_s(person["person_id"]),
                   {"linkedin_url": url, "linkedin_url_source": "manual"})


def _update_person(person_id, updates):
    """Set a few cells on one People row, found by person_id just before writing
    (people.py and the daily LinkedIn task also add rows)."""
    ws = sheet.tab("People")
    header = ws.row_values(1)
    ids = ws.col_values(header.index("person_id") + 1)
    if person_id not in ids:
        raise ValueError(f"{person_id} not found in People")
    row = ids.index(person_id) + 1
    cells = [{"range": gspread.utils.rowcol_to_a1(row, header.index(col) + 1),
              "values": [[value]]} for col, value in updates.items()]
    ws.batch_update(cells, value_input_option="RAW")


# --- People tracking columns ---------------------------------------------------------

def ensure_people_columns():
    """Add config.PEOPLE_TRACKING_COLUMNS at the end of the People tab (approved by
    Zaki 9 Dec 2026), with dropdowns for the fixed values. Existing columns never move."""
    ws = sheet.tab("People")
    header = ws.row_values(1)
    missing = [c for c in config.PEOPLE_TRACKING_COLUMNS if c not in header]
    if not missing:
        return []
    if ws.col_count < len(header) + len(missing):
        ws.add_cols(len(header) + len(missing) - ws.col_count)
    start = len(header) + 1
    ws.update([missing], gspread.utils.rowcol_to_a1(1, start), value_input_option="RAW")
    ws.format(f"{gspread.utils.rowcol_to_a1(1, start)}:"
              f"{gspread.utils.rowcol_to_a1(1, start + len(missing) - 1)}",
              {"textFormat": {"bold": True}})
    dropdowns = {"next_step": config.NEXT_STEPS, "skip_status": ["skipped", "snoozed"],
                 "last_touch": ["invite", "t1", "t2", "t3", "reply_in", "reply_out"]}
    requests_ = []
    for col, values in dropdowns.items():
        if col in missing:
            idx = start - 1 + missing.index(col)
            requests_.append({"setDataValidation": {
                "range": {"sheetId": ws.id, "startRowIndex": 1, "startColumnIndex": idx,
                          "endColumnIndex": idx + 1},
                "rule": {"condition": {"type": "ONE_OF_LIST",
                                       "values": [{"userEnteredValue": v} for v in values]},
                         "strict": False, "showCustomUi": True}}})
    if requests_:
        sheet.spreadsheet().batch_update({"requests": requests_})
    return missing


def sync_people(dry_run=False, log=print):
    """Recompute the tracking columns for everyone from Touches and Skips, and write
    only the cells that changed. People is re-read here, just before writing, and
    only these columns are written (nothing else on the row is touched)."""
    people, accounts, touches, signals = load()
    skips = load_skips()
    by_person, skips_by_person = history(touches), {}
    for s in skips:
        skips_by_person.setdefault(_s(s.get("person_id")), []).append(s)
    latest, today = firm_signals(signals), date.today()
    changes = {}
    for p in people:
        pid = _s(p["person_id"])
        new = tracking(p, by_person.get(pid, []), skips_by_person.get(pid, []),
                       signal_id(latest.get(_s(p["account_id"]))), today)
        diff = {k: v for k, v in new.items() if _s(p.get(k)) != v}
        if diff:
            changes[pid] = diff
    log(f"People rows to update: {len(changes)} of {len(people)}")
    if changes and not dry_run:
        Writer().update_people(changes)
    return len(changes)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Outreach helpers")
    ap.add_argument("--sync-people", action="store_true",
                    help="add the tracking columns if missing, then recompute them")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.sync_people:
        if not args.dry_run:
            added = ensure_people_columns()
            print(f"Columns added to People: {added or 'none (already there)'}")
        sync_people(dry_run=args.dry_run)
