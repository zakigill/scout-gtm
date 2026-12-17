# scout-gtm: project brief for Claude Code

Read this first in every session. The build order and progress live in PLAN.md.

Scout business context (product, ICP, personas, customers, messaging rules) is imported here
and is the source of truth on anything about Scout as a business:

@docs/scout-context.md

## What this project is

Automated outbound for **Scout**, a network intelligence platform for VCs raising capital
(it shows a fund the warmest paths from its network into the LPs it wants to raise from).
Outreach is on LinkedIn. This repo builds the data side: a universe of target VC firms,
signals that a firm is raising, scoring, and the prospect list that feeds outreach.

Owner: Zaki (Scout). Technical background but has not coded in years:
* Start EVERY reply with one italic line in plain English: where we are in PLAN.md and what
  the current step is doing, e.g. *Step 1: building the list of target firms from the PitchBook file.*
* Explain what you are about to do in plain English before doing it.
* Ask before installing new packages, changing the Google Sheet's structure, or deleting anything.
* Prefer simple, readable Python over clever code. Comment the why, not the what.

## ICP (who we sell to)

Full detail in docs/scout-context.md, section 2. For the code:
* VC firms only. Drop advisory boutiques, banks, holdings, closed municipal/public funds and PE.
* Geography: Western Europe including the Nordics, plus Italy and Spain (the only Southern
  European countries in scope, decided 1 Dec 2026), all weighted equally.
  US funds are in scope but rank below Western Europe (not in the seed data yet).
* Fund II and above is ideal; Fund I is slightly weaker but still in ICP.
  No fund size exclusion. Never drop large managers for size.
* Funds in market rank highest; an announced first or second close is the strongest signal.
* "Overdue but not yet raising" has no urgency. Final close: remove from the target list.
* PitchBook "Most Likely Fundraising" is an unreliable hint: store it, do not score on it.
* Excluded: current Scout customers, Francesca's pipeline (see the Exclusions tab), firms out
  of business or acquired. Never hardcode customers in code.

## Environment

* Mac. Project folder: `~/Developer/in-github/scout-gtm`. Python virtual environment in `.venv`
  (activate with `source .venv/bin/activate`).
* Packages are listed in `requirements.txt`. Add any new package there.
* Scheduled runs: GitHub Actions, `.github/workflows/monitor.yml` (Mondays 06:17 UTC,
  with backups Monday 10:17 / 14:17 and Tuesday 06:17 that end in seconds if the week's
  run already succeeded; 30-minute timeout, plus a manual "Run workflow" button that
  always runs in full). Each successful run stamps cell T1 of the Signal Priority tab. The digest goes to the run's
  job summary on GitHub (private to the repo), never to Slack or any Scout channel.
  One failed source is reported and the run carries on; if every source fails, every
  Haiku call fails or the script crashes, the job fails so GitHub emails Zaki.
* Secrets: `.env` locally, GitHub Actions secrets in the cloud. Keys: ANTHROPIC_API_KEY,
  COMPANIES_HOUSE_API_KEY, GOOGLE_SHEET_ID, GOOGLE_APPLICATION_CREDENTIALS
  (points to `service-account.json`), SEC_USER_AGENT (SEC EDGAR requires a name and
  contact email, e.g. "Scout GTM zgill778@gmail.com"; also needed as a GitHub secret).
  `.env.example` lists the keys with no values.

### Hard rules on secrets and data

* Never print, log, or commit `.env`, `service-account.json`, or any key.
* Never commit the PitchBook export or anything in `data/`. Both are gitignored.
* The PitchBook export was downloaded under a third party's PitchBook subscription. Use it
  only as the seed for this project; do not republish or share it.

## System of record: Google Sheet "scout-gtm"

Sheet ID comes from GOOGLE_SHEET_ID. Four working tabs, plus Review (below), Exclusions (described under Data files),
Clay Inbox, Signal Priority, Open Funds (Pre-Signals) and Skips (below). Always address tabs by name, never by
position (`.sheet1` is wrong). Header row is row 1; data starts row 2.

**Accounts** (one row per firm, the company universe; includes firms not raising now)
account_id, firm_name, website_domain, hq_country, sub_region, status, tier, total_score,
fit_score, timing_score, open_funds, funds_closed, last_closed_fund_name,
last_closed_fund_close_date, last_closed_fund_size_m, median_fund_size_m,
most_likely_fundraising, stage_focus, sector_focus, investment_professionals, first_source,
latest_signal_date, signal_count, needs_enrichment, excluded_reason, last_updated,
investments_12m, score_flags, signal_priority, signal_priority_since, priority_reason
* signal_priority = yes when the firm has a fund_launch / first_close / second_close /
  new_vehicle signal (priority.py, called by monitor.py); signal_priority_since = date
  marked; priority_reason e.g. "First close, Acme Fund IV, 2 Dec 2026, Sifted". A final
  close never creates one and, as the firm's newest event, removes it. Excluded firms
  are never priorities.

**Signals** (one row per event; append only, never overwrite)
signal_id, account_id, firm_name_raw, match_status, source_type, source_name, source_url,
event_date, found_date, trigger_type, fund_name, fund_number, amount_m, target_m, currency,
trigger_summary

**People** (one row per prospect)
person_id, account_id, firm_name, full_name, first_name, title, role_bucket, linkedin_url,
linkedin_url_source, outreach_status, invite_date, accepted_date, recent_post_summary,
name_drop_firms, t1_draft, t1_approved, owner, notes, last_touch, last_touch_date,
last_outcome, next_step, next_step_due, skip_status, skip_reason, skip_until,
t1_sent_date, t2_sent_date, t3_sent_date
* The columns from last_touch on are outreach tracking (added 9 Dec 2026 at the END so
  no column moved): written by the outreach app on every click and recomputed from
  Touches and Skips by `python outreach.py --sync-people` (also run by the app's
  Reload from Sheet button). next_step: invite, wait to accept, send T1 / T2 / T3,
  reply, none. Never edit them by hand: the next sync overwrites them.
* Never delete or overwrite People rows. people.py only appends new people and adds to
  notes: "confirmed on website (date)" or "not found on website (date; pages read)" for
  people from older imports. Rows it writes end their notes with "(from <page>)".
* first_name never holds a title (Dr, Prof, Sir, Mr, Ms, Dott., Ing. ...):
  people.first_name_of() strips them.
* LinkedIn URLs come from a daily scheduled Claude task, "LinkedIn URL lookup: Scout
  then Clay" (outside this repo). It fills blank linkedin_url and sets
  linkedin_url_source = scout or clay, and appends "scout_checked <date>" /
  "clay_checked <date>" markers (with "no match" and the reason) to notes, so nobody is
  looked up twice. Code in this repo must never remove those markers when it edits
  notes (append only), and must never overwrite a non-blank linkedin_url.
* Any script that rewrites the whole People tab must re-read it just before writing
  and apply only its own changes (see import_prior.merge_people), because the daily
  task and people.py write to People too.

**Touches** (one row per message or invite; append only)
touch_id, date, person_id, account_id, channel, touch_type, message_text, opener_type,
name_drop_used, outcome, sent_by

**Skips** (one row per skip or snooze from the outreach app's To invite or Waiting
to accept list; rows are
never deleted)
skip_id, person_id, account_id, firm_name, full_name, signal_id, kind, reason,
reason_detail, snooze_until, skipped_by, skipped_at, undone_at, undone_by
* kind skip = off the list while the firm's current signal is signal_id; kind snooze =
  also until snooze_until. A new signal for the firm ends either (the person comes
  back). "Restore to list" fills undone_at / undone_by. Each skip also appends a line
  to People.notes. Skips never write outreach_status: Do not contact is separate and
  permanent. Reasons: config.SKIP_REASONS.

**Clay Inbox** (one row per Clay alert; Clay appends, the monitor marks; never delete)
received_at, firm_name, website, headline, url, alert_type, raw_text, processed,
processed_at, signal_id
* Clay fills the first seven columns (docs/clay-alerts.md). monitor.py reads rows with
  a blank `processed`, then sets processed = yes, processed_at and signal_id (if any).

**Signal Priority** (the list Zaki prospects from FIRST; rebuilt by monitor.py each run)
Same columns as Open Funds (Pre-Signals), plus signal_type, signal_date, source_link;
newest signal first. total_score, fit_score, status and people_in_sheet are formulas in
the header cells (filled from Accounts / People): code writes only the other columns.
prospected / prospected_on / notes are kept across rebuilds.

**Open Funds (Pre-Signals)** (the October PitchBook snapshot of firms with open funds;
prospected second). Same formula columns. people.py sets prospected (checkbox),
prospected_on and notes ("needs_people_research: <why>" when the website gave nobody).

**Review** (one row per thing a script was unsure about; Zaki picks the decision)
review_id, created, type, firm_name, account_id, possible_match, reason, source_link,
decision, decided_at
* All code goes through `review.py`. review_id is a hash of type + firm_name +
  possible_match, so re-runs never ask the same question twice.
* Every script that meets an unsure match writes it here instead of guessing, and reads
  the decisions on its next run and applies them. decided_at is stamped by the script
  when it applies the decision (blank decided_at + a decision = not applied yet).
* type exclusion_match (build_universe.py: firm name close to an Exclusions row; the
  account is held as excluded with reason "review: ..." until decided):
  same as possible match -> excluded with that Exclusions row's reason;
  approve as new firm -> released, status from PitchBook; not a VC -> excluded, reason
  "not a VC"; ignore -> stays held, not asked again.
* type public_fund (build_universe.py: PitchBook name, description or investor type suggests
  a public / government fund; reason "possible public fund"; NOT auto-excluded, status stays
  as PitchBook says until decided): exclude -> excluded, reason "public fund"; keep -> unchanged.
* type firm_match (import_prior.py, later monitor.py: a firm may already be in Accounts):
  same as possible match -> linked to that account_id; approve as new firm -> new
  account created; not a VC / ignore -> not added.

### Fixed vocabularies (the Sheet enforces these as dropdowns; use exactly these values)

* status: raising_now, likely_raising_soon, not_raising, excluded
* tier: A, B, C
* source_type / first_source: pitchbook_seed, clay_alert, news_rss, google_alert,
  companies_house, sec_form_d, eif_bbb, linkedin_post, manual
* match_status: matched, new_account, needs_review
* trigger_type: fund_launch, first_close, second_close, final_close, new_vehicle, other
* role_bucket: fundraising_ir, partner_budget_holder, junior_daily_user, other
* linkedin_url_source: scout, clay, skill, manual
* outreach_status: not_contacted, invited, connected, t1_sent, replied, meeting_booked,
  not_interested, do_not_contact
* touch channel: linkedin, email. touch_type: invite, t1, t2, t3, reply_in, reply_out
* outcome: no_response, positive, neutral, negative, meeting_booked
* score_flags: blank or verify (fund open in PitchBook but last close 5+ years ago)
* yes/no fields: most_likely_fundraising, needs_enrichment (lowercase yes / no)
* t1_approved: checkbox (TRUE / FALSE)
* Review type: exclusion_match, firm_match, public_fund. Review decision: approve as new firm,
  same as possible match, not a VC, ignore (match types); exclude, keep (public_fund)

### Outreach history and re-contact rules

* Firms (Accounts) stay in the universe and keep receiving signals even if contacted before.
  Past outreach never excludes a firm; only the Exclusions tab does.
* People and Touches hold the history. Do not message the same person again within 90 days
  of their last touch (config.RECONTACT_COOLDOWN_DAYS) unless their firm has a new signal
  dated after that touch. A re-approach should reference the earlier contact.

### ID and matching rules

* account_id: `pb_<PitchBook Investor ID>` for seed firms (e.g. pb_56355-94);
  `ac_<8-char hash of website_domain or normalised name>` for firms found later.
  Every other tab links to account_id, never to the firm name.
* The PitchBook seed is NOT an exhaustive list of European VCs. It reflects the filters
  Gav (Gavin O'Reilly) had on the search when he downloaded it on 11 Oct 2026 (header says
  only "Investor Location: Europe; Investor Type: Venture Capital", but 1,704 firms is far
  fewer than PitchBook holds). It includes raising and non-raising firms (337 with an open
  fund). Many well-known VCs are absent (checked 2 Dec 2026: e.g. Balderton, Atomico, Index,
  Seedcamp, LocalGlobe, Speedinvest, Point Nine, Earlybird, Creandum, Lakestar). Never assume
  a firm missing from the seed was filtered out on purpose: it may simply not be in the file.
* The Accounts universe is NOT a whitelist. The PitchBook seed is a starting point only. A clear
  VC fund signal for a firm not yet in Accounts must ADD that firm (after a quick website check):
  first_source = the signal's source, needs_enrichment = yes, scored like any other account.
  Only signals where it is unclear whether the firm is a VC go to needs_review.
* Matching a signal to a firm: website domain first, then normalised name (lowercase, strip
  punctuation and words like ventures, capital, partners, vc, llp, ltd, gmbh, fund I/II/III).
  Exact match: matched. No match: create the account (needs_enrichment = yes), match_status
  new_account. Close but not certain: needs_review, and do NOT create a duplicate.
* Dates are written as text in ISO format (2026-11-29).

## Where AI is used (and where it is not)

* Plain code, no AI: fetching sources, keyword filtering, dedupe, matching, scoring.
* `claude-haiku-5-5`: classifying and extracting fields from news items and filings.
  Return JSON only. Use the Message Batches API for weekly runs where practical.
* `claude-sonnet-5-5`: drafting outreach messages and research that needs judgement.
* Agentic web search only as a fallback for items that plain code cannot resolve.
  Always cap turns and log what each run cost.

## Data files outside the repo

* PitchBook seed export:
  `~/Documents/Scout/05 Market Research/PitchBook Data Exports/PitchBookEUVCsFundraisingOctober2026.xlsx`
  Tab "Data". Rows 1 to 7 are PitchBook header notes; column headers are on row 8;
  firms start on row 9 (1,704 firms, 173 columns). Useful columns include Investor ID,
  Investors, Website, HQ Country/Territory/Region, HQ Global Sub Region, Investor Status,
  # of Investment Professionals, # Funds Open, # Funds Closed, Most Likely Fundraising,
  Median Fund Size, Last Closed Fund Name / Vintage / Size / Close Date / Open Date,
  Preferred Verticals, Preferred Investment Types.
* Exclusions live in the Google Sheet tab **Exclusions** (firm_name, website_domain, reason,
  scout_id, refreshed_at). This is the single source of truth, readable by local and GitHub runs.
  * reason "customer": Scout CURRENT_CUSTOMERS board, every column except Churned.
  * reason "pipeline: <column>": Scout PROSPECTIVE_CUSTOMERS board, columns Call Booked,
    Follow Up, Next Steps and Priority only (never Timing).
  * Both are refreshed automatically on the 1st and 15th of each month by a Claude scheduled task
    ("Refresh Scout exclusions"). Code only reads this tab; never write customer or pipeline rows.
  * reason "manual: ..." rows are hand-added by Zaki and must never be overwritten.
  * website_domain may be blank; match on normalised firm name and send unsure matches to review.
* `data/exclusions.csv` is a one-off local copy from 29 Nov 2026, superseded by the tab. Do not use.

## Scout folder map (`~/Documents/Scout`, read access via .claude/settings.json)

Look here before searching. Paths are relative to `~/Documents/Scout/`.
Read freely; never move, rename or edit files in this folder without asking.

Prior outreach (import before contacting anyone, so nobody is contacted twice):
* `08 LinkedIn Export/`: Zaki's LinkedIn data export (messages.csv, Connections.csv,
  Invitations.csv). The real record of what was sent and who accepted; takes priority over
  the drafts below. It also holds personal conversations: import ONLY threads with people at
  firms in Accounts, and never copy message text from anyone else into the Sheet.
* `Claude outputs/fund2_people.csv`: 145 prospects at 38 Fund II firms. Columns: Priority,
  Fund, Website, Fund status, Name, Title, Role in a Scout deal, Why this person, Email,
  LinkedIn URL, Source, Contacted? (fill in), Notes (fill in).
* `Claude outputs/Clay_T1_LinkedIn_messages.xlsx`: tab "T1 messages", 29 drafted T1s
  (Full name, Fund, T1 LinkedIn message). Treat as drafted; sent status is TBC.
* `Claude outputs/Fund2_Currently_Raising_Clay_Import.csv`, `Fund2_PitchBook_Fund_Fields.csv`,
  `Fund_Status_Lookup.csv`: the 38-firm Fund II shortlist with raising status and fund fields.

Other target lists (sources of extra accounts, tag first_source = manual):
* `07 Events/Slush 2026/Slush_VC_Target_List.xlsx`: 92 VCs, tiered, with PitchBook fund fields.
* `03 Prospecting Lists/Nordics/Swedish_VC_Targets.xlsx`: Swedish VC targets with contacts,
  plus an "Excluded" tab with reasons.
* `03 Prospecting Lists/Nordics/Finnish_VC_Scout_Contacts.xlsx`: Finnish VC contacts.

Market data:
* `05 Market Research/PitchBook Data Exports/PitchBookEUVCsFundraisingOctober2026.xlsx`:
  the seed universe (details above).
* `05 Market Research/PitchBook Data Exports/PitchBookNordicLPsintoVCs.xlsx`: Nordic LPs
  investing in VC funds (LP side, not targets).

Messaging and positioning (for T1 drafting and objection handling):
* `01 Sales Collateral/Scout_2-Pager.pdf`: proof points quoted in docs/scout-context.md.
* `02 Call Transcripts/Francesca/` and `02 Call Transcripts/Zaki/`: real call transcripts;
  use for wording and objections, never quote them in outreach.
* `05 Market Research/Scout Public LP Reports/`: country Public LP reports (assets to offer).

Not relevant to this project: `06 Images`, `04 LP Analysis Reports`, PitchBook PDF reports.

## Code layout (target)

* `config.py`: regions, scoring weights, thresholds, model names. No secrets.
* `sheet.py`: all Google Sheet reads and writes (by tab name).
* `matching.py`: the ONE place that decides matched / new_account / needs_review for a firm
  (domain first, then normalised name). Used by build_universe.py and monitor.py alike.
* `build_universe.py`: step 1. `score.py`: step 2. `monitor.py`: step 3.
  `people.py` and `priority.py`: step 4 (prospects from firm websites; signal-first order).
  `outreach.py` + `outreach_app.py`: step 5 (local Streamlit app, `streamlit run
  outreach_app.py`: invite / T1 / T2 / T3 / replied queues; each click appends a Touches
  row and sets only outreach_status, invite_date, accepted_date on People).
  It runs permanently at http://localhost:8501 (this Mac only) via the login agent
  ~/Library/LaunchAgents/com.scout.outreach-app.plist (log:
  ~/Library/Logs/scout-outreach-app.log). After code changes, refresh the page; to
  restart it: launchctl kickstart -k gui/$(id -u)/com.scout.outreach-app
  `drafts.py`: message suggestions (T2 / T3 fixed wording in config; T1 = one Sonnet
  call per click, rules from docs/scout-context.md, 2 to 3 name-drops picked by profile
  from the customers on the Exclusions tab; customer profiles cached in
  data/customer_profiles.json). `clay_posts.py`: "Fetch posts" sends one person to a
  Clay table webhook (CLAY_POSTS_WEBHOOK_URL), automatically when Zaki clicks
  "Accepted" (never before someone accepts; the T1 card's button is a retry); Clay adds their posts to the
  LinkedIn Posts tab (docs/clay-posts.md).
  `enrich.py`: fills blank Accounts.website_domain (Sonnet + web search, then a page
  check; never overwrites); monitor.py runs it for new and signal-priority firms.
* `sources/`: one module per signal source, each with fetch(since) -> items.
  Source -> source_type: companies_house.py -> companies_house; rss.py and
  realdeals.py -> news_rss; google_alerts.py -> google_alert; sec_form_d.py ->
  sec_form_d (structured, no Haiku); eif.py and bbb.py -> eif_bbb; clay_inbox.py ->
  clay_alert. All are values already in the source_type dropdown.

## Current state

* Step 1 built: `build_universe.py` (Accounts from PitchBook) and `import_prior.py`
  (prior lists into People/Accounts). Shared code: `config.py`, `sheet.py`, `matching.py`.
* Step 2 built: `score.py` (`score.run()` is also called by monitor.py).
* Step 3 part B built: Google Alerts (feeds in config.GOOGLE_ALERTS_FEEDS, setup in
  docs/google-alerts.md), SEC Form D, EIF (press sitemap), BBB (GOV.UK feed; BBB's own
  site and Venture Link block scripts), Clay Inbox (docs/clay-alerts.md).
* Step 3 part A built: `monitor.py` (real monitor, replaces the connection test),
  `classify.py` (Haiku), `website.py` (website check), `sources/` (companies_house,
  rss, realdeals), `tests/test_classifier.py` (50 labelled headlines; re-run after any
  change to the classifier prompt).
* Step 3 part C: Monday schedule switched back ON (06:17 UTC), digest in the GitHub
  job summary.
* Step 5 started (manual outreach, no HeyReach): outreach app v1 built 8 Dec 2026. Timing
  and caps in config.py (T2_AFTER_DAYS, T3_AFTER_DAYS, MAX_PEOPLE_PER_FIRM,
  INVITES_PER_WEEK). Replies are logged as an outcome only, never their text.
* Step 4 part A built: `people.py` (team pages -> Sonnet picks up to 5 people -> name
  check; signal-priority firms first, then Open Funds), `priority.py` (signal priority
  columns, Signal Priority tab, backfill). monitor.py marks priorities and runs
  people.py on new priority firms after each run (also on GitHub Actions); the summary
  opens with "New signal priorities".
