"""Checks for the outreach rules (outreach.py): skip, snooze, undo, T2 / T3 dates.

Run:  python tests/test_outreach.py      (free: made-up data, no Sheet, no AI)
"""

import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import outreach  # noqa: E402

TODAY = date(2026, 12, 9)  # a Wednesday


def person(pid, aid="ac_1", status="not_contacted"):
    return {"person_id": pid, "account_id": aid, "firm_name": "Acme Ventures",
            "full_name": f"Person {pid}", "first_name": "P", "title": "Partner",
            "role_bucket": "partner_budget_holder", "linkedin_url": "https://linkedin.com/in/x",
            "outreach_status": status, "invite_date": "", "accepted_date": "",
            "t1_draft": "", "notes": ""}


ACCOUNTS = {"ac_1": {"account_id": "ac_1", "firm_name": "Acme Ventures", "status": "raising_now",
                     "tier": "A", "total_score": 100, "signal_priority": "yes",
                     "signal_priority_since": "2026-12-01", "website_domain": "acme.vc"}}


def signal(sid, event_date):
    return {"signal_id": sid, "account_id": "ac_1", "match_status": "matched",
            "trigger_type": "first_close", "event_date": event_date, "fund_name": "Acme II",
            "source_type": "news_rss", "source_name": "Sifted", "source_url": "https://x"}


def skip(pid, sid, kind="skip", until="", undone=""):
    return {"skip_id": "sk_" + pid, "person_id": pid, "account_id": "ac_1", "signal_id": sid,
            "kind": kind, "reason": "Recently closed fund", "snooze_until": until,
            "skipped_at": "2026-12-09T10:00:00", "undone_at": undone}


def invite_ids(q):
    return {c["person"]["person_id"] for c in q["invite"]}


def skipped_ids(q):
    return {c["person"]["person_id"] for c in q["skipped"]}


def run(people, signals, skips=(), touches=(), today=TODAY):
    return outreach.queues(people, ACCOUNTS, list(touches), signals, today=today,
                           skips=list(skips))


CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


@check
def skip_removes_without_do_not_contact():
    people = [person("p1"), person("p2")]
    q = run(people, [signal("sg_a", "2026-12-01")], [skip("p1", "sg_a")])
    assert "p1" not in invite_ids(q) and "p1" in skipped_ids(q), "p1 should be skipped"
    assert "p2" in invite_ids(q), "p2 must stay on the list"
    assert people[0]["outreach_status"] == "not_contacted", "status must not change"
    rows = outreach.skip_rows([people[0]], "skip", "Weak signal", "", None,
                              signal("sg_a", "2026-12-01"))
    assert "outreach_status" not in rows[0], "a skip row never carries outreach_status"


@check
def do_not_contact_unchanged():
    people = [person("p1", status="do_not_contact")]
    q = run(people, [signal("sg_a", "2026-12-01")])
    assert "p1" in {c["person"]["person_id"] for c in q["finished"]}
    assert "p1" not in invite_ids(q) and "p1" not in skipped_ids(q)


@check
def new_signal_brings_skipped_person_back():
    people = [person("p1")]
    signals = [signal("sg_a", "2026-12-01"), signal("sg_b", "2027-03-01")]
    q = run(people, signals, [skip("p1", "sg_a")])
    assert "p1" in invite_ids(q), "a newer signal must end the skip"


@check
def snooze_hides_until_its_date():
    people = [person("p1")]
    sigs = [signal("sg_a", "2026-12-01")]
    s = skip("p1", "sg_a", kind="snooze", until="2027-06-09")
    assert "p1" in skipped_ids(run(people, sigs, [s], today=date(2027, 6, 8)))
    assert "p1" in invite_ids(run(people, sigs, [s], today=date(2027, 6, 9))), \
        "back on the list on the snooze date"


@check
def new_signal_ends_snooze_early():
    people = [person("p1")]
    sigs = [signal("sg_a", "2026-12-01"), signal("sg_b", "2027-02-01")]
    s = skip("p1", "sg_a", kind="snooze", until="2028-06-09")
    assert "p1" in invite_ids(run(people, sigs, [s], today=date(2027, 2, 2)))


@check
def undo_restores():
    people = [person("p1")]
    s = skip("p1", "sg_a", undone="2026-12-09T11:00:00")
    assert "p1" in invite_ids(run(people, [signal("sg_a", "2026-12-01")], [s]))


@check
def whole_firm_skip_is_one_row_per_person():
    people = [person("p1"), person("p2"), person("p3")]
    rows = outreach.skip_rows(people, "skip", "Recently closed fund", "", None,
                              signal("sg_a", "2026-12-01"))
    assert [r["person_id"] for r in rows] == ["p1", "p2", "p3"]
    q = run(people, [signal("sg_a", "2026-12-01")], rows)
    assert not invite_ids(q) and skipped_ids(q) == {"p1", "p2", "p3"}


@check
def t2_due_three_working_days_after_t1():
    p = person("p1", status="t1_sent")
    t1 = [{"person_id": "p1", "touch_type": "t1", "date": "2026-12-09"}]  # Wed
    assert outreach.stage(p, t1, date(2026, 12, 11)) == ("waiting", date(2026, 12, 14))
    assert outreach.stage(p, t1, date(2026, 12, 14)) == ("t2", date(2026, 12, 14))  # Mon


@check
def t3_due_three_working_days_after_t2():
    p = person("p1", status="t1_sent")
    touches = [{"person_id": "p1", "touch_type": "t1", "date": "2026-12-09"},
               {"person_id": "p1", "touch_type": "t2", "date": "2026-12-14"}]  # Mon
    assert outreach.stage(p, touches, date(2026, 12, 16))[0] == "waiting"
    assert outreach.stage(p, touches, date(2026, 12, 17)) == ("t3", date(2026, 12, 17))


@check
def tracking_after_t1_shows_t2_due():
    p = person("p1", status="t1_sent")
    t1 = [{"person_id": "p1", "touch_type": "t1", "date": "2026-12-09", "outcome": ""}]
    tr = outreach.tracking(p, t1, [], "sg_a", TODAY)
    assert tr["last_touch"] == "t1" and tr["t1_sent_date"] == "2026-12-09"
    assert tr["next_step"] == "send T2" and tr["next_step_due"] == "2026-12-14", tr
    assert tr["skip_status"] == ""


@check
def tracking_invited_waits_to_accept():
    p = person("p1", status="invited")
    inv = [{"person_id": "p1", "touch_type": "invite", "date": "2026-12-08", "outcome": ""}]
    tr = outreach.tracking(p, inv, [], "sg_a", TODAY)
    assert tr["next_step"] == "wait to accept" and tr["next_step_due"] == "", tr


@check
def tracking_skip_snooze_restore_and_new_signal():
    p = person("p1")
    s = skip("p1", "sg_a")
    s.update(reason="Weak signal", reason_detail="")
    assert outreach.tracking(p, [], [s], "sg_a", TODAY)["skip_status"] == "skipped"
    z = skip("p1", "sg_a", kind="snooze", until="2027-06-09")
    z.update(reason_detail="")
    tr = outreach.tracking(p, [], [z], "sg_a", TODAY)
    assert tr["skip_status"] == "snoozed" and tr["skip_until"] == "2027-06-09", tr
    assert outreach.tracking(p, [], [z], "sg_b", TODAY)["skip_status"] == "", "new signal"
    done = dict(s, undone_at="2026-12-09T12:00:00")
    assert outreach.tracking(p, [], [done], "sg_a", TODAY)["skip_status"] == "", "restored"
    assert outreach.tracking(p, [], [s], "sg_a", TODAY)["next_step"] == "invite"


@check
def tracking_reply_outcome():
    p = person("p1", status="replied")
    hist = [{"person_id": "p1", "touch_type": "t1", "date": "2026-12-09", "outcome": ""},
            {"person_id": "p1", "touch_type": "reply_in", "date": "2026-12-10",
             "outcome": "positive"}]
    tr = outreach.tracking(p, hist, [], "sg_a", TODAY)
    assert tr["last_outcome"] == "positive" and tr["next_step"] == "reply", tr


@check
def invited_not_accepted_can_be_skipped():
    p = person("p1", status="invited")
    inv = [{"person_id": "p1", "touch_type": "invite", "date": "2026-12-01", "outcome": ""}]
    sigs = [signal("sg_a", "2026-12-01")]
    q = run([p], sigs, [skip("p1", "sg_a")], touches=inv)
    assert "p1" in skipped_ids(q) and not q["waiting"], "skipped from Waiting to accept"
    assert p["outreach_status"] == "invited", "status unchanged"
    q = run([p], sigs, [skip("p1", "sg_a", undone="2026-12-09T12:00:00")], touches=inv)
    assert [c["person"]["person_id"] for c in q["waiting"]] == ["p1"], "restore -> Waiting"


@check
def stats_funnel():
    inv = lambda pid, d="2026-12-01": {"person_id": pid, "touch_type": "invite", "date": d,
                                       "outcome": ""}
    people = [person("a", status="invited"),                       # invited only
              dict(person("b", status="t1_sent"), accepted_date="2026-12-03"),
              dict(person("c", status="meeting_booked"), accepted_date="2026-12-03"),
              person("d")]                                         # never invited
    touches = [inv("a"), inv("b"), inv("c"),
               {"person_id": "b", "touch_type": "t1", "date": "2026-12-04", "outcome": ""},
               {"person_id": "c", "touch_type": "t1", "date": "2026-12-04", "outcome": ""},
               {"person_id": "c", "touch_type": "reply_in", "date": "2026-12-05",
                "outcome": "meeting_booked"}]
    rows = outreach.stats(people, touches, ACCOUNTS)
    count = lambda k: sum(r[k] for r in rows)
    assert len(rows) == 3, "d was never invited"
    assert (count("accepted"), count("t1"), count("replied"), count("meeting")) == (2, 2, 1, 1)
    assert outreach.rate(count("accepted"), len(rows)) == "67%"
    assert outreach.stats(people, touches, ACCOUNTS, since=date(2026, 12, 2)) == []


if __name__ == "__main__":
    failed = 0
    for fn in CHECKS:
        try:
            fn()
            print(f"ok    {fn.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL  {fn.__name__}: {e}")
    print(f"\n{len(CHECKS) - failed} of {len(CHECKS)} passed")
    sys.exit(1 if failed else 0)
