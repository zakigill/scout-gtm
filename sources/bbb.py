"""British Business Bank press releases, via GOV.UK's official news feed.

BBB's own site, including the Venture Link list of funds it has committed to, sits
behind a Cloudflare bot check that blocks scripts, so it is not read here. GOV.UK
republishes BBB press releases as an Atom feed. Fewer items than BBB's own news page
(mostly programme-level announcements); docs/google-alerts.md and docs/clay-alerts.md
describe two ways to watch Venture Link itself.
"""

import datetime

import feedparser

import config
from sources import get
from sources.rss import _clean


def fetch(since):
    feed = feedparser.parse(get(config.BBB_GOVUK_FEED).content)
    items = []
    for e in feed.entries:
        t = e.get("updated_parsed") or e.get("published_parsed")
        day = datetime.date(t.tm_year, t.tm_mon, t.tm_mday) if t else None
        if not day or day < since:
            continue
        items.append({
            "source_type": "eif_bbb",
            "source_name": "British Business Bank",
            "url": e.get("link", ""),
            "title": _clean(e.get("title")),
            "summary": _clean(e.get("summary"))[:1500],
            "published": day.isoformat(),
            "links": [],
        })
    print(f"  British Business Bank (GOV.UK): {len(feed.entries)} in feed, "
          f"{len(items)} since {since}")
    return items
