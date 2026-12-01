"""Firm-name normalising and matching, shared by build_universe.py and monitor.py."""

import difflib
import re
import unicodedata

import config

# Words that vary between sources for the same firm ("Acme Ventures" vs "Acme VC").
STOP_WORDS = {
    "ventures", "venture", "capital", "partners", "partner", "vc", "llp", "ltd",
    "limited", "gmbh", "ag", "sa", "sas", "bv", "ab", "as", "aps", "oy", "nv", "plc",
    "lp", "llc", "inc", "fund", "funds", "management", "investments", "the", "and",
    "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x",
}

# First words too common to suggest two firms are related.
GENERIC_FIRST_WORDS = {
    "climate", "common", "european", "europe", "global", "nordic", "nordics",
    "impact", "growth", "digital", "health", "future", "startup", "national",
    "international", "british", "german", "french", "swedish", "danish", "finnish",
    "italian", "italy", "spanish", "spain",
}


def normalise_name(name):
    """'Acme Ventures (LON: ACM) GmbH' -> 'acme'."""
    if not name:
        return ""
    text = str(name)
    text = re.sub(r"\(.*?\)", " ", text)  # drop "(LON: IPO)" and similar
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    words = [w for w in text.split() if w not in STOP_WORDS]
    return " ".join(words)


def domain_from_email(email):
    """'info@acme.vc' -> 'acme.vc'; generic mail providers return ''."""
    if not email or "@" not in str(email):
        return ""
    domain = str(email).split("@")[-1].strip().lower()
    return "" if domain in config.GENERIC_EMAIL_DOMAINS else domain


def normalise_domain(value):
    """'https://www.Acme.vc/team' -> 'acme.vc'."""
    if not value:
        return ""
    d = str(value).strip().lower()
    d = re.sub(r"^https?://", "", d).split("/")[0]
    return d[4:] if d.startswith("www.") else d


def match_firm(name, domain, candidates):
    """Match a firm against candidates: list of dicts with 'norm', 'domain', 'record'.

    Returns (status, record): ('matched', rec), ('needs_review', rec) or ('none', None).
    Order: domain, then exact normalised name, then close-but-uncertain name.
    """
    domain = normalise_domain(domain)
    if domain:
        for c in candidates:
            if c["domain"] and c["domain"] == domain:
                return "matched", c["record"]

    # Identical full names are a match, however short ("TA Ventures").
    raw = " ".join(str(name or "").lower().split())
    for c in candidates:
        if raw and " ".join(str(c["record"].get("firm_name", "")).lower().split()) == raw:
            return "matched", c["record"]

    norm = normalise_name(name)
    if not norm:
        return "none", None
    # Spacing alone does not make two firms different ("FinestLove" / "Finest Love").
    for c in candidates:
        if c["norm"] and c["norm"].replace(" ", "") == norm.replace(" ", ""):
            # A 1-2 letter leftover ("Fund F" vs "F Capital" both -> "f") is too thin
            # to be sure of, so it goes to review instead.
            return ("matched" if len(norm) > 2 else "needs_review"), c["record"]

    best, best_score = None, 0.0
    for c in candidates:
        if not c["norm"]:
            continue
        score = difflib.SequenceMatcher(None, norm, c["norm"]).ratio()
        # One name wholly inside the other ("acme" in "acme growth") is a likely
        # match too, but only for distinctive names (short ones match too much).
        shorter, longer = sorted([norm, c["norm"]], key=len)
        if len(shorter) >= 5 and re.search(rf"\b{re.escape(shorter)}\b", longer):
            score = max(score, config.FUZZY_MATCH_THRESHOLD)
        # Same distinctive first word: often sister vehicles of one house
        # ("Norrsken Launcher" / "Norrsken Evolve").
        first = norm.split()[0]
        if len(first) >= 6 and first not in GENERIC_FIRST_WORDS \
                and first == c["norm"].split()[0]:
            score = max(score, config.FUZZY_MATCH_THRESHOLD)
        if score > best_score:
            best, best_score = c, score
    if best and best_score >= config.FUZZY_MATCH_THRESHOLD:
        return "needs_review", best["record"]
    return "none", None
