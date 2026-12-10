"""Step 5: local outreach app. Run with:  streamlit run outreach_app.py

One page in the browser showing today's LinkedIn work (who to invite, who accepted
and needs a T1, who is due a T2 / T3, who replied) with a button per action. Every
click is logged in the Google Sheet (Touches + People) by outreach.py, so the Sheet
stays the single record of who was contacted.
"""

from datetime import date, datetime

import streamlit as st

import clay_posts
import config
import drafts
import outreach

st.set_page_config(page_title="Scout outreach", layout="wide")


# The Sheet is read once and kept in memory; clicks update that copy directly, so
# a click never re-reads the Sheet (that re-read was ~2.4s of each click's lag).
# cache_resource, not cache_data: it hands back the same objects every rerun, so
# the in-memory updates stick. "Reload from Sheet" reads it afresh.
@st.cache_resource(show_spinner="Reading the Google Sheet...")
def data():
    people, accounts, touches, signals = outreach.load()
    return {"people": people, "accounts": accounts, "touches": touches, "signals": signals,
            "posts": clay_posts.all_posts(), "skips": outreach.load_skips()}


@st.cache_resource(show_spinner="Loading customer profiles for name-drops...")
def name_drop_profiles():
    """Current customers (Exclusions tab) with their cached public profiles. Only a
    customer added since the last build costs anything (~3 cents)."""
    profiles, _ = drafts.customer_profiles(log=lambda *_: None)
    return profiles


@st.cache_resource(show_spinner=False)
def writer():
    """Open tabs, headers and person_id -> row, kept between clicks (was ~1.3s a click)."""
    return outreach.Writer()


def done(person):
    """Cards already acted on since the page was last drawn in full."""
    return st.session_state.setdefault("done", {}).get(str(person["person_id"]))


def do(person, action, message_key=None, outcome_key=None):
    """Button callback: runs before the card is redrawn, so no extra rerun is needed
    (and, the card being a fragment, only that card is redrawn). Shows the change at
    once, then writes it (2 calls to the Sheet). If the write fails, the change is
    undone in memory and the card shows the error."""
    ss = st.session_state
    message = ss.get(message_key, "") if message_key else ""
    outcome = ss.get(outcome_key, "") if outcome_key else ""
    pid = str(person["person_id"])
    d = data()
    touch, updates = outreach.plan_action(person, action, message, outcome)
    before = outreach.apply_in_memory(person, d["touches"], touch, updates)
    # The People tracking columns (next step, due date, last touch...) go in the same
    # single request, so the Sheet always shows what the app shows.
    track = outreach.tracking_for(person, d["touches"], d["skips"], d["signals"])
    before.update({k: person.get(k, "") for k in track if k not in before})
    person.update(track)
    try:
        writer().write(pid, touch, dict(updates, **track))
    except Exception as e:  # show the problem instead of a blank crash
        outreach.undo_in_memory(person, d["touches"], touch, before)
        ss.setdefault("errors", {})[pid] = f"Could not write to the Sheet, nothing changed: {e}"
        return
    # The card shows a one-line "logged"; the person moves to their new queue next
    # time the page is drawn in full (switching page or reloading).
    ss.setdefault("done", {})[pid] = action.replace("_", " ")
    if action == "accepted":
        # Posts are pulled from Clay only once someone has accepted (Clay credits are
        # spent on people we are about to message), so they are ready for the T1.
        if clay_posts.configured() and str(person.get("linkedin_url", "")).strip():
            fetch_posts(person)
        else:
            note(person, "Posts not requested: Clay posts not set up yet "
                         "(docs/clay-posts.md) or no LinkedIn URL.")


def note(person, text):
    st.session_state.setdefault("notes", {})[str(person["person_id"])] = text


def fetch_posts(person):
    """Callback: ask Clay for this person's recent posts (spends Clay credits once)."""
    try:
        clay_posts.request(person)
    except Exception as e:
        st.session_state.setdefault("errors", {})[str(person["person_id"])] = str(e)
        return
    note(person, "Asked Clay for posts. They usually arrive within a minute or two: "
                 "click Check for new posts.")


def check_posts(person):
    """Callback: re-read the LinkedIn Posts tab for this person (free)."""
    posts = clay_posts.latest(person["person_id"])
    if posts is None:
        note(person, "No posts from Clay yet.")
        return
    data()["posts"][str(person["person_id"])] = posts
    note(person, f"{len(posts)} posts loaded from Clay.")


def suggest_t1(card, msg_key):
    """Callback: one Sonnet call drafts the T1 into the message box, and the draft is
    saved to People.t1_draft so it survives a reload."""
    p = card["person"]
    pid = str(p["person_id"])
    posts = data()["posts"].get(pid) or []
    rest, _ = drafts.firm_rest(p, data()["people"], data()["touches"])
    try:
        result, cost = drafts.draft_t1(p, card["account"], card.get("signal"), posts,
                                       name_drop_profiles(), rest)
        writer().write(pid, None, {"t1_draft": result["message"]})
    except Exception as e:
        st.session_state.setdefault("errors", {})[pid] = f"Could not draft T1: {e}"
        return
    p["t1_draft"] = result["message"]
    st.session_state[msg_key] = result["message"]
    st.session_state.setdefault("t1_info", {})[pid] = dict(result, cost=cost)


def edit_with_claude(card, msg_key, ask_key):
    """Callback: Claude rewrites the message in the box as instructed. The previous
    version is kept so "Undo last edit" can put it back."""
    ss, p = st.session_state, card["person"]
    pid = str(p["person_id"])
    instruction = ss.get(ask_key, "").strip()
    if not instruction:
        ss.setdefault("errors", {})[pid] = "Type how you want the message changed first."
        return
    current = ss.get(msg_key, "")
    try:
        result, cost = drafts.edit_message(current, instruction, p, card["account"],
                                           card.get("signal"),
                                           data()["posts"].get(pid) or [],
                                           name_drop_profiles())
        writer().write(pid, None, {"t1_draft": result["message"]})
    except Exception as e:
        ss.setdefault("errors", {})[pid] = f"Could not edit: {e}"
        return
    ss.setdefault("versions", {}).setdefault(msg_key, []).append(current)
    ss[msg_key] = result["message"]
    p["t1_draft"] = result["message"]
    ss[ask_key] = ""   # ready for the next instruction
    ss.setdefault("edit_info", {})[pid] = dict(result, cost=cost, instruction=instruction)


def undo_edit(card, msg_key):
    ss = st.session_state
    versions = ss.setdefault("versions", {}).get(msg_key)
    if versions:
        ss[msg_key] = versions.pop()
        ss.setdefault("edit_info", {}).pop(str(card["person"]["person_id"]), None)


def copy_box(text):
    """The message in a box with Streamlit's copy icon (top right), to paste into
    LinkedIn; the LinkedIn profile button is at the top of the card."""
    if text.strip():
        st.caption("Copy to paste into LinkedIn: click the copy icon at the top right "
                   "of the box below.")
        st.code(text, language=None, wrap_lines=True)


def edit_panel(card, key, msg_key):
    """Right-hand side of a T1 card: tell Claude how to change the message."""
    pid = str(card["person"]["person_id"])
    ask_key = f"ask_{key}"
    st.text_area("Tell Claude how to change this message", key=ask_key, height=100,
                 placeholder="e.g. shorter · warmer opener · use HCVC instead of ETF Partners "
                             "· quote her post on LP relationships")
    c1, c2 = st.columns(2)
    c1.button("Edit with Claude (~2 cents)", key=f"edit_{key}", type="primary",
              on_click=edit_with_claude, args=(card, msg_key, ask_key),
              use_container_width=True)
    c2.button("Undo last edit", key=f"undo_{key}", on_click=undo_edit, args=(card, msg_key),
              disabled=not st.session_state.get("versions", {}).get(msg_key),
              use_container_width=True)
    info = st.session_state.get("edit_info", {}).get(pid)
    if info:
        st.caption(f"“{info['instruction']}” → {info['changed']} · cost ${info['cost']:.3f}")
        for w in info["warnings"]:
            st.warning(w)


def t1_tools(card, key, msg_key):
    """Posts (fetched from Clay on request) and the Suggest T1 button."""
    p = card["person"]
    pid = str(p["person_id"])
    posts = data()["posts"].get(pid)
    label = (f"LinkedIn posts ({len(posts)})" if posts is not None
             else "LinkedIn posts (not fetched)")
    with st.expander(label, expanded=bool(posts)):
        for post in (posts or [])[:10]:
            kind = "repost" if post["is_repost"] else "own post"
            st.markdown(f"**{post['date'] or 'date unknown'}** · {kind}"
                        + (f" · [link]({post['url']})" if post["url"] else ""))
            st.caption(post["text"][:500])
        c1, c2 = st.columns(2)
        # Posts are requested automatically on "Accepted"; this is a manual retry.
        c1.button("Fetch posts again", key=f"fetch_{key}", on_click=fetch_posts,
                  args=(p,), disabled=not clay_posts.configured(),
                  help=None if clay_posts.configured()
                  else "Set up the Clay table first (docs/clay-posts.md)")
        c2.button("Check for new posts", key=f"check_{key}", on_click=check_posts, args=(p,))
    rest, source = drafts.firm_rest(p, data()["people"], data()["touches"])
    if rest:
        st.caption(f"Paragraphs 2 and 3 reused from {source}: only the first line is new.")
    st.button("Suggest first line (Sonnet, ~1 cent)" if rest
              else "Suggest T1 (Sonnet, ~2 cents)", key=f"suggest_{key}",
              on_click=suggest_t1, args=(card, msg_key))
    info = st.session_state.setdefault("t1_info", {}).get(pid)
    if info:
        st.caption(f"Hook: {info['hook_source']} · Name-drops: "
                   f"{', '.join(info['name_drops']) or 'none'} ({info['name_drop_why']}) · "
                   f"cost ${info['cost']:.3f}")
        for w in info["warnings"]:
            st.warning(w)
        with st.expander("Other first lines"):
            for o in info["openers"]:
                st.markdown(f"• {o['text']}  \n:gray[{o['why']}]")


def show_error(person):
    msg = st.session_state.setdefault("errors", {}).pop(str(person["person_id"]), None)
    if msg:
        st.error(msg)
    info = st.session_state.setdefault("notes", {}).pop(str(person["person_id"]), None)
    if info:
        st.info(info)


def done_line(person):
    """A one-line stand-in for a card that has just been acted on."""
    show_error(person)
    action = done(person)
    if action:
        st.success(f"{person['full_name']}: {action} logged", icon="✅")
        return True
    return False


def save_url(p, input_key):
    """Callback for Save URL: write the pasted link (only into a blank cell)."""
    url = st.session_state.get(input_key, "")
    try:
        outreach.set_linkedin_url(p, url)
    except Exception as e:
        st.session_state.setdefault("errors", {})[str(p["person_id"])] = str(e)
        return
    p["linkedin_url"], p["linkedin_url_source"] = url.strip(), "manual"


def url_box(p, key):
    """For people with no LinkedIn URL yet: paste one and save it to People."""
    c1, c2 = st.columns([4, 1])
    c1.text_input("No LinkedIn URL yet: paste it here", key=f"url_{key}",
                  placeholder="https://www.linkedin.com/in/...")
    c2.button("Save URL", key=f"saveurl_{key}", on_click=save_url, args=(p, f"url_{key}"))


def header(card):
    """The person's line. Firm details are shown once, in the firm block above."""
    p = card["person"]
    url = str(p["linkedin_url"]).strip()
    c1, c2 = st.columns([4, 1])
    c1.markdown(f"**{p['full_name']}** · {p['title']}")
    if url:
        c2.link_button("LinkedIn profile", url)
    else:
        url_box(p, p["person_id"])


def invite_all(firm_cards):
    """Callback: mark everyone shown for a firm as invited, exactly as their own
    Invited buttons would (Touches row, status, invite_date, tracking), in two Sheet
    requests. If the write fails, nobody changes."""
    d, ss = data(), st.session_state
    people = [c["person"] for c in firm_cards if not done(c["person"])]
    touches, updates, undo = [], {}, []
    for p in people:
        touch, upd = outreach.plan_action(p, "invited")
        before = outreach.apply_in_memory(p, d["touches"], touch, upd)
        track = outreach.tracking_for(p, d["touches"], d["skips"], d["signals"])
        before.update({k: p.get(k, "") for k in track if k not in before})
        p.update(track)
        touches.append(touch)
        updates[str(p["person_id"])] = dict(upd, **track)
        undo.append((p, touch, before))
    try:
        writer().write_many(touches, updates)
    except Exception as e:
        for p, touch, before in undo:
            outreach.undo_in_memory(p, d["touches"], touch, before)
        ss.setdefault("errors", {})[str(people[0]["person_id"])] = (
            f"Could not mark the firm as invited, nothing changed: {e}")
        return
    for p in people:
        ss.setdefault("done", {})[str(p["person_id"])] = "invited"


def open_profiles(urls):
    """Callback: open every profile in a new tab of the Mac's default browser. The
    app runs on this Mac, so Python can open them directly (a web page opening many
    tabs at once is stopped by the browser's pop-up blocker)."""
    import webbrowser
    for url in urls:
        webbrowser.open_new_tab(url)


def by_firm(cards, show_card, firm_button=False):
    """Draw cards grouped by firm, in queue order: one bordered block per firm with
    the firm's name, why it is a target and its signal source, then its people.
    firm_button: a "Mark all as invited" button per firm (To invite page)."""
    groups = {}
    for card in cards:
        groups.setdefault(card["person"]["account_id"], []).append(card)
    for firm_cards in groups.values():
        first = firm_cards[0]
        with st.container(border=True):
            if firm_button:
                h1, h3, h2 = st.columns([3, 1, 1])
                h1.subheader(f"{first['person']['firm_name']}  ({len(firm_cards)})")
                urls = [str(c["person"]["linkedin_url"]).strip() for c in firm_cards
                        if str(c["person"]["linkedin_url"]).strip()]
                missing = len(firm_cards) - len(urls)
                h3.button(f"Open {len(urls)} LinkedIn profiles"
                          + (f" ({missing} without URL)" if missing else ""),
                          key=f"openall_{first['person']['account_id']}",
                          icon=":material/open_in_new:", on_click=open_profiles,
                          args=(urls,), disabled=not urls, use_container_width=True)
                h2.button(f"Mark all {len(firm_cards)} as invited",
                          key=f"invall_{first['person']['account_id']}",
                          icon=":material/done_all:", on_click=invite_all,
                          args=(firm_cards,), use_container_width=True)
            else:
                st.subheader(f"{first['person']['firm_name']}  ({len(firm_cards)})")
            st.caption(first["reason"])
            c1, c2, c3 = st.columns([4, 1, 1])
            c1.caption(first["source"])
            if first["source_url"]:
                c2.link_button("Signal source", first["source_url"])
            # The page people.py read the team from, else the firm's home page.
            if first["team_page"]:
                c3.link_button("Team page", first["team_page"])
            elif first["website"]:
                c3.link_button("Website", first["website"])
            for card in firm_cards:
                show_card(card)


def show_history(card):
    if card["touches"]:
        with st.expander(f"History ({len(card['touches'])})"):
            for t in card["touches"]:
                line = f"{t['date']} · {t['touch_type']}"
                if t["outcome"]:
                    line += f" · {t['outcome']}"
                st.write(line)
                if t["message_text"]:
                    st.caption(t["message_text"])


def reply_buttons(card, key):
    """'They replied' controls, shared by every message queue."""
    p = card["person"]
    c1, c2, c3 = st.columns(3)
    c1.selectbox("Reply was", ["positive", "neutral", "negative"],
                           key=f"oc_{key}", label_visibility="collapsed")
    c1.button("They replied", key=f"rep_{key}", on_click=do, args=(p, "replied"),
              kwargs={"outcome_key": f"oc_{key}"})
    c2.button("Meeting booked", key=f"mtg_{key}", on_click=do, args=(p, "meeting_booked"))
    c3.button("Not interested", key=f"ni_{key}", on_click=do, args=(p, "not_interested"))


@st.fragment
def message_card(card, queue):
    """T1 / T2 / T3 card: a message box (T1 prefilled with the draft) and a Sent button."""
    p = card["person"]
    if done_line(p):
        return
    key = f"{queue}_{p['person_id']}"
    with st.container(border=True):
        header(card)
        if card["due"]:
            st.caption(f"Due since {card['due'].isoformat()}")
        msg_key = f"msg_{key}"
        if msg_key not in st.session_state:
            # T1: the saved draft (if any); T2 / T3: Zaki's fixed wording.
            t1 = str(p["t1_draft"] or "")
            if queue == "t1" and not t1:
                # Free: a colleague's paragraphs 2 and 3 at the same firm, if any.
                rest, _ = drafts.firm_rest(p, data()["people"], data()["touches"])
                t1 = f"Hi {drafts.first_name(p)},\n\n{rest}" if rest else ""
            st.session_state[msg_key] = {"t1": t1, "t2": drafts.t2(p),
                                         "t3": drafts.t3(p)}[queue]
        if queue == "t1":
            t1_tools(card, key, msg_key)
        if queue == "t1" and st.session_state.get(msg_key, "").strip():
            # Once there is a message, the box to edit it with Claude sits next to it.
            left, right = st.columns([3, 2])
            with left:
                st.text_area("Message (what you actually sent is saved in Touches)",
                             key=msg_key, height=220)
            with right:
                edit_panel(card, key, msg_key)
        else:
            st.text_area("Message (what you actually sent is saved in Touches)",
                         key=msg_key, height=160)
        copy_box(st.session_state.get(msg_key, ""))
        st.button(f"Sent {queue.upper()}", key=f"sent_{key}", type="primary", on_click=do,
                  args=(p, f"sent_{queue}"), kwargs={"message_key": f"msg_{key}"})
        reply_buttons(card, key)
        show_history(card)


@st.fragment
def invite_card(card):
    p = card["person"]
    if done_line(p):
        return
    key = f"inv_{p['person_id']}"
    url = str(p["linkedin_url"]).strip()
    st.divider()
    c1, c2, c3, c4, c5, c6 = st.columns([4, 1, 1, 1, 1, 1])
    c1.markdown(f"**{p['full_name']}** · {p['title']}  \n"
                f":gray[{(p['role_bucket'] or 'unknown role').replace('_', ' ')}]")
    if url:
        c2.link_button("LinkedIn profile", url)
    c3.button("Invited", key=key, type="primary", on_click=do, args=(p, "invited"))
    with c4.popover("Skip"):
        skip_form(card, "skip", key)
    with c5.popover("Snooze"):
        skip_form(card, "snooze", key)
    c6.button("Do not contact", key=f"dnc_{key}", on_click=do, args=(p, "do_not_contact"))
    if not url:
        url_box(p, key)


# --- Skip / snooze ------------------------------------------------------------------

def add_months(day, months):
    import calendar
    y, m = divmod(day.month - 1 + months, 12)
    y, m = day.year + y, m + 1
    return day.replace(year=y, month=m, day=min(day.day, calendar.monthrange(y, m)[1]))


SNOOZE_CHOICES = [f"{n} months" for n in config.SNOOZE_MONTHS] + ["Custom date"]


def _snooze_label(reason):
    months = config.SNOOZE_MONTHS_BY_REASON.get(reason, config.SNOOZE_DEFAULT_MONTHS)
    return f"{months} months"


def reason_changed(kind, key):
    """Callback: a reason sets the sensible defaults ("Recently closed fund" -> whole
    firm, 18 months); both can still be changed by hand."""
    ss = st.session_state
    reason = ss[f"r_{kind}_{key}"]
    ss[f"f_{kind}_{key}"] = reason in config.SKIP_WHOLE_FIRM_BY_DEFAULT
    if kind == "snooze":
        ss[f"m_{key}"] = _snooze_label(reason)


def skip_form(card, kind, key):
    """The Skip / Snooze form inside its popover."""
    ss = st.session_state
    if f"r_{kind}_{key}" not in ss:   # defaults follow the first reason in the list
        ss[f"r_{kind}_{key}"] = config.SKIP_REASONS[0]
        ss[f"f_{kind}_{key}"] = config.SKIP_REASONS[0] in config.SKIP_WHOLE_FIRM_BY_DEFAULT
        ss[f"m_{key}"] = _snooze_label(config.SKIP_REASONS[0])
    st.selectbox("Reason", config.SKIP_REASONS, key=f"r_{kind}_{key}",
                 on_change=reason_changed, args=(kind, key))
    st.text_input("Details (needed for Other)", key=f"x_{kind}_{key}")
    if kind == "snooze":
        st.radio("Snooze for", SNOOZE_CHOICES, key=f"m_{key}", horizontal=True)
        if ss.get(f"m_{key}") == "Custom date":
            st.date_input("Until", key=f"d_{key}", min_value=date.today(),
                          value=add_months(date.today(), config.SNOOZE_DEFAULT_MONTHS))
    st.checkbox(f"Apply to everyone at {card['person']['firm_name']} not yet contacted",
                key=f"f_{kind}_{key}")
    st.button("Snooze" if kind == "snooze" else "Skip for this signal",
              key=f"go_{kind}_{key}", type="primary", on_click=do_skip, args=(card, kind, key))


def do_skip(card, kind, key):
    """Callback: write the skip / snooze (Skips tab + a note on each person). Never
    touches outreach_status, so Do not contact is unaffected."""
    ss, p = st.session_state, card["person"]
    reason, detail = ss[f"r_{kind}_{key}"], ss.get(f"x_{kind}_{key}", "")
    if reason == "Other" and not detail.strip():
        ss.setdefault("errors", {})[str(p["person_id"])] = "Add a detail for 'Other'."
        return
    until = None
    if kind == "snooze":
        choice = ss[f"m_{key}"]
        until = (ss.get(f"d_{key}") if choice == "Custom date"
                 else add_months(date.today(), int(choice.split()[0])))
    d = data()
    targets = [p]
    if ss.get(f"f_{kind}_{key}"):
        # Everyone at the firm not yet contacted (including people not shown yet),
        # except anyone already skipped on this same signal.
        sid = outreach.signal_id(card.get("signal"))
        already = {s["person_id"] for s in d["skips"]
                   if outreach.active_skip([s], sid, date.today())}
        targets = [p] + [x for x in d["people"] if x["account_id"] == p["account_id"]
                         and x is not p
                         and (str(x["outreach_status"]).strip() or "not_contacted")
                         == "not_contacted" and str(x["person_id"]) not in already]
    rows = outreach.skip_rows(targets, kind, reason, detail, until, card.get("signal"))
    try:
        writer().add_skips(rows)
        writer().add_notes({r["person_id"]: outreach.skip_note(r) for r in rows})
    except Exception as e:
        ss.setdefault("errors", {})[str(p["person_id"])] = (
            f"Could not save the {kind}: {e}" + (" (has the Skips tab been created?)"
                                                 if "Skips" in str(e) else ""))
        return
    d["skips"].extend(rows)
    track_people(targets)
    for x in targets:
        x["notes"] = (str(x.get("notes") or "") + " | " if x.get("notes") else "") + \
            outreach.skip_note(next(r for r in rows if r["person_id"] == str(x["person_id"])))
        ss.setdefault("done", {})[str(x["person_id"])] = (
            f"snoozed until {until.isoformat()}" if until else "skipped for this signal")


def track_people(people):
    """Refresh the People tracking columns (skip_status, skip_reason...) for these
    people in one request. A failure here is shown but does not undo the skip: the
    Skips tab already has it, and Reload from Sheet re-syncs the columns."""
    d = data()
    updates = {}
    for x in people:
        track = outreach.tracking_for(x, d["touches"], d["skips"], d["signals"])
        x.update(track)
        updates[str(x["person_id"])] = track
    try:
        writer().update_people(updates)
    except Exception as e:
        st.session_state.setdefault("errors", {})[str(people[0]["person_id"])] = (
            f"Saved, but the People tracking columns were not updated ({e}). "
            "Reload from Sheet fixes them.")


def restore(card):
    """Callback: undo a skip / snooze; the person is back on To invite."""
    ss, s, p = st.session_state, card["skip"], card["person"]
    now = datetime.now().isoformat(timespec="seconds")
    try:
        writer().undo_skip(s["skip_id"], now)
        writer().add_notes({str(p["person_id"]): f"restored to list {now[:10]} by "
                                                 f"{config.OUTREACH_SENT_BY}"})
    except Exception as e:
        ss.setdefault("errors", {})[str(p["person_id"])] = f"Could not restore: {e}"
        return
    s["undone_at"] = now
    track_people([p])
    ss.setdefault("done", {})[str(p["person_id"])] = "restored to To invite"


def skip_line(s):
    """One line describing a skip / snooze for the cards and Search."""
    what = (f"Snoozed until {s['snooze_until']}" if s["kind"] == "snooze" else "Skipped")
    why = s["reason"] + (f" ({s['reason_detail']})" if s.get("reason_detail") else "")
    return (f"{what} by {s['skipped_by']} on {str(s['skipped_at'])[:10]}: {why} · "
            f"signal {s['signal_id'] or 'none'}")


@st.fragment
def skipped_card(card):
    p = card["person"]
    if done_line(p):
        return
    st.divider()
    c1, c2 = st.columns([5, 1])
    c1.markdown(f"**{p['full_name']}** · {p['title']}  \n:gray[{skip_line(card['skip'])}]")
    c2.button("Restore to list", key=f"restore_{p['person_id']}", on_click=restore,
              args=(card,))


def show_stats():
    """Stats page: the outreach funnel from People and Touches (free, no AI)."""
    import pandas as pd
    from datetime import timedelta
    rows = outreach.stats(people, touches, accounts)
    n = len(rows)
    c = {k: sum(r[k] for r in rows) for k in ("accepted", "t1", "replied", "positive",
                                              "meeting", "not_interested", "do_not_contact")}
    st.subheader("Funnel (all time)")
    m = st.columns(6)
    m[0].metric("Invites sent", n)
    m[1].metric("Accepted", c["accepted"], help="Marked Accepted, or messaged since")
    m[2].metric("Connection rate", outreach.rate(c["accepted"], n), help="Accepted ÷ invited")
    m[3].metric("T1s sent", c["t1"])
    m[4].metric("Reply rate", outreach.rate(c["replied"], c["t1"]),
                help="People who replied ÷ people sent a T1")
    m[5].metric("Meetings booked", c["meeting"],
                help=f"Meeting rate {outreach.rate(c['meeting'], c['t1'])} of T1s sent")
    m = st.columns(6)
    m[0].metric("Replies", c["replied"])
    m[1].metric("Positive replies", c["positive"])
    m[2].metric("Not interested", c["not_interested"])
    m[3].metric("Do not contact", c["do_not_contact"])
    pending = [x for x in q["waiting"] if not x["due"]]
    ages = [(date.today() - d).days for d in
            (outreach.parse_day(x["person"]["invite_date"]) for x in pending) if d]
    m[4].metric("Waiting to accept", len(pending),
                help=f"Average invite age {sum(ages) / len(ages):.0f} days" if ages else None)
    m[5].metric("Skipped / snoozed", len(q["skipped"]))

    st.subheader("Last 7 days")
    week = date.today() - timedelta(days=6)
    recent = lambda kind: sum(1 for x in touches if x["touch_type"] == kind
                              and (outreach.parse_day(x["date"]) or date.min) >= week)
    accepted_7 = sum(1 for p in people
                     if (outreach.parse_day(p.get("accepted_date")) or date.min) >= week)
    meetings_7 = sum(1 for x in touches if x["outcome"] == "meeting_booked"
                     and (outreach.parse_day(x["date"]) or date.min) >= week)
    m = st.columns(6)
    m[0].metric("Invites sent", recent("invite"),
                help=f"Weekly target {config.INVITES_PER_WEEK}")
    m[1].metric("Accepted", accepted_7)
    m[2].metric("T1s sent", recent("t1"))
    m[3].metric("T2 / T3 sent", recent("t2") + recent("t3"))
    m[4].metric("Replies", recent("reply_in"))
    m[5].metric("Meetings booked", meetings_7)

    if rows:
        def table(key, title):
            df = pd.DataFrame(rows)
            g = df.groupby(key).agg(invited=("invited", "sum"), accepted=("accepted", "sum"),
                                    t1_sent=("t1", "sum"), replied=("replied", "sum"),
                                    meetings=("meeting", "sum")).reset_index()
            g["connection rate"] = [outreach.rate(a, i) for a, i in zip(g.accepted, g.invited)]
            g["reply rate"] = [outreach.rate(r, s) for r, s in zip(g.replied, g.t1_sent)]
            st.subheader(title)
            st.dataframe(g.rename(columns={key: title.split(" by ")[-1].capitalize()}),
                         hide_index=True, use_container_width=True)
        table("role", "Results by role")
        table("firm_type", "Results by firm type")
    st.caption("Rates need a few weeks of data to mean much. Accepts only count once you "
               "click Accepted, so keep Waiting up to date.")


def nice_date(day):
    return day.strftime("%a %-d %b")


def days_away(day):
    n = (day - date.today()).days
    if n == 0:
        return "today"
    if n > 0:
        return f"in {n} day{'s' if n != 1 else ''}"
    return f"{-n} day{'s' if n != -1 else ''} ago"


def next_touch(card):
    """T2 after a T1, T3 after a T2 (the only follow-ups that are scheduled)."""
    return "T3" if any(t["touch_type"] == "t2" for t in card["touches"]) else "T2"


@st.fragment
def waiting_card(card):
    p = card["person"]
    if done_line(p):
        return
    key = f"wait_{p['person_id']}"
    with st.container(border=True):
        header(card)
        if card["due"]:
            st.markdown(f"**Next: {next_touch(card)} on {nice_date(card['due'])}** "
                        f"({days_away(card['due'])})")
            reply_buttons(card, key)
        else:
            invited = outreach.parse_day(p["invite_date"])
            st.caption(f"Invited {nice_date(invited) + ' (' + days_away(invited) + ')' if invited else '(date unknown)'}: "
                       "waiting to accept")
            c1, c2, c3, c4 = st.columns(4)
            c1.button("Accepted", key=key, type="primary", on_click=do, args=(p, "accepted"))
            with c2.popover("Skip"):
                skip_form(card, "skip", key)
            with c3.popover("Snooze"):
                skip_form(card, "snooze", key)
            c4.button("Do not contact", key=f"dnc_{key}", on_click=do,
                      args=(p, "do_not_contact"))
        show_history(card)


@st.fragment
def replied_card(card):
    p = card["person"]
    if done_line(p):
        return
    key = f"rpl_{p['person_id']}"
    with st.container(border=True):
        header(card)
        st.text_area("Your reply", key=f"msg_{key}", height=120)
        c1, c2, c3 = st.columns(3)
        c1.button("Sent reply", key=key, type="primary", on_click=do, args=(p, "sent_reply"),
                  kwargs={"message_key": f"msg_{key}"})
        c2.button("Meeting booked", key=f"mtg_{key}", on_click=do, args=(p, "meeting_booked"))
        c3.button("Not interested", key=f"ni_{key}", on_click=do, args=(p, "not_interested"))
        show_history(card)


def search(people, touches):
    term = st.text_input("Search a person or firm").strip().lower()
    if not term:
        return
    hist = outreach.history(touches)
    hits = [p for p in people
            if term in str(p["full_name"]).lower() or term in str(p["firm_name"]).lower()]
    st.caption(f"{len(hits)} people")
    for p in hits[:50]:
        with st.container(border=True):
            st.markdown(f"**{p['full_name']}** · {p['title']} · {p['firm_name']} · "
                        f"`{p['outreach_status'] or 'not_contacted'}`")
            for t in hist.get(str(p["person_id"]), []):
                st.write(f"{t['date']} · {t['touch_type']} {t['outcome']}")
            for s in data()["skips"]:
                if str(s["person_id"]) == str(p["person_id"]):
                    st.caption(skip_line(s) + (f" · restored {str(s['undone_at'])[:10]}"
                                               if s.get("undone_at") else ""))


# --- Page -------------------------------------------------------------------

d = data()
people, accounts, touches, signals = d["people"], d["accounts"], d["touches"], d["signals"]
q = outreach.queues(people, accounts, touches, signals, skips=d["skips"])
st.session_state["done"] = {}   # a full redraw puts everyone in their new queue

st.title("Scout outreach")
with st.sidebar:
    st.metric("Invites in the last 7 days",
              f"{outreach.invites_this_week(touches)} / {config.INVITES_PER_WEEK}")
    st.caption(f"T2 {config.T2_AFTER_DAYS} working days after T1; T3 "
               f"{config.T3_AFTER_DAYS} working days "
               f"after T2; max {config.MAX_PEOPLE_PER_FIRM} people per firm.")
    st.caption(f"Today: {date.today().isoformat()}")
    st.button("Stats", icon=":material/insights:", use_container_width=True,
              type="primary" if st.session_state.get("page") == "stats" else "secondary",
              on_click=lambda: st.session_state.update(page="stats"))
    if st.button("Reload from Sheet"):
        # Also re-syncs the People tracking columns (e.g. a snooze that has ended or
        # a new signal from the Monday monitor changes them without any click).
        with st.spinner("Syncing the People tab..."):
            outreach.sync_people(log=lambda *_: None)
        data.clear()
        writer.clear()
        st.rerun()

# Page buttons instead of st.tabs: tabs jump back to the first one on every rerun.
# The chosen page lives in session_state and only that page is drawn. (A radio was
# tried: Streamlit resets one whose labels change, and the labels carry counts.)
PAGES = {"t1": "Send T1", "t2": "T2 due", "t3": "T3 due", "replied": "Replied",
         "invite": "To invite", "waiting": "Waiting", "skipped": "Skipped",
         "finished": "Finished", "search": "Search"}


def go(page_key):
    st.session_state["page"] = page_key


ICONS = {"t1": ":material/send:", "t2": ":material/reply:", "t3": ":material/reply_all:",
         "replied": ":material/forum:", "invite": ":material/person_add:",
         "waiting": ":material/hourglass_top:", "skipped": ":material/snooze:",
         "finished": ":material/task_alt:", "search": ":material/search:"}
# Pages with something to do today get a red dot when they are not empty.
ACTION_PAGES = {"t1", "t2", "t3", "replied"}


def counts(k):
    """'12 people · 4 firms' for a page."""
    cards = q.get(k, [])
    firms = len({c["person"]["account_id"] for c in cards})
    return (f"{len(cards)} {'person' if len(cards) == 1 else 'people'} · "
            f"{firms} {'firm' if firms == 1 else 'firms'}")


page = st.session_state.setdefault("page", "t1")
groups = [("Messages to send", ["t1", "t2", "t3", "replied"]),
          ("Pipeline", ["invite", "waiting", "skipped"]),
          ("Other", ["finished", "search"])]
cols = st.columns([4, 3, 2], gap="medium")
for col, (title, keys) in zip(cols, groups):
    with col:
        st.caption(title.upper())
        for c, k in zip(st.columns(len(keys)), keys):
            with c.container(border=True):
                st.button(PAGES[k], key=f"nav_{k}", icon=ICONS[k], on_click=go, args=(k,),
                          use_container_width=True,
                          type="primary" if k == page else "tertiary")
                if k == "search":
                    st.caption("any person or firm")
                else:
                    dot = ":red[●] " if k in ACTION_PAGES and q.get(k) else ""
                    st.caption(dot + counts(k))
st.divider()

if page in ("t1", "t2", "t3"):
    if not q[page]:
        st.info("Nothing due.")
    by_firm(q[page], lambda card: message_card(card, page))
elif page == "replied":
    if not q["replied"]:
        st.info("No open conversations.")
    by_firm(q["replied"], replied_card)
elif page == "invite":
    st.caption("Signal-priority firms first, then Tier A, then Tier B. "
               "Send the invite on LinkedIn, then click Invited.")
    by_firm(q["invite"], invite_card, firm_button=True)
elif page == "waiting":
    # Two kinds of waiting: messaged and a follow-up is booked for a date (soonest
    # first), or invited and not yet accepted (oldest invite first).
    scheduled = sorted((c for c in q["waiting"] if c["due"]), key=lambda c: c["due"])
    pending = sorted((c for c in q["waiting"] if not c["due"]),
                     key=lambda c: str(c["person"]["invite_date"] or "9999"))
    st.subheader(f"Follow-up scheduled ({len(scheduled)})")
    st.caption("Messaged, no reply yet. Each moves to T2 due / T3 due on its date.")
    if not scheduled:
        st.info("Nobody yet.")
    by_firm(scheduled, waiting_card)
    st.subheader(f"Waiting to accept ({len(pending)})")
    st.caption("Invited. Click Accepted when they accept, and they move to Send T1.")
    if not pending:
        st.info("Nobody yet.")
    by_firm(pending, waiting_card)
elif page == "stats":
    show_stats()
elif page == "skipped":
    st.caption("Skipped or snoozed from To invite or Waiting to accept. They come back "
               "by themselves (to the list they left) when "
               "their firm has a new signal, or a snooze reaches its date. "
               "Do not contact is a separate, permanent flag (under Finished).")
    if not q["skipped"]:
        st.info("Nobody skipped or snoozed.")
    by_firm(q["skipped"], skipped_card)
elif page == "finished":
    for card in q["finished"]:
        p = card["person"]
        st.write(f"{p['full_name']} · {p['firm_name']} · {p['outreach_status']}")
else:
    search(people, touches)
