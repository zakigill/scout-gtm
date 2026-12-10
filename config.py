"""Settings for scout-gtm. No secrets here: those live in .env / GitHub secrets."""

from pathlib import Path

# --- Seed data -------------------------------------------------------------

PITCHBOOK_EXPORT = (
    Path.home()
    / "Documents/Scout/05 Market Research/PitchBook Data Exports"
    / "PitchBookEUVCsFundraisingOctober2026.xlsx"
)
PITCHBOOK_SHEET = "Data"
PITCHBOOK_HEADER_ROW = 8  # rows 1-7 are PitchBook notes

# --- ICP filters (step 1) --------------------------------------------------

# PitchBook "HQ Global Sub Region" values we keep. "Northern Europe" is the Nordics
# plus the Baltics. Add "Southern Europe" here to bring in Spain, Italy, Portugal.
REGIONS = ["Western Europe", "Northern Europe"]

# Countries kept even though their PitchBook sub-region is not in REGIONS
# (Italy and Spain are "Southern Europe"). Added 1 Dec 2026.
EXTRA_COUNTRIES = ["Italy", "Spain"]

INVESTOR_TYPES = ["Venture Capital"]  # PitchBook "Primary Investor Type"

# Firms whose PitchBook "Investor Status" contains any of these words (any case) are
# dropped. Covers "Acquired/Merged", "Acquired/Merged (Operating Subsidiary)" and any
# future wording PitchBook uses.
DEAD_STATUS_WORDS = ["out of business", "acquired", "merged"]

# Possible public / government funds (development banks, regional agencies, state
# funds). The ICP says they are not a fit, but the signals are fuzzy, so matches go to
# the Review tab for Zaki to decide (exclude / keep) instead of being dropped.
# Patterns are regular expressions, matched case-insensitively. Tuned 1 Dec 2026 on the
# PitchBook seed: 34 firms flagged, all plausibly public.
PUBLIC_FUND_NAME_PATTERNS = [
    # Generic words for public bodies (bank as a whole word, so "Softbank" is not hit)
    r"\bbank\b", r"-bank\b", r"nbank", r"strukturbank", r"\bbanca\b", r"\bbanco\b",
    r"f(ö|oe)rder", r"development", r"commission", r"\bagency\b", r"\bagencia\b",
    r"\bagenzia\b", r"\bagence\b", r"ministry", r"government", r"\bregione\b",
    r"\br(é|e)gion\b", r"sviluppo", r"ontwikkelings", r"wirtschaftsservice",
    # Named state, regional and supranational investors
    r"bpifrance", r"\bnato\b", r"\bebrd\b", r"business finland", r"enterprise ireland",
    r"scottish enterprise", r"british business", r"\bjeremie\b", r"institut catal",
    r"innovatiefonds", r"innovationquarter", r"\buniiq\b", r"\bliof\b", r"\bnom\b",
    r"oost nl", r"\blrm\b", r"\bsod[a-z]{2,6}\b", r"finlombarda", r"friulia",
    r"lazio innova", r"hessen kapital", r"bayern kapital", r"niedersachsen", r"sachsen",
    r"midlands engine", r"north east fund", r"northern powerhouse", r"\bkfw\b", r"\bcdp\b",
    r"\benisa\b", r"\baxis\b", r"\bifu\b", r"\balmi\b", r"eifo", r"saminvest",
    r"investinor", r"nysn(ø|o)", r"\btesi\b", r"finnvera", r"carbon trust", r"\bpmv\b",
    r"\bsriw\b", r"\bsfpi\b", r"wallonie", r"\bgrowth fund\b", r"pa(í|i)s vasco",
    r"bizkaia", r"xesgalicia", r"\baws\b", r"o(ö|oe) hightech", r"gr(ü|u)nderfonds ruhr",
    r"deeptech & climate fonds",
]
PUBLIC_FUND_DESCRIPTION_PATTERNS = [
    r"government", r"state[- ]owned", r"publicly[- ]owned",
    r"public (sector|body|institution|agency|bank)", r"ministry", r"municipal",
    r"regional development", r"development (bank|agency|company)", r"promotional bank",
    r"economic development", r"arm of (nato|the european|the government|the state)",
    r"owned by the (state|government|region|city|county|province)",
]
# PitchBook "Other Investor Types" values that mean a public owner.
PUBLIC_FUND_INVESTOR_TYPES = ["Government", "Sovereign Wealth"]

# A VC fund is usually raised every ~3 years, so a firm whose last fund closed
# 2.5 to 3.5 years ago is probably about to raise the next one.
NEXT_FUND_MIN_YEARS = 2.5
NEXT_FUND_MAX_YEARS = 3.5

# Email domains that say nothing about the firm's own website.
GENERIC_EMAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "hotmail.com", "hotmail.co.uk", "outlook.com",
    "yahoo.com", "yahoo.co.uk", "icloud.com", "me.com", "live.com", "aol.com",
    "gmx.de", "gmx.net", "web.de", "t-online.de", "orange.fr", "free.fr",
    "protonmail.com", "proton.me",
}

# How close two normalised names must be (0 to 1) before we flag a possible match.
# Exact matches are certain; anything from here up to exact goes to review.
FUZZY_MATCH_THRESHOLD = 0.88

# --- Outreach --------------------------------------------------------------

RECONTACT_COOLDOWN_DAYS = 90

# Follow-up timing for the outreach app (outreach.py). Days counted from the
# previous message, only while the person has not replied.
# Counted in working days (Mon to Fri), decided 9 Dec 2026.
T2_AFTER_DAYS = 3   # T2 is due 3 working days after T1 (was 5; changed 10 Dec 2026)
T3_AFTER_DAYS = 3   # T3 is due 3 working days after T2 (was 7); after T3 it stops

# Invite queue: at most this many people per firm in the sequence at once, and a
# weekly cap shown in the app (LinkedIn restricts accounts that invite too fast).
MAX_PEOPLE_PER_FIRM = 5
INVITES_PER_WEEK = 100
INVITE_QUEUE_FIRMS = 10  # how many firms the invite tab shows at once (all their people)
OUTREACH_SENT_BY = "Zaki"

# Fixed follow-ups (Zaki's wording, docs/scout-context.md section 8). {first_name} is
# filled in by drafts.py. T1 is drafted per person by Sonnet (drafts.py).
T2_TEMPLATE = ("Hi {first_name}, if there's a GP or LP you're keen to build a relationship "
               "with, send me the name. I'll run it through Scout and show you your warmest "
               "route in (takes me 5 mins).")
T3_TEMPLATE = "Understand you're busy, here's a 2-pager on us."
# Customers that must never be name-dropped even while on the board (not a customer
# list: the live list comes from the Exclusions tab).
NEVER_NAME_DROP = ["Extantia"]
# Clay writes fetched LinkedIn posts here (docs/clay-posts.md).
LINKEDIN_POSTS_TAB = "LinkedIn Posts"
LINKEDIN_POSTS_HEADER = ["person_id", "linkedin_url", "fetched_at", "posts_raw"]

# Skip / snooze on the To invite list (never touches outreach_status or do_not_contact).
# A skip lasts while the firm's current signal is the one skipped on; a snooze also
# ends on its date. A new signal ends either, so the person comes back.
SKIP_REASONS = ["Recently closed fund", "Wrong fit (stage / sector / geography)",
                "Already in conversation via someone else", "Has already ignored me on LinkedIn",
                "Has not accepted my LinkedIn request",
                "Weak signal", "Other"]
SNOOZE_MONTHS = [3, 6, 12, 18]
SNOOZE_DEFAULT_MONTHS = 6
SNOOZE_MONTHS_BY_REASON = {"Recently closed fund": 18}
SKIP_WHOLE_FIRM_BY_DEFAULT = {"Recently closed fund"}   # "apply to everyone at this firm"
# Outreach progress kept on each People row (added at the END of the tab, so no
# existing column moves; the outreach app and `python outreach.py --sync-people`
# fill them from Touches and Skips).
PEOPLE_TRACKING_COLUMNS = ["last_touch", "last_touch_date", "last_outcome", "next_step",
                           "next_step_due", "skip_status", "skip_reason", "skip_until",
                           "t1_sent_date", "t2_sent_date", "t3_sent_date"]
NEXT_STEPS = ["invite", "wait to accept", "send T1", "send T2", "send T3", "reply", "none"]
SKIPS_TAB = "Skips"
SKIPS_HEADER = ["skip_id", "person_id", "account_id", "firm_name", "full_name", "signal_id",
                "kind", "reason", "reason_detail", "snooze_until", "skipped_by", "skipped_at",
                "undone_at", "undone_by"]

# Who to invite first at a firm (lower = earlier). IR feels the fundraising pain most.
ROLE_ORDER = {"fundraising_ir": 0, "partner_budget_holder": 1, "junior_daily_user": 2,
              "other": 3, "": 4}

# --- Models ----------------------------------------------------------------

MODEL_EXTRACT = "claude-haiku-5-5"
MODEL_DRAFT = "claude-sonnet-5-5"

# --- Scoring (step 2) ------------------------------------------------------
# Starting weights from PLAN.md; tune after Zaki reviews the top 30.

# Fit (max 50)
FIT_FUND_II_PLUS = 25        # raising Fund II or later
FIT_FUND_I = 15              # raising Fund I
FIT_GEO_EUROPE = 15          # Western or Northern Europe, all countries equal
FIT_GEO_US = 5
FIT_IR_STAFF = 10            # IR / fundraising person on the team

# Timing (max 50)
TIMING_CLOSE_0_6_MONTHS = 50   # first or second close announced in the last 6 months
TIMING_CLOSE_6_12_MONTHS = 25  # ... 6 to 12 months ago
TIMING_FUND_OPEN = 30          # fund open, no close announced yet
TIMING_LIKELY_SOON = 5         # "overdue but not yet raising": little urgency

# Tiers. Anything not A and below TIER_B_MIN_TOTAL is C.
TIER_A_MIN_TOTAL = 90   # was 70; raised with the tie-breakers (1 Dec 2026)
TIER_A_MIN_TIMING = 30
TIER_B_MIN_TOTAL = 70   # was 50

# Countries for accounts without a PitchBook sub-region (manual / signal-found firms).
EUROPE_COUNTRIES = {
    # PitchBook "Western Europe"
    "United Kingdom", "Germany", "Netherlands", "France", "Switzerland", "Belgium",
    "Luxembourg", "Ireland", "Austria", "Monaco", "Liechtenstein",
    # PitchBook "Northern Europe"
    "Sweden", "Denmark", "Finland", "Norway", "Iceland", "Estonia", "Latvia", "Lithuania",
}
US_COUNTRIES = {"United States", "USA", "US"}

# Words in a person's title that mean IR / fundraising staff. Titles, not role_bucket:
# the imported role buckets also tag operations people as IR.
IR_TITLE_WORDS = ["investor relations", "fundraising", "fund raising", "capital raising",
                  "capital raiser", "capital formation", "lp relations"]
IR_TITLE_ABBREVIATIONS = ["IR"]  # matched as a whole word, case-sensitive

# Tie-breakers (added 1 Dec 2026 after the first top-30 review: without signals,
# 212 firms tied at 70). Activity and team size add to fit; how fresh the open fund
# looks adjusts timing.
TB_INVESTED_LAST_12M = 10          # fit: PitchBook "Investments in the last 12 months" > 0
TB_TEAM_SIZE = 5                   # fit: # of Investment Professionals >= TB_TEAM_MIN
TB_TEAM_MIN = 3
TB_OPEN_FUND_FRESH = 10            # timing: fund open, last close 2 to 4 years ago
TB_FRESH_MIN_YEARS, TB_FRESH_MAX_YEARS = 2, 4
TB_OPEN_FUND_STALE = -15           # timing: fund open, last close 5+ years ago -> "verify"
TB_STALE_MIN_YEARS = 5

# --- Weekly signal monitor (step 3) ------------------------------------------

# How far back each run looks. A week plus a day of overlap, so nothing falls between
# two Monday runs; dedupe on source_url stops anything being written twice.
MONITOR_LOOKBACK_DAYS = 8

# RSS feeds. EU-Startups lets us page back (?paged=2, 3 ...) until the lookback window
# is covered. Sifted and Tech.eu ignore paging and only ever show their latest stories
# (Sifted ~24, about 6 days; Tech.eu ~20, about 1.5 days), so a weekly run misses part
# of their week. Tech.eu's "vc" tag feed holds only VC fund news, so it fills that gap.
RSS_FEEDS = {
    "Sifted": "https://sifted.eu/feed/",
    "Tech.eu": "https://tech.eu/feed/",
    "Tech.eu VC": "https://tech.eu/tag/vc/feed/",
    "EU-Startups": "https://www.eu-startups.com/feed/",
}
RSS_MAX_PAGES = 15
# Real Deals has no feed; its VC column is read from the category page instead.
REALDEALS_VENTURE_VIEWS = "https://realdeals.eu.com/articles/category/venture-views"

# Plain-code keyword filter before any AI: a news item goes to Haiku only if its title
# or summary matches one of these. Startup rounds that merely mention a fund pass too;
# Haiku sorts those out.
NEWS_KEYWORD_PATTERNS = [
    r"\bfunds?\b", r"first close", r"second close", r"final close", r"\bclos(e|es|ed|ing)\b",
    r"\bfund (i|ii|iii|iv|v|vi|vii|viii|ix|x|\d+)\b", r"\bvehicle\b", r"\blps?\b",
    r"limited partners", r"\bdebut\b", r"\bfundrais", r"capital raise", r"\banchor\b",
]

# Companies House: new limited partnerships, kept if the name looks like a fund.
COMPANIES_HOUSE_FUND_NAME_PATTERNS = [
    r"\bfund\b", r"\bcapital\b", r"\bventures?\b", r"\bvc\b", r"\bpartners\b", r"\binvest",
    r"\bgrowth\b", r"\bseed\b", r"\btech\b", r"\bequity\b", r"\bco-?invest", r"\bfeeder\b",
    r"\bci\b", r"\b(i|ii|iii|iv|v|vi|vii|viii|ix|x|\d+)\s+(l\.?p\.?|limited partnership)$",
]

# Haiku 5.5 list prices, US$ per million tokens, used to log what each run cost.
HAIKU_PRICE_IN_PER_M = 0.10
HAIKU_PRICE_OUT_PER_M = 0.50
SONNET_PRICE_IN_PER_M = 2.00
SONNET_PRICE_OUT_PER_M = 10.00

# Model people.py uses to pick prospects (step 4): "haiku" or "sonnet". Zaki picks
# after the 10-firm pilot: sonnet (3 Dec 2026; Haiku mixed up names and titles on e2vc).
PEOPLE_MODEL = "sonnet"

# --- Step 3 part B sources -----------------------------------------------------

# Google Alerts delivered as RSS (one URL per alert). Zaki pastes them in; see
# docs/google-alerts.md for the recommended queries.
GOOGLE_ALERTS_FEEDS = [
    "https://www.google.com/alerts/feeds/04836078398453108871/2299712536889277477",
    "https://www.google.com/alerts/feeds/04836078398453108871/11223248215951975377",
    "https://www.google.com/alerts/feeds/04836078398453108871/3657762467013814872",
    "https://www.google.com/alerts/feeds/04836078398453108871/14934641752765728189",
    "https://www.google.com/alerts/feeds/04836078398453108871/4465626911871648122",
    "https://www.google.com/alerts/feeds/04836078398453108871/10964697040848831409",
    "https://www.google.com/alerts/feeds/04836078398453108871/722198907601869282",
    "https://www.google.com/alerts/feeds/04836078398453108871/4683731828254359940",
    "https://www.google.com/alerts/feeds/04836078398453108871/9692002964477799605",
]

# SEC EDGAR. SEC asks for at most 10 requests a second. Requests are spaced at least
# this far apart across all workers together, which keeps us near 8 a second.
SEC_REQUEST_PAUSE_S = 0.12
# Filings read at the same time. One at a time spends most of its time waiting for
# SEC's reply (2-3 requests a second); 4 lets the shared spacing above set the pace.
SEC_WORKERS = 4
SEC_FUND_TYPES = ["Venture Capital Fund"]  # Form D investmentFundType values kept
# Form D "stateOrCountryDescription" values that count as target countries.
SEC_TARGET_COUNTRIES = {c.upper() for c in EUROPE_COUNTRIES | set(EXTRA_COUNTRIES)}

# EIF has no feed: its press-release sitemap lists every release (with a "last
# modified" date, not the publication date, so each page's own date is checked).
EIF_PRESS_SITEMAP = "https://www.eif.org/sitemaps/dynamic/page/media/press/release.xml"
# British Business Bank's own site (incl. the Venture Link fund list) sits behind a
# Cloudflare bot check that blocks scripts. GOV.UK republishes its press releases.
BBB_GOVUK_FEED = ("https://www.gov.uk/search/news-and-communications.atom"
                  "?organisations%5B%5D=british-business-bank")

# Sheet tab that Clay pushes alert rows into (see docs/clay-alerts.md).
CLAY_INBOX_TAB = "Clay Inbox"
CLAY_INBOX_HEADER = ["received_at", "firm_name", "website", "headline", "url",
                     "alert_type", "raw_text", "processed", "processed_at", "signal_id"]
