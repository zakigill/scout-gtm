"""Google Alerts delivered as RSS (feeds listed in config.GOOGLE_ALERTS_FEEDS).

Google wraps every link as https://www.google.com/url?...&url=<real link>&...;
the real article URL is unwrapped so dedupe and the website check see it.
"""

import datetime
from urllib.parse import parse_qs, urlparse

import feedparser

import config
from sources import get
from sources.rss import _clean


def unwrap(link):
    """google.com/url?rct=j&url=https://site/a&ct=ga -> https://site/a."""
    parsed = urlparse(link or "")
    if parsed.netloc.endswith("google.com") and parsed.path == "/url":
        real = parse_qs(parsed.query).get("url") or parse_qs(parsed.query).get("q")
        if real:
            return real[0]
    return link or ""


def fetch(since):
    items = []
    for n, url in enumerate(config.GOOGLE_ALERTS_FEEDS, 1):
        try:
            feed = feedparser.parse(get(url).content)
        except Exception as e:
            print(f"  Google Alerts feed {n}: could not fetch ({e})")
            continue
        alert = _clean(feed.feed.get("title", f"feed {n}")).replace("Google Alert - ", "")
        for e in feed.entries:
            t = e.get("published_parsed") or e.get("updated_parsed")
            day = datetime.date(t.tm_year, t.tm_mon, t.tm_mday) if t else None
            if day and day < since:
                continue
            link = unwrap(e.get("link", ""))
            items.append({
                "source_type": "google_alert",
                "source_name": f"Google Alerts ({alert})",
                "url": link,
                "title": _clean(e.get("title")),
                "summary": _clean(e.get("summary"))[:1500],
                "published": day.isoformat() if day else "",
                "links": [link],  # a firm's own press release can confirm its website
            })
    print(f"  Google Alerts: {len(config.GOOGLE_ALERTS_FEEDS)} feeds, {len(items)} items "
          f"since {since}")
    return items
