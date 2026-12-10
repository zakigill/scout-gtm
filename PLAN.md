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

Note (2 Dec 2026): the PitchBook export is NOT an exhaustive list of European VCs. It is
limited by the filters Gav had on the search at the time (downloaded 11 Oct 2026), so
well-known VCs such as Balderton, Atomico, Index, Seedcamp and LocalGlobe are missing.
Firms outside the seed enter Accounts only through signals (step 3) unless the seed is
topped up.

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
* [ ] LinkedIn export import: parked, see Backlog "Prior outreach status".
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

Part A (2 Dec 2026): framework + Companies House + RSS.
* [x] monitor.py: fetch -> keyword filter -> dedupe on Signals.source_url -> Haiku
      (classify.py: JSON schema, "unsure" allowed, exact evidence quote that code checks
      is really in the text) -> matching.py -> website check (website.py) before adding a
      firm -> append Signals + update Accounts -> rescore (score.run) -> digest.
      --dry-run fetches and classifies but writes nothing. --days N, --sources.
* [x] Sources: sources/companies_house.py (new LPs, fund-like names), sources/rss.py
      (Sifted, Tech.eu, Tech.eu "vc" tag, EU-Startups), sources/realdeals.py.
      * Real Deals has NO feed: the Venture Views page is parsed. Its newest article is
        dated 22 Aug 2024, so the column looks dormant; it yields nothing today.
      * Sifted and Tech.eu feeds ignore paging and hold only their latest ~24 / ~20
        stories (about 6 days / 1.5 days), so a weekly run misses part of Tech.eu's week.
        Tech.eu's "vc" tag feed (VC fund news only) is added to cover it. EU-Startups
        pages back fine. Option for later: run the news fetch daily.
* [x] Classifier test: tests/test_classifier.py on 50 real hand-labelled headlines
      (20 VC fund events, 12 startup rounds, 9 PE fund events, 9 PE deals / other news).
      Two runs: category accuracy 94% and 90%; VC fund events precision 20/20 and 19/19,
      recall 20/20 and 19/20; trigger type and firm name right on every VC event found.
      Misses are harmless: PE funds called unsure, PE deals called PE fund events, and
      once an unverifiable quote sent a real VC close to unsure (Review), not lost.
      Cost about $0.014 per 50 items.
* [x] Rules added after the first dry run (they are in monitor.py):
      * Several outlets on one event: one signal per firm within 7 days; when outlets
        disagree, the "still raising" reading wins over final_close (also in score.py
        for same-day ties).
      * Companies House names Haiku cannot place (12 of 15 in a week: PE, property,
        family vehicles) are listed in the digest, not written or sent to Review.
        Unsure NEWS items still go to Review.
      * New firm PitchBook lists but step 1 dropped (e.g. CommerzVentures, a CVC) ->
        Review, not added (check runs locally only; the PitchBook file is not on GitHub).
      * New firm outside Europe (target countries) / US -> not written.
      * Website check (website.py): only a site the ARTICLE links to (and whose home page
        shows the firm name plus investor words) lets a new firm be added automatically.
        Guessed domains (name + .com/.vc/...) are only a suggestion in Review: in testing
        nauta.vc (a Brazilian adviser) and connection.de (a German consultancy) passed a
        looser check. So new firms from Companies House always go to Review.
      * Review decisions on needs_review signals (type firm_match) are applied on the
        next run by appending a resolved copy; Signals stays append only.
* [x] Final dry run 2 Dec 2026 (last 8 days, 101 news items + 23 registrations, Haiku
      $0.011): 2 matched signals (Planet A Fund II launch -> raising_now; Passion Capital
      Growth I LP -> raising_now), 0 new accounts, 3 Review items (Nauta Tech VI and
      Opportunity I vehicles, website guessed nauta.vc is WRONG, real one is
      nautacapital.com; Connection Coinvest 19 LP, probably PE; CommerzVentures Fund IV,
      a CVC). 11 unclear registrations listed, not written. Nesprit (Hungary) and
      BlackPeak (Bulgaria) skipped: outside target geography.
* [x] First real run 2 Dec 2026 (python monitor.py, 8-day lookback, Haiku $0.0113):
      matches the final dry run. Signals: 6 rows = 2 matched (Planet A fund_launch
      €200m -> raising_now; Passion Capital Growth I LP new_vehicle -> raising_now) +
      4 needs_review (Nauta Tech VI and Opportunity I, Connection Coinvest 19,
      CommerzVentures Fund IV). Review: 3 new firm_match rows (the two Nauta signals
      share one). 0 new accounts. Tier change: Passion Capital C -> B. 9 unclear
      Companies House names listed, not written (11 in the dry run: Haiku placed the
      two Synova vehicles as PE this time). Nauta Review row: website set to
      nautacapital.com (approving it now creates the account with that domain).
      Finding: Planet A stays Tier C (60). Its signal makes it raising_now, but PitchBook
      shows no open fund and the Sifted story gave no fund number, so score.py cannot
      tell it is raising Fund II (funds_closed 1 + 1) and gives 0 fund points. Fix to
      decide: when a signal makes a firm raising_now, use funds_closed + 1.
Part B (2 Dec 2026): four more sources. DONE: dry run reviewed by Zaki, real run done,
committed and pushed. Monday schedule still OFF.
* [x] sources/google_alerts.py (google_alert): reads config.GOOGLE_ALERTS_FEEDS (empty
      until Zaki pastes the feeds in), unwraps google.com/url redirects. 8 recommended
      queries + exact setup clicks in docs/google-alerts.md.
* [x] sources/sec_form_d.py (sec_form_d): EDGAR daily form index (the path is
      daily-index/YYYY/QTRn/form.YYYYMMDD.idx, no "/form/" folder), forms D and D/A,
      each primary_doc.xml read, kept if Pooled Investment Fund + Venture Capital Fund.
      No Haiku. New D -> new_vehicle; D/A -> other with total amount sold in amount_m.
      SEC_USER_AGENT in .env, .env.example and the workflow env; ~8 requests/second.
      Rule added after the first test: a filing counts only with a European link (fund
      or a related person with an address in a target country). Name-only matching
      produced false matches (US "Mission" fund -> Spanish Mission; "TA", "AP" fuzzy
      hits). Everything else is counted for the US expansion.
      Note: a few VC funds file as "Other Investment Fund" (1 in 56 on 30 Nov, 1EP
      Ventures II) and are missed by the fund-type filter.
      Speed: one request per filing, ~13 min for 14 days, ~7 min for the weekly 8 days.
* [x] sources/eif.py (eif_bbb): no RSS and no public list of funds EIF backs; reads the
      press-release sitemap (allowed by robots.txt), shortlists by last-modified date and
      keeps pages whose own publication date is in the window.
* [x] sources/bbb.py (eif_bbb): BBB's site, including Venture Link (its list of funds),
      is behind a Cloudflare bot check (403) and is not read. Uses GOV.UK's official BBB
      news feed instead (16 items back to 2019; low yield). Venture Link can be watched
      via Google Alert 7 or a Clay scraper (docs).
* [x] sources/clay_inbox.py (clay_alert): new Sheet tab "Clay Inbox" created (10
      columns). Unprocessed rows -> Haiku -> processed / processed_at / signal_id filled
      after a real run; rows never deleted. Setup and column mapping in docs/clay-alerts.md.
* [x] Classifier: a public body committing to a VC fund = vc_fund_event for the manager
      (first_close unless final). 5 real EIF/BBB items added (55 in the test set): all 5
      right. Overall 49/55 (89%), VC precision 21/22 (Coniston Capital, a PE firm, called
      VC once), recall 21/22. Evidence check now accepts quotes shortened with "...".
* [x] Dry run --days 14 (2 Dec 2026), Haiku $0.008:
      | source          | fetched | new | passed filter | Haiku | signals | review |
      | rss             |      44 |  43 |             4 |     4 |       0 |      0 |
      | realdeals       |       0 |   0 |             0 |     0 |       0 |      0 |
      | companies_house |      20 |  16 |            16 |    16 |       0 |      0 |
      | google_alerts   |       0 |   0 |             0 |     0 |       0 |      0 |
      | sec_form_d      |     388 | 387 |           387 |     0 |       0 |      6 |
      | eif             |       1 |   1 |             1 |     1 |       0 |      0 |
      | bbb             |       0 |   0 |             0 |     0 |       0 |      0 |
      | clay_inbox      |       0 |   0 |             0 |     0 |       0 |      0 |
      SEC: 2,273 Form D filings, 388 VC funds; 6 with a European link -> Review (Balderton
      Capital IX and Growth II via Luxembourg; Nextech x4, Swiss/Luxembourg); 363 US VC
      Form Ds counted, not written. Zaki's Review decision on Nauta was applied in the dry
      run: new account Nauta (nautacapital.com) with its 2 Companies House signals.
      Yielded nothing in this window: Real Deals (dormant since Aug 2024), BBB (no GOV.UK
      item in 14 days), Google Alerts (no feeds yet), Clay Inbox (empty), EU-Startups
      (switched on a Cloudflare bot check on 2 Dec: 403; Google Alert stand-in in docs).
* [x] Real run 2 Dec 2026 (8-day lookback, Haiku $0.0099; SEC read 1,215 Form Ds, 225
      VC funds): 7 new Signals rows (Signals now 13). Nauta: Zaki's Review approval
      applied -> new account ac_ac2199d5 Nauta (nautacapital.com, first_source
      companies_house, raising_now, Tier C: country unknown so no geography points)
      with its 2 Companies House signals. 5 SEC Form Ds to Review (3 new rows): Balderton
      Capital IX + Growth II (Luxembourg; Balderton is not in the PitchBook export) and
      Nextech x3 (Swiss/Luxembourg). 209 US VC Form Ds counted, not written. EU-Startups
      was readable again (39 items): its Cloudflare block on 2 Dec was temporary. EIF 1
      item (not a VC commitment), BBB / Google Alerts / Clay Inbox / Real Deals: 0.
* [x] Google Alert feeds: Zaki's 9 alerts in config.GOOGLE_ALERTS_FEEDS (2 Dec 2026).
* [ ] Zaki: decide the Balderton and Nextech Review rows; set up the Clay push.
* [x] SEC filings read 4 at a time (config.SEC_WORKERS) with one shared spacing, so
      all together stay near 8 requests a second (measured: at most 9 in any second;
      SEC's limit is 10). Same items in the same order as one at a time (45 VC funds,
      1-2 Dec). Gain depends on how fast SEC answers: on 3 Dec it answered fast and
      one at a time already ran at ~7.5/s, so no difference; on 2 Dec it ran at ~3/s,
      where this is ~2.5x faster. Floor: ~1,200 weekly filings / 8 per second, about
      2.5 minutes.

### Part C: Monday schedule on, private summary. DONE (3 Dec 2026)
* [x] Digest written to the GitHub job summary ($GITHUB_STEP_SUMMARY) as markdown:
      new signals, new accounts, tier changes, Review items (with a link to the Review
      tab), unclear Companies House names, per-source table, failed sources, Haiku cost.
      Never Slack or a Scout channel; no article text or secrets. Locally it prints as before.
* [x] Failures: one failed source is marked in the summary and the run carries on; every
      source failing, every Haiku call failing, or a crash fails the job (GitHub emails
      Zaki). Tested locally by simulating each case.
* [x] GitHub secrets added by Zaki: GOOGLE_SERVICE_ACCOUNT_JSON, GOOGLE_SHEET_ID,
      ANTHROPIC_API_KEY, COMPANIES_HOUSE_API_KEY, SEC_USER_AGENT.
* [x] Schedule ON: Mondays 06:17 UTC, 30-minute job timeout, "Run workflow" button kept.
      First scheduled run: Monday 7 Dec 2026.
* [x] First manual run on GitHub (3 Dec 2026) reached the Sheet: 19 new Signals rows (all
      Google Alerts; Signals now 32), 15 new Review rows, 1 account updated (Hoxton
      Ventures, from a doubtful lawsuit article that mentions Fund IV: check it).
* [x] Reduce Google Alerts noise in Review (3 Dec 2026). Replaying the first run's 66
      Google Alerts items: Review items 19 -> 10, Haiku $0.017.
      1. Haiku now gives the manager's country from the text or its own knowledge, so
         firms outside Europe and the US are dropped (LoftyInc: Nigeria; Indian, Israeli,
         Romanian items); unsure items are checked for geography too. US firms stay in
         scope (Andreessen Horowitz, Khosla still go to Review). Classifier test: 49/55
         (89%), VC precision and recall 22/22.
      2. A firm already waiting in Review from a story within 7 days is not added again;
         unnamed items are matched on the firm's name in their headline or snippet
         (Porsche Ventures 4 -> 1). Not applied to SEC Form D.
      3. Google Alerts items whose link or headline shows only years two or more years
         back are dropped before Haiku (a 2015 PEI recap, the 2018 Sitara story). The
         snippet is not used: current stories mention earlier years ("its debut fund
         closed in 2023").


### Backup schedules (7 Dec 2026)
* [x] GitHub sometimes drops scheduled runs, so monitor.yml has backups besides Monday
      06:17 UTC: Monday 10:17 and 14:17, Tuesday 06:17. Every scheduled run first asks
      the GitHub API (GITHUB_TOKEN, read-only permissions) whether this workflow already
      has a successful run since Monday 00:00 UTC. If yes, all later steps are skipped:
      the job ends green in seconds, no Claude calls, no Sheet writes. A failed Monday
      run therefore also gets retried. Manual "Run workflow" runs skip the check and
      always run in full.
* [x] Each full, successful run writes "Last monitor run: <UTC time> (run #N)" to cell
      T1 of the Signal Priority tab (right of the table, so the weekly rebuild of A:R
      and the Signal Roundup formula are untouched).

## Step 4: Prospects and LinkedIn URLs (Tier A first)
* Python fetches each firm's team page; one Claude call picks people and role_bucket
  (instructions adapted from the scout-fund-team-prospects skill).
* No team page or unclear: agent fallback with web search, capped turns.
* LinkedIn URL: Scout first (scheduled Claude task with the Scout connector), Clay only for
  misses. Record linkedin_url_source. Clay stays for now (decided 3 Dec 2026); see the
  backlog item on replacing Clay after 17 Dec.

Done when: Tier A accounts have People rows with LinkedIn URLs.

### Part A: people from firm websites (people.py). DONE 3 Dec 2026 (Sonnet)
* [x] people.py: firms from the "Open Funds (Pre-Signals)" tab, in order, with
      people_in_sheet = 0 and not excluded (161 firms; 28 have no website). Home page ->
      links whose path segment or link text is a team / about / IR word (up to 3 pages;
      home page itself if none) -> one Claude call picks up to 5 people (IR owner,
      partners / budget holders, 1-2 daily-user juniors; rules from the
      scout-fund-team-prospects skill) -> code drops any name not on the page.
      No website, unreachable, unreadable (JavaScript) or nobody found: tab notes get
      "needs_people_research: <why>". People rows appended (same person_id rule as
      import_prior.py, never duplicated); tab cells prospected / prospected_on / notes
      written one by one, found by account_id. Options --dry-run, --limit, --model,
      --compare. Cost logged per firm.
* [x] Pilot, first 10 firms, Haiku vs Sonnet on the same pages (nothing written):
      * 7 firms read, 3 need research (Beyond Impact, Cloudberry Ventures, Connect
        Ventures: no website in Accounts).
      * Same picks on 3 firms (Asabys, Atempo, EduCapital). Brighteye: Sonnet added the
        Head of Platform. Capmont: both found the Director Fundraising; Sonnet also the
        Fund Operations Manager. Climentum: both found Dörte Hirschberg (GP who leads
        investor relations) once a text-encoding bug was fixed.
      * e2vc (titles printed before names): Sonnet paired names and titles correctly;
        Haiku gave all 5 people someone else's title.
      * No invented names from either model (the name check dropped none after the fix).
      * Cost per firm read: Haiku ~$0.001, Sonnet ~$0.015. All 161 firms: Haiku ~$0.15,
        Sonnet ~$2.50.
      * Fixes during the pilot: link matching on whole path segments (blog posts with
        "team" in the slug were picked); www. / http:// fallback (EduCapital's
        certificate); UTF-8 when a site declares no encoding (Climentum).
* [x] Model: Sonnet (Zaki, 3 Dec 2026), config.PEOPLE_MODEL = "sonnet".
* [x] Real run 3 Dec 2026, all 161 firms: 488 people written to People (People now
      657 rows): 278 partner_budget_holder, 141 junior_daily_user, 47 fundraising_ir,
      22 other. 105 firms got people (min 1, average 4.6, max 5; 77 firms got 5); 39 of
      them have an IR / fundraising person. 56 marked needs_people_research in the tab
      notes: 28 no website in Accounts, 19 team not listed on the pages read, 5 drawn
      by JavaScript, 2 unreachable, 2 nobody suitable. No invented names dropped. Cost: $2.11 for the real runs ($2.52 with the pilot and checks).
      * Fixed after the first pass: links written with single quotes were missed
        (Bullnet: 5 people on re-run); a team page drawn by JavaScript is now reported
        as such (BrightCap) instead of "team not listed"; all-lowercase names are
        capitalised (e2vc). --redo-research re-reads firms marked needs_people_research
        that have a website.
      * Known gap: Capital T's /teams pages are its portfolio companies, not its team.
      * Spot-check with Zaki (Haatch, Boundary Holding, Nucleus, Draper B1, Invivo):
        picks look right. To watch: a fund-operations head is sometimes put in
        fundraising_ir (Invivo); Boundary Holding is a holding (ICP says drop).
* [ ] Not yet: individual profile pages (the skill opens each one; team pages usually
      give name + title), and the web-search fallback for needs_people_research firms.

### Signal-first priority + old imports checked. DONE 3 Dec 2026
* [x] Accounts: signal_priority (yes / blank, dropdown), signal_priority_since,
      priority_reason. Set by priority.mark() for fund_launch / first_close /
      second_close / new_vehicle on matched or new-account signals; a final close never
      creates one and, as the newest event, removes it; excluded firms never.
* [x] New "Signal Priority" tab (same layout and formula columns as Open Funds, plus
      signal_type, signal_date, source_link; newest first). Rebuilt by monitor.py every
      run, keeping prospected / prospected_on / notes. The list to prospect FIRST.
* [x] monitor.py: after the rescore, refreshes the tab and runs people.py on priority
      firms not yet checked (also on GitHub Actions). Summary starts with "New signal
      priorities" (firm, signal, people found or needs research). A people-step failure
      is reported without failing the run.
* [x] Backfill (priority.py --backfill): Planet A (Fund launch, 2 Dec, Sifted), Nauta
      (New fund vehicle, Nauta Opportunity I, 30 Nov, Companies House), Passion Capital
      (New fund vehicle, Passion Capital Growth I, 27 Nov, Companies House). Hoxton has a
      signal but is excluded. Review-approved firms get marked when Monday applies them.
* [x] people.py run 3 Dec 2026 on the 43 firms not yet checked against their website
      (3 priority firms first, then the 40 Open Funds firms whose people came from old
      imports; the other 161 were done earlier the same day by this process):
      63 people added (Planet A 5, Nauta 5, Passion Capital 4), 103 existing people
      "confirmed on website", 4 "not found on website" (1 at Cusp, 1 at Meridian Health,
      2 at Mosaic; see People notes), 13 firms need research. Cost $0.53. People now 720 rows; Open Funds 201 of 201 prospected.
* [x] first_name: titles stripped (14 rows fixed, e.g. "Dr X Y" -> X, "Prof. Dr. X Y"
      -> X); import_prior.py and people.py use
      people.first_name_of().
* [ ] Watch: Sonnet occasionally picks someone the rules exclude (Nauta: a Marketing
      Associate as a junior); the 4 "not found" people may have left their firms.

### Step 4b: LinkedIn URLs (daily scheduled Claude task). Set up 3 Dec 2026
* [x] Daily scheduled Claude task "LinkedIn URL lookup: Scout then Clay" (runs on the
      Claude plan with the Scout and Clay connectors, outside this repo): fills blank
      People.linkedin_url, sets linkedin_url_source = scout or clay, and appends
      "scout_checked <date>" / "clay_checked <date>" (plus "no match" and the reason)
      to People.notes so nobody is checked twice. Scout first; Clay only for misses.
      Read-only on Scout. Order: Signal Priority firms first, then Open Funds order.
      A URL is accepted only if the source shows the person at that firm.
* [x] Repo rules (CLAUDE.md, People): never remove the markers when editing notes;
      never overwrite a non-blank linkedin_url. people.py already only appends rows
      and adds to notes. import_prior.py rewrote the whole People tab from a copy read
      at the start, so a lookup written meanwhile could be lost: it now re-reads People
      just before writing and applies only its own changes (merge_people).
* [ ] Check after the first few days: share of People with a URL, scout vs clay, and
      the "no match" reasons.

## Step 5: Outreach
Manual for now (decided 8 Dec 2026): Zaki sends invites and messages himself on LinkedIn;
no HeyReach yet.
* [x] Outreach interface (8 Dec 2026): local Streamlit app, `streamlit run outreach_app.py`
      (logic in outreach.py). Queues: Send T1, T2 due (3 working days after T1), T3 due (3
      working days after T2), Replied, To invite (signal priority, then Tier A, then B; max 5 per firm (was 3, raised 9 Dec);
      IR first), Waiting, Finished, Search. Each button appends a Touches row and sets
      outreach_status / invite_date / accepted_date. Free to run (no AI calls).
* [x] Always on (8 Dec 2026): starts at login via ~/Library/LaunchAgents/
      com.scout.outreach-app.plist, bookmark http://localhost:8501.
* [x] Skip / Snooze on To invite (9 Dec 2026): reason required, optional "everyone at
      this firm" (default for "Recently closed fund", which also defaults to an
      18-month snooze); Skips tab + a People.notes line; Skipped page with Restore; a
      new signal brings people back (ends a snooze early). Never touches
      outreach_status / do_not_contact. Tests: python tests/test_outreach.py.
* [x] T2 / T3 counted in working days: 3 after each touch (was 5 and 7; changed 10 Dec
      2026); public holidays not skipped.
* [x] People tracking columns (9 Dec 2026): last_touch, next_step, next_step_due,
      skip_status ... at the end of People, kept current by the app and
      `python outreach.py --sync-people`. Skip / Snooze also on Waiting to accept
      (reasons now include "Has already ignored me on LinkedIn" and "Has not accepted
      my LinkedIn request"). Page bar: tiles with icons, people and firm counts.
* [x] Team page button per firm; up to 5 people per firm.
* [x] Stats page (sidebar, 10 Dec 2026): funnel with connection / reply / meeting rates,
      last 7 days, results by role and by firm type (outreach.stats). Basis for step 6.
* [x] To invite: per firm "Mark all as invited" and "Open N LinkedIn profiles"; T1
      cards: edit with Claude (instruction box + undo) and a copy box.
* [ ] Zaki to use it for a week and say what to change (undo button? snooze? T2/T3 drafts?).
* [x] Message suggestions (9 Dec 2026): T2 / T3 boxes prefilled with Zaki's wording
      (config.T2_TEMPLATE / T3_TEMPLATE); "Suggest T1" on each T1 card = one Sonnet
      call (~2.6 cents) using docs/scout-context.md (rules + Zaki's real T1s), the
      firm's latest signal, fetched posts and 2 to 3 name-drops matched on profile
      (no Scout connection checks). Draft saved to People.t1_draft. Customer profiles
      built once from public sources ($1.30), refreshed only for new customers.
* [x] Paragraphs 2 and 3 reused per firm (9 Dec 2026): a colleague's sent T1 (else their
      draft) at the same firm prefills the box for free; Sonnet then writes only the
      first line (~1 cent instead of ~2.6).
* [ ] Clay posts: build the Clay table (docs/clay-posts.md), add CLAY_POSTS_WEBHOOK_URL
      to .env, create the LinkedIn Posts tab (Zaki to approve), test one person.
* [ ] Exclusions refresh task: also fill website_domain for customers (most are blank;
      drafts.py falls back to data/customer_websites.json from Scout).
* [ ] Zaki ticks t1_approved before a draft is sent.
* [ ] Every invite and message is logged in Touches.
* [ ] Later: decide on HeyReach (see Backlog "HeyReach integration").

## Step 6: Learn
Monthly: acceptance and reply rates by tier, first_source, trigger_type, opener_type
and name_drop_used. Adjust scoring weights and copy.

## Backlog
* [ ] Ask Scout engineering for API access to board cards (PROSPECTIVE_CUSTOMERS,
      CURRENT_CUSTOMERS). Then refresh the Exclusions tab in Python at the start of each
      Monday run and switch off the "Refresh Scout exclusions" Claude scheduled task.
* [x] Exclusions refresh set to twice a month (1st and 15th) until the API route exists.
* [ ] Prior outreach status (parked 8 Dec 2026: step 5 goes ahead without it). For now
      every People row is not_contacted and Touches is empty, so the Sheet does not know
      who was contacted before. Do afterwards:
      * LinkedIn data export: requested 1 Dec 2026 but no email ever arrived (checked
        8 Dec). Re-request (Settings > Data privacy > Get a copy of your data: Messages,
        Connections, Invitations), unzip into ~/Documents/Scout/08 LinkedIn Export/, then
        run the step 1 import (threads with people at firms in Accounts only).
      * Zaki to confirm which of the 29 drafted Clay T1s were sent (24 People rows have a
        t1_draft), and set their outreach_status / Touches rows.
      * Then reconcile outreach_status for everyone already invited or messaged.
* [ ] HeyReach integration (parked 8 Dec 2026; outreach is manual for now). If adopted:
      push approved prospects to HeyReach (CSV first, API later, key as HEYREACH_API_KEY
      in .env and GitHub secrets) with personalisation variables; sync approved T1s to
      send; pull accepted / replied back into People and Touches.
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
* [ ] General testing of the whole pipeline once steps 3 to 4 run end to end: spot-check
      a sample of firms from source to Accounts to People, and list improvements. Key
      question: are the people returned for each firm sufficient (right roles: IR /
      fundraising owner, partners, daily-user juniors; enough per firm; nobody missing)?
* [ ] Review agent: a scheduled Claude task (runs on the Claude plan, no API bill) every
      Monday after the monitor, using Sonnet (Opus is overkill, Haiku too weak for multi-step
      checks). It reads new Review tab rows, does a few web searches per item (real website,
      VC vs PE / CVC / public fund, single-LP check) and fills a suggested decision, a one-line
      reason and evidence links. Zaki still makes the final call. If volume grows (e.g. US
      expansion), move it into monitor.py as a small Python agent with Sonnet and capped searches.
* [ ] Revisit Google Alerts and source coverage (after 2 to 3 weekly runs):
      * Risk: the 9 broad Google Alerts may flood the Review tab with uncertain firm matches.
        Look at real volumes per alert; drop or tighten noisy queries; consider sending
        low-confidence Google Alert firms to a digest-only list (like unclear Companies
        House names) instead of Review.
      * Decide the final alert set deliberately (which events, which countries, which
        wording), not the first-draft 9.
      * Coverage audit: are we missing outlets or registers? Candidates to assess: national
        startup press (UKTN, Maddyness UK/FR, Silicon Canals NL, Deutsche Startups /
        Gruenderszene DE, El Referente ES, StartupItalia IT, Breakit SE, ArcticStartup
        Nordics), press-release wires (PR Newswire, Business Wire), fund registers (ESMA
        EuVECA register, Luxembourg CSSF, Spain CNMV, France AMF), and GP posts on LinkedIn.
        For each: does it have a feed, is it blocked, and does it add firms we miss today?
* [ ] Clay paid month runs 17 Nov to 17 Dec 2026 ($185, Launch credits). Use the credits
      on step 4 LinkedIn URL misses before then; cancel before 17 Dec if not renewing.
* [ ] Use an agentic search tool (e.g. Parallel or Exa) wherever this project needs web
      search, instead of an LLM's built-in search (Jordan Crawford's advice: built-in LLM
      search is weak for agentic search). Candidate places:
      * Step 4 fallback: firms with no readable team page (who works there, what roles).
      * Review agent: checking a firm's real website, VC vs PE / CVC / public fund, single LP.
      * Monitor: confirming a guessed website before a new firm is added (today guessed
        domains like nauta.vc go to Review); checking vague "raises a fund" stories.
      * Seed gaps: finding European VCs missing from the PitchBook seed.
      Test on a small sample against Claude's own web search first; keep it only where it
      is clearly better. Needs an API key in .env (and GitHub secrets if run there).
* [ ] Replace Clay after 17 Dec 2026 (if not renewing). Clay's jobs here: LinkedIn URLs for
      people Scout misses, and web research for firms with no readable team page.
      * Candidates checked 3 Dec 2026: Apify LinkedIn URL finders (name + company -> URL,
        pay per result, cents; community-built, so test quality); Parallel (web search /
        research API, not an enrichment tool; ~$1 to $5 per 1,000 searches with a free
        monthly allowance; best for the no-website research); Blitz API (from $99/mo,
        unlimited employee finder and LinkedIn lookups; overkill unless we go wide, e.g. US).
      * Before 17 Dec, while Clay credits are paid: test Clay vs an Apify finder vs Parallel
        on ~20 people Scout missed; compare correct hits, wrong hits and cost per hit.
      * Not for this job: FullEnrich (work emails / mobiles, needs a LinkedIn URL as input;
        from $29/mo, pay only when found). Revisit only if an email channel is added.


## Housekeeping
* Replace the connection-test monitor.py before running it again (it writes to Accounts).
* [x] 1 Dec 2026: GitHub repo made private; Monday schedule in monitor.yml switched off
      (manual "Run workflow" button kept). Step 3: uncomment the schedule once the real
      monitor.py runs locally end to end.
* Commit project files: CLAUDE.md, PLAN.md, requirements.txt, monitor.yml and code.
  Never commit .env, service-account.json, .venv or data/.
