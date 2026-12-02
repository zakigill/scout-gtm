"""Quick website check before a new firm is added to Accounts.

Plain code, no AI: look for the firm's site among the links in the article, else try
a few likely domains (name + .com, .vc, .capital ...). A site counts only if its home
page loads, mentions the firm's name and reads like an investor (portfolio, fund ...).

Only a site the article itself links to is trusted enough to add a firm on its own.
A guessed domain is just a suggestion for the Review tab: in testing, nauta.vc (a
Brazilian adviser, not Nauta Capital) and eleven.fr both passed the page check.
"""

import re

import requests

from matching import normalise_domain, normalise_name
from sources import USER_AGENT

# Links in articles that are never the firm's own site.
NOT_FIRM_SITES = {
    "sifted.eu", "tech.eu", "eu-startups.com", "realdeals.eu.com", "linkedin.com",
    "twitter.com", "x.com", "facebook.com", "instagram.com", "youtube.com", "crunchbase.com",
    "dealroom.co", "pitchbook.com", "techcrunch.com", "bloomberg.com", "ft.com", "reuters.com",
    "google.com", "apple.com", "medium.com", "substack.com", "wikipedia.org", "eif.org",
    "eib.org", "british-business-bank.co.uk", "find-and-update.company-information.service.gov.uk",
}
GUESS_TLDS = [".com", ".vc", ".capital", ".ventures", ".eu", ".co.uk", ".fund", ".io",
              ".partners", ".de", ".fr", ".nl"]
INVESTOR_WORDS = re.compile(r"portfolio|invest|venture|fund|founders|limited partners|\bvc\b",
                            re.IGNORECASE)


def _slugs(firm_name):
    """'Planet A Ventures' -> ['planetaventures', 'planeta', 'planet-a-ventures', 'planet-a']."""
    full = re.sub(r"[^a-z0-9 ]", "", str(firm_name).lower())
    core = normalise_name(firm_name)
    out = []
    for words in (full.split(), core.split()):
        if words:
            for s in ("".join(words), "-".join(words)):
                if len(s) >= 3 and s not in out:
                    out.append(s)
    # Last resort: a distinctive first word alone ("Nauta Tech" -> "nauta").
    first = core.split()[0] if core else ""
    if len(first) >= 5 and first not in out:
        out.append(first)
    return out


def _page_is_firm(domain, firm_name):
    try:
        r = requests.get(f"https://{domain}", headers={"User-Agent": USER_AGENT},
                         timeout=8, allow_redirects=True)
    except requests.RequestException:
        return False
    if r.status_code != 200:
        return False
    # Visible text only: theme CSS is full of words like "portfolio" (a WordPress
    # grid class let connection.de, a German consultancy, pass as an investor).
    page = r.text[:300_000]
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I)
    # The page description counts too: some sites draw their text with JavaScript.
    meta = " ".join(re.findall(r'<meta[^>]+content="([^"]*)"', page, re.I))
    text = (re.sub(r"<[^>]+>", " ", html) + " " + meta).lower()
    core = normalise_name(firm_name).split()
    name_seen = bool(core) and core[0] in text
    # Two different investor words, so one stray mention is not enough.
    investor_words = {m.lower() for m in INVESTOR_WORDS.findall(text)}
    return name_seen and len(investor_words) >= 2


def find_website(firm_name, links=()):
    """Return (domain, how): how is "article link" (trusted), "guess" (a suggestion
    only) or "" when nothing was found."""
    slugs = [s.replace("-", "") for s in _slugs(firm_name)]
    if not slugs:
        return "", ""
    # 1. Links in the article whose domain carries the firm's name.
    for link in links:
        domain = normalise_domain(link)
        if not domain or any(domain == d or domain.endswith("." + d) for d in NOT_FIRM_SITES):
            continue
        label = domain.split(".")[0].replace("-", "")
        if any(s in label or label in s for s in slugs if len(label) >= 3) \
                and _page_is_firm(domain, firm_name):
            return domain, "article link"
    # 2. Likely domains.
    for slug in _slugs(firm_name):
        for tld in GUESS_TLDS:
            if _page_is_firm(slug + tld, firm_name):
                return slug + tld, "guess"
    return "", ""
