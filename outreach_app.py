"""Step 5: local outreach app. Run with:  streamlit run outreach_app.py

One page in the browser showing today's LinkedIn work (who to invite, who accepted
and needs a T1, who is due a T2 / T3, who replied) with a button per action. Every
click is logged in the Google Sheet (Touches + People) by outreach.py, so the Sheet
stays the single record of who was contacted.
"""

from datetime import date

import streamlit as st

import config
import outreach

st.set_page_config(page_title="Scout outreach", layout="wide")


@st.cache_data(ttl=600, show_spinner="Reading the Google Sheet...")
def data():
    return outreach.load()


def do(person, action, message="", outcome=""):
    """Log an action, then re-read the Sheet so the card moves to its next queue."""
    try:
        outreach.log_action(person, action, message, outcome)
    except Exception as e:  # show the problem instead of a blank crash
        st.error(f"Could not write to the Sheet: {e}")
        return
    st.toast(f"{person['full_name']}: {action.replace('_', ' ')} logged")
    data.clear()
    st.rerun()


def url_box(p, key):
    """For people with no LinkedIn URL yet: paste one and save it to People."""
    c1, c2 = st.columns([4, 1])
    url = c1.text_input("No LinkedIn URL yet: paste it here", key=f"url_{key}",
                        placeholder="https://www.linkedin.com/in/...")
    if c2.button("Save URL", key=f"saveurl_{key}"):
        try:
            outreach.set_linkedin_url(p, url)
        except Exception as e:
            st.error(str(e))
            return
        st.toast(f"{p['full_name']}: LinkedIn URL saved")
        data.clear()
        st.rerun()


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


def by_firm(cards, show_card):
    """Draw cards grouped by firm, in queue order: one bordered block per firm with
    the firm's name, why it is a target and its signal source, then its people."""
    groups = {}
    for card in cards:
        groups.setdefault(card["person"]["account_id"], []).append(card)
    for firm_cards in groups.values():
        first = firm_cards[0]
        with st.container(border=True):
            st.subheader(f"{first['person']['firm_name']}  ({len(firm_cards)})")
            st.caption(first["reason"])
            c1, c2 = st.columns([4, 1])
            c1.caption(first["source"])
            if first["source_url"]:
                c2.link_button("Signal source", first["source_url"])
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
    outcome = c1.selectbox("Reply was", ["positive", "neutral", "negative"],
                           key=f"oc_{key}", label_visibility="collapsed")
    if c1.button("They replied", key=f"rep_{key}"):
        do(p, "replied", outcome=outcome)
    if c2.button("Meeting booked", key=f"mtg_{key}"):
        do(p, "meeting_booked")
    if c3.button("Not interested", key=f"ni_{key}"):
        do(p, "not_interested")


def message_card(card, queue):
    """T1 / T2 / T3 card: a message box (T1 prefilled with the draft) and a Sent button."""
    p = card["person"]
    key = f"{queue}_{p['person_id']}"
    with st.container(border=True):
        header(card)
        if card["due"]:
            st.caption(f"Due since {card['due'].isoformat()}")
        draft = str(p["t1_draft"]) if queue == "t1" else ""
        text = st.text_area("Message (what you actually sent is saved in Touches)",
                            value=draft, key=f"msg_{key}", height=160)
        if st.button(f"Sent {queue.upper()}", key=f"sent_{key}", type="primary"):
            do(p, f"sent_{queue}", message=text)
        reply_buttons(card, key)
        show_history(card)


def invite_card(card):
    p = card["person"]
    key = f"inv_{p['person_id']}"
    url = str(p["linkedin_url"]).strip()
    st.divider()
    c1, c2, c3, c4 = st.columns([4, 1, 1, 1])
    c1.markdown(f"**{p['full_name']}** · {p['title']}  \n"
                f":gray[{(p['role_bucket'] or 'unknown role').replace('_', ' ')}]")
    if url:
        c2.link_button("LinkedIn profile", url)
    if c3.button("Invited", key=key, type="primary"):
        do(p, "invited")
    if c4.button("Do not contact", key=f"dnc_{key}"):
        do(p, "do_not_contact")
    if not url:
        url_box(p, key)


def waiting_card(card):
    p = card["person"]
    key = f"wait_{p['person_id']}"
    with st.container(border=True):
        header(card)
        if card["due"]:
            st.caption(f"Next message due {card['due'].isoformat()}")
            reply_buttons(card, key)
        else:
            st.caption(f"Invited {p['invite_date'] or '(date unknown)'}: waiting to accept")
            c1, c2 = st.columns(2)
            if c1.button("Accepted", key=key, type="primary"):
                do(p, "accepted")
            if c2.button("Do not contact", key=f"dnc_{key}"):
                do(p, "do_not_contact")
        show_history(card)


def replied_card(card):
    p = card["person"]
    key = f"rpl_{p['person_id']}"
    with st.container(border=True):
        header(card)
        text = st.text_area("Your reply", key=f"msg_{key}", height=120)
        c1, c2, c3 = st.columns(3)
        if c1.button("Sent reply", key=key, type="primary"):
            do(p, "sent_reply", message=text)
        if c2.button("Meeting booked", key=f"mtg_{key}"):
            do(p, "meeting_booked")
        if c3.button("Not interested", key=f"ni_{key}"):
            do(p, "not_interested")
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


# --- Page -------------------------------------------------------------------

people, accounts, touches, signals = data()
q = outreach.queues(people, accounts, touches, signals)

st.title("Scout outreach")
with st.sidebar:
    st.metric("Invites in the last 7 days",
              f"{outreach.invites_this_week(touches)} / {config.INVITES_PER_WEEK}")
    st.caption(f"T2 {config.T2_AFTER_DAYS} days after T1; T3 {config.T3_AFTER_DAYS} days "
               f"after T2; max {config.MAX_PEOPLE_PER_FIRM} people per firm.")
    st.caption(f"Today: {date.today().isoformat()}")
    if st.button("Reload from Sheet"):
        data.clear()
        st.rerun()

tabs = st.tabs([f"Send T1 ({len(q['t1'])})", f"T2 due ({len(q['t2'])})",
                f"T3 due ({len(q['t3'])})", f"Replied ({len(q['replied'])})",
                f"To invite ({len(q['invite'])})", f"Waiting ({len(q['waiting'])})",
                f"Finished ({len(q['finished'])})", "Search"])

for tab, name in zip(tabs[:3], ("t1", "t2", "t3")):
    with tab:
        if not q[name]:
            st.info("Nothing due.")
        by_firm(q[name], lambda card, name=name: message_card(card, name))
with tabs[3]:
    if not q["replied"]:
        st.info("No open conversations.")
    by_firm(q["replied"], replied_card)
with tabs[4]:
    st.caption("Signal-priority firms first, then Tier A, then Tier B. "
               "Send the invite on LinkedIn, then click Invited.")
    by_firm(q["invite"], invite_card)
with tabs[5]:
    by_firm(q["waiting"], waiting_card)
with tabs[6]:
    for card in q["finished"]:
        p = card["person"]
        st.write(f"{p['full_name']} · {p['firm_name']} · {p['outreach_status']}")
with tabs[7]:
    search(people, touches)
