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
