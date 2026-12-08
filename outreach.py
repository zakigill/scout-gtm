"""Step 5: the rules behind the outreach app (outreach_app.py).

Works out which queue each person is in (invite, send T1, T2 due, T3 due, replied,
waiting) from People.outreach_status and the Touches history, and logs each action:
one Touches row per message (append only) plus outreach_status / invite_date /
accepted_date on the person's People row. No other People cell is ever written.
"""

import hashlib
from datetime import date, datetime, timedelta

import gspread

import config
import sheet

# Statuses where the sequence is over: never queue these people again.
CLOSED = {"not_interested", "do_not_contact", "meeting_booked"}


def load():
    """Read the three tabs the app needs."""
    _, people = sheet.read_tab("People")
    _, accounts = sheet.read_tab("Accounts")
    _, touches = sheet.read_tab("Touches")
    return people, {a["account_id"]: a for a in accounts}, touches


def _s(value):
    return str(value).strip()


def _day(text):
    try:
        return date.fromisoformat(_s(text)[:10])
    except ValueError:
        return None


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
        return "Signal priority: " + _s(account.get("priority_reason"))
    return "Tier {}, score {}, {}".format(_s(account.get("tier")) or "?",
                                         _s(account.get("total_score")) or "?",
                                         _s(account.get("status")).replace("_", " "))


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
        due = t2 + timedelta(days=config.T3_AFTER_DAYS)
        return ("t3" if today >= due else "waiting"), due
    if t1:
        due = t1 + timedelta(days=config.T2_AFTER_DAYS)
        return ("t2" if today >= due else "waiting"), due
    if status == "connected":
        return "t1", None
    if status == "invited" or last_date(person_touches, "invite"):
        return "waiting", None           # waiting for them to accept
    return "invite", None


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
    if not _s(person["linkedin_url"]) or not account:
        return False
    if _s(account.get("status")) == "excluded":
        return False
    if _s(account.get("signal_priority")) == "yes":
        return True
    return _s(account.get("tier")) in ("A", "B") and \
        _s(account.get("status")) in ("raising_now", "likely_raising_soon")


def queues(people, accounts, touches, today=None):
    """Return {queue name: [card dicts]} for the app."""
    today = today or date.today()
    by_person = history(touches)
    out = {q: [] for q in ("invite", "t1", "t2", "t3", "replied", "waiting", "finished")}
    in_sequence = {}   # account_id -> people already contacted at that firm
    candidates = []
    for p in people:
        pid = _s(p["person_id"])
        account = accounts.get(_s(p["account_id"]), {})
        hist = by_person.get(pid, [])
        queue, due = stage(p, hist, today)
        card = {"person": p, "account": account, "touches": hist, "due": due,
                "reason": firm_reason(account) if account else ""}
        if queue != "invite":
            in_sequence[p["account_id"]] = in_sequence.get(p["account_id"], 0) + 1
            out[queue].append(card)
        elif _can_invite(p, account):
            candidates.append(card)

    # Invite suggestions: best firms first, best role first within a firm, and no
    # more than MAX_PEOPLE_PER_FIRM per firm counting those already contacted.
    candidates.sort(key=lambda c: _invite_rank(c["person"], c["account"]))
    per_firm = dict(in_sequence)
    for c in candidates:
        aid = c["person"]["account_id"]
        if per_firm.get(aid, 0) >= config.MAX_PEOPLE_PER_FIRM:
            continue
        per_firm[aid] = per_firm.get(aid, 0) + 1
        out["invite"].append(c)
        if len(out["invite"]) >= config.INVITE_QUEUE_SIZE:
            break

    out["waiting"].sort(key=lambda c: c["due"] or date.max)
    return out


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


def log_action(person, action, message_text="", outcome=""):
    """Write one action to the Sheet: a Touches row (if it is a message) and the
    person's status / date cells. Their replies are logged as an outcome only,
    never with their message text."""
    touch_type, new_status, date_col = ACTIONS[action]
    today = date.today().isoformat()
    pid = _s(person["person_id"])

    if touch_type:
        if action == "meeting_booked":
            outcome = "meeting_booked"
        elif action == "not_interested":
            outcome = "negative"
        row = {"touch_id": touch_id(pid, touch_type), "date": today, "person_id": pid,
               "account_id": person["account_id"], "channel": "linkedin",
               "touch_type": touch_type,
               "message_text": "" if touch_type == "reply_in" else message_text.strip(),
               "opener_type": "", "name_drop_used": "", "outcome": outcome,
               "sent_by": config.OUTREACH_SENT_BY}
        ws = sheet.tab("Touches")
        header = ws.row_values(1)
        ws.append_rows([[row.get(c, "") for c in header]], value_input_option="RAW",
                       table_range="A1")

    updates = {}
    if new_status:
        updates["outreach_status"] = new_status
    if date_col:
        updates[date_col] = today
    if updates:
        _update_person(pid, updates)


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
