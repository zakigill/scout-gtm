# scout-gtm: build plan

Work through the steps in order. Each step should leave something usable on its own.
Tick the box when a step's "Done when" is true. Project rules are in CLAUDE.md.

## Step 0: Setup and brief
* [x] Python, venv, GitHub repo, API keys, service account
* [x] Google Sheet "scout-gtm" with tabs Accounts, Signals, People, Touches, headers and dropdowns
* [x] CLAUDE.md and PLAN.md
* [x] Exclusions tab in the Sheet: 23 customers + 96 pipeline firms (29 Nov 2026),
      refreshed on the 1st and 15th by the "Refresh Scout exclusions" scheduled task
* [x] Scout business context saved to docs/scout-context.md and imported by CLAUDE.md
* [x] First commit of the real project files (see "Housekeeping" below)

## Step 1: Build the company universe (build_universe.py)
Read the PitchBook export and write one Accounts row per in-ICP firm.

* Keep: primary investor type Venture Capital; HQ sub-region in config.REGIONS.
* Drop: Investor Status "Out of Business" or "Acquired/Merged".
* Set status:
  * raising_now: # Funds Open > 0
  * likely_raising_soon: no open fund, and Last Closed Fund Close Date between
    config.NEXT_FUND_MIN_YEARS (2.5) and config.NEXT_FUND_MAX_YEARS (3.5) years ago
  * excluded: firm matches a row in the Exclusions tab (copy its reason to excluded_reason)
  * not_raising: everything else
* first_source = pitchbook_seed, needs_enrichment = no, signal_count = 0.
* Re-running must update existing rows by account_id, never create duplicates.

Done when: Accounts is filled, the status counts printed by the script look sensible,
and re-running the script changes nothing.

* [x] build_universe.py written and run 1 Dec 2026: 929 firms (218 raising_now,
      90 likely_raising_soon, 584 not_raising, 37 excluded of which 7 are "review:"
      possible matches for Zaki to confirm). Re-run changes nothing.
      website_domain comes from PitchBook HQ Email (the Website column is empty).
* [x] import_prior.py written and run 1 Dec 2026: 147 People (fund2_people + T1 drafts),
      11 manual accounts added. Re-run changes nothing.
* [x] DECIDED 1 Dec 2026: add Italy and Spain from Southern Europe (not Portugal, Greece etc.).
      Adds ~120 PitchBook firms (Italy 30, Spain 90) + the 5 Italian Fund II firms (20 people).
      To build: config.EXTRA_COUNTRIES = ["Italy", "Spain"], re-run step 1 and scoring.
      BUILT 1 Dec 2026: 120 firms added (Italy 30, Spain 90); 22 People linked at 7 Italian
      firms (the 5 Fund II firms plus Deep Ocean Capital and Maia Ventures from the T1
      drafts). Italy/Spain score the same geography points as the rest of Europe.
      Tiers now A 71 / B 177 / C 770 (thresholds unchanged).
* [ ] LinkedIn export import (waiting for the download).
* [x] Acquired/Merged variants: any status containing "acquired"/"merged" is dropped
      (0 firms removed: the 5 "Operating Subsidiary" ones were already out).
* [x] Review tab added (review.py): 7 exclusion_match + 2 firm_match items waiting.

Also in step 1: import prior outreach so nobody is contacted twice.
* LinkedIn export (`~/Documents/Scout/08 LinkedIn Export/`, when downloaded): invitations,
  connections and messages with people at firms in Accounts -> People + Touches.
* People rows from `Claude outputs/fund2_people.csv` (keep Contacted? and Notes).
* Touches rows for anyone marked contacted; ask Zaki which of the 29 drafted T1s were sent.
* Add any firms from those files and the Slush / Swedish lists that are missing from Accounts.

## Step 2: Scoring (score.py)
Rules only, no AI. Weights live in config.py.

Fit (max 50):
* Fund number: raising Fund II or later = 25, Fund I = 15
  (fund number = funds_closed + 1 when a fund is open). No penalty for large or late funds.
* Geography: Western or Northern Europe = 15, US = 5 (all European countries equal)
* IR / fundraising staff on the team, or a new capital-raiser hire = 10
  (known after step 4; 0 until then)

Timing (max 50):
* Announced first or second close in the last 6 months = 50; 6 to 12 months = 25
* Fund open (# Funds Open >= 1) with no close announced yet = 30
* likely_raising_soon ("overdue but not yet raising") = 5
* Final close: status not_raising, no tier
* most_likely_fundraising is stored but scores 0 (unreliable)

Unknown values score 0, never guessed. Timing decays, so scores are recomputed weekly.

Tiers (original): A = total 70+ and timing 30+; B = 50 to 69; C = below 50.
(Superseded 1 Dec 2026, see the decision below.) Excluded rows get no tier.
These weights are a starting point; tune them after the first review of the top 30.

Done when: every non-excluded account has scores and a tier, and Zaki has eyeballed
the top 30 and agreed (or the weights were adjusted).

* [x] score.py written and run 1 Dec 2026: 900 scored, A 218 / B 0 / C 682.
      IR points come from People titles (investor relations, fundraising, ...), not
      role_bucket: the imported buckets tag ops people as IR. 6 firms have them.
* [x] Decision 1 Dec 2026 (Zaki): with no signals, 212 firms tied at 70, so added
      tie-breakers (weights in config.py, TB_*):
      * fit +10 if PitchBook "Investments in the last 12 months" > 0 (Accounts.investments_12m)
      * fit +5 if # of Investment Professionals >= 3
      * timing +10 if a fund is open and the last fund closed 2 to 4 years ago
      * timing -15 and score_flags = verify if a fund is open but the last close was 5+
        years ago (65 firms; they can no longer reach Tier A)
      Tier thresholds re-set so A is roughly the top 60 to 80 and B the next 100 to 150:
      A = total 90+ and timing 30+ (was 70+), B = 70 to 89 (was 50 to 69), C below 70.
      Result: A 59, B 144, C 697. Accounts gained two columns: investments_12m, score_flags.
* [ ] Zaki to eyeball the new top 30. Open point: 49 firms still tie at 95.
* [x] Public / government funds, 1 Dec 2026: build_universe.py flags likely public funds
      (development banks, regional agencies, state funds) from the PitchBook name,
      description and "Other Investor Types" (Government, Sovereign Wealth). Patterns in
      config.PUBLIC_FUND_*. Not auto-excluded: 34 firms sent to the Review tab (type
      public_fund, reason "possible public fund", decision exclude / keep). On the next
      run, exclude -> status excluded, reason "public fund"; keep -> unchanged.
      Of the 34: 4 Tier A (ISB Rheinland-Pfalz, Innovatiefonds Noord-Holland, NATO
      Innovation Fund, Seed Capital Bizkaia), 3 Tier B, 27 Tier C.
      Tiers unchanged until decisions are made: A 71 / B 177 / C 770.
      Only PitchBook rows are checked (manual accounts have no description).
* [x] Review decisions applied 1 Dec 2026: all 34 public_fund items -> exclude (status
      excluded, reason "public fund"); all 8 exclusion_match items -> approve as new firm
      (released; Ground State Ventures and Norrsken Launcher now Tier B, the other 6 Tier C).
      Seed status counts: raising_now 263, likely_raising_soon 99, not_raising 622,
      excluded 65 (public fund 34, pipeline 24, customer 10). Re-run changes nothing.
      Tiers now A 67 / B 176 / C 749 (was 71 / 177 / 770); 79 flagged verify.
      Top of Tier A: Cusp Capital Partners, Hiro Capital, Quadri Ventures (105), then
      56 firms tied at 95.

## Step 3: Weekly signal monitor (monitor.py + sources/)
For each source: fetch, keyword filter, dedupe against Signals.source_url,
classify and extract with Haiku, match to Accounts, append to Signals, update the account.

Sources, in build order:
0. Clay alerts (already running): ingest as source_type clay_alert
1. Companies House: newly registered limited partnerships whose names suggest a VC fund
2. RSS: European VC news (Sifted, Tech.eu, EU-Startups, where feeds exist) and Google Alerts
   delivered as RSS ("first close", "final close", "Fund II", "Fund III", ...)
   * Real Deals (realdeals.eu.com): mainly PE, so do NOT ingest the whole site. Watch the
     VC column "Venture Views" (https://realdeals.eu.com/articles/category/venture-views),
     which covers VC fund launches and interviews with VC managers. Check for a feed; if none,
     fetch that category page weekly. Some articles may be paywalled: use headline + standfirst.
3. SEC EDGAR Form D: new filings by funds with a European address
4. EIF and British Business Bank commitment announcements

Signal handling:
* first_close, second_close, fund_launch, new_vehicle: account status -> raising_now
* final_close: status -> not_raising (the next fund is roughly 3 years away)
* New firm: create the account (first_source = that source, needs_enrichment = yes)
* Unsure match: needs_review, no new account
* End of run: rescore, then print or post a short digest (new signals, new accounts,
  tier changes, items needing review)

Done when: it runs locally end to end, then runs from GitHub Actions on schedule.

## Step 4: Prospects and LinkedIn URLs (Tier A first)
* Python fetches each firm's team page; one Claude call picks people and role_bucket
  (instructions adapted from the scout-fund-team-prospects skill).
* No team page or unclear: agent fallback with web search, capped turns.
* LinkedIn URL: Scout first, Clay only for misses. Record linkedin_url_source.

Done when: Tier A accounts have People rows with LinkedIn URLs.

## Step 5: Outreach
* Push approved prospects to HeyReach (CSV or API) with personalisation variables.
* On connection accepted: fetch recent posts (Apify), draft T1 with Sonnet following the
  T1 structure and "Never" rules in docs/scout-context.md section 8; name-drops picked with
  the scout-customer-name-drop skill from live customers. Write to t1_draft.
* Zaki ticks t1_approved; approved drafts sync to HeyReach to send.
* Every invite and message is logged in Touches.

## Step 6: Learn
Monthly: acceptance and reply rates by tier, first_source, trigger_type, opener_type
and name_drop_used. Adjust scoring weights and copy.

## Backlog
* [ ] Ask Scout engineering for API access to board cards (PROSPECTIVE_CUSTOMERS,
      CURRENT_CUSTOMERS). Then refresh the Exclusions tab in Python at the start of each
      Monday run and switch off the "Refresh Scout exclusions" Claude scheduled task.
* [x] Exclusions refresh set to twice a month (1st and 15th) until the API route exists.
* [ ] LinkedIn data export REQUESTED 1 Dec 2026, 11:00 (Messages, Connections, Invitations).
      Arrives by email to z.gill@hotmail.co.uk, usually within 24 hours; the download link
      expires after about 72 hours. Claude checks Hotmail on 2 and 3 Dec. When it lands:
      download, unzip into ~/Documents/Scout/08 LinkedIn Export/, then run the step 1 import.
* [ ] Zaki to review the scoring system by hand: read the rules and weights in config.py /
      score.py, check them against his own judgement of which firms are best to contact,
      spot-check a sample of A, B and C firms ("would I agree with this tier?"), and
      decide what to change. Revisit again once real reply data exists (step 6).
* [ ] US VC expansion (research first, then add to the universe):
      * Test the hypothesis: US VC funds raise heavily from endowments and foundations, so
        Scout's endowment coverage could be the hook. Check how many endowments, foundations
        and pensions Scout actually covers in the US (Scout has c. 34% US LPs overall).
      * Decide the US ICP with Francesca: which states/hubs, fund number, fund size,
        sectors; confirm US moves from "in scope, below Western Europe" to a target.
      * Find a US seed list (the October PitchBook export is Europe-only): new export,
        Clay search, or SEC Form D filings by US VC funds (a strong free signal in the US).
      * Messaging: US-specific name-drops (US customers, if any) and the endowment angle.
* [ ] Confirm which of the 29 drafted T1s in Clay_T1_LinkedIn_messages.xlsx were sent.
* [ ] Confirm where Clay alerts land today (Clay table, email, Slack) for step 3.

## Housekeeping
* Replace the connection-test monitor.py before running it again (it writes to Accounts).
* [x] 1 Dec 2026: GitHub repo made private; Monday schedule in monitor.yml switched off
      (manual "Run workflow" button kept). Step 3: uncomment the schedule once the real
      monitor.py runs locally end to end.
* Commit project files: CLAUDE.md, PLAN.md, requirements.txt, monitor.yml and code.
  Never commit .env, service-account.json, .venv or data/.
