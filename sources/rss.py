"""European VC news from RSS feeds (Sifted, Tech.eu, EU-Startups)."""

import datetime
import html
import re

import feedparser

import config
from sources import get


def _clean(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return " ".join(html.unescape(text).split())


def _links(entry):
    """Outbound links in the full article body, when the feed carries it."""
    body = " ".join(c.get("value", "") for c in entry.get("content", []))
    return sorted(set(re.findall(r'href="(https?://[^"]+)"', body)))


def _published(entry):
    t = entry.get("published_parsed") or entry.get("updated_parsed")
    return datetime.date(t.tm_year, t.tm_mon, t.tm_mday) if t else None


def fetch_feed(name, url, since):
    items, seen = [], set()
    for page in range(1, config.RSS_MAX_PAGES + 1):
        page_url = url if page == 1 else f"{url}?paged={page}"
        try:
            feed = feedparser.parse(get(page_url).content)
        except Exception as e:  # a missing page just ends the paging
            if page == 1:
                print(f"  {name}: could not fetch feed ({e})")
            break
        # Feeds that ignore ?paged= return page 1 again: stop when nothing is new.
        fresh = [e for e in feed.entries if e.get("link") not in seen]
        if not fresh:
            break
        oldest = None
        for e in fresh:
            seen.add(e.get("link"))
            day = _published(e)
            oldest = day if oldest is None or (day and day < oldest) else oldest
            if day and day < since:
                continue
            items.append({
                "source_type": "news_rss",
                "source_name": name,
                "url": e.get("link", "").split("?")[0],
                "title": _clean(e.get("title")),
                "summary": _clean(e.get("summary"))[:1500],
                "published": day.isoformat() if day else "",
                "links": _links(e),
            })
        if oldest and oldest < since:
            break  # this page already reaches past the window
    return items


def fetch(since):
    items = []
    for name, url in config.RSS_FEEDS.items():
        got = fetch_feed(name, url, since)
        print(f"  {name}: {len(got)} items since {since}")
        items += got
    return items
