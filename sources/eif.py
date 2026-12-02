"""European Investment Fund press releases (commitments to VC funds and more).

EIF has no RSS feed and no public list of the funds it backs. Its press-release
sitemap (allowed by its robots.txt) lists every release with a "last modified" date,
which is often a re-stamp: the publication date is read from each page instead.
"""

import datetime
import html
import re
import time

import config
from sources import get

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"


def _meta(page, name):
    m = re.search(rf'<meta[^>]+(?:property|name)="{name}"[^>]+content="([^"]*)"', page) \
        or re.search(rf'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="{name}"', page)
    return " ".join(html.unescape(m.group(1)).split()) if m else ""


def fetch(since):
    sitemap = get(config.EIF_PRESS_SITEMAP).text
    entries = re.findall(r"<url>\s*<loc>([^<]+)</loc>\s*(?:<lastmod>([^<]+)</lastmod>)?",
                         sitemap)
    # A page published in the window cannot have been last modified before it.
    shortlist = [u for u, mod in entries if mod and mod[:10] >= since.isoformat()]
    items = []
    for url in shortlist:
        time.sleep(0.3)  # polite: a handful of pages a week
        try:
            page = get(url).text
        except Exception:
            continue
        m = re.search(rf"\b(\d{{1,2}} (?:{MONTHS}) 20\d\d)\b", page)
        day = datetime.datetime.strptime(m.group(1), "%d %B %Y").date() if m else None
        if not day or day < since:
            continue
        items.append({
            "source_type": "eif_bbb",
            "source_name": "EIF",
            "url": url,
            "title": _meta(page, "og:title"),
            "summary": _meta(page, "og:description") or _meta(page, "description"),
            "published": day.isoformat(),
            "links": [],
        })
    print(f"  EIF: {len(entries)} press releases in sitemap, {len(shortlist)} modified "
          f"since {since}, {len(items)} published since then")
    return items
