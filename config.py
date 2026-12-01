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

INVESTOR_TYPES = ["Venture Capital"]  # PitchBook "Primary Investor Type"

# Firms whose PitchBook "Investor Status" starts with one of these are dropped.
DEAD_STATUSES = ["Out of Business", "Acquired/Merged"]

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
