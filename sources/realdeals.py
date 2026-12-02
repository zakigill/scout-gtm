"""Real Deals "Venture Views" column (VC fund launches and manager interviews).

Real Deals is mostly private equity, so only this VC column is read. The site has no
RSS feed, so the category page is parsed instead. Articles may be paywalled: the
headline and the listing excerpt are all we use.
"""

import datetime
import html
import re

import config
from sources import get


def _text(fragment):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def fetch(since):
    page = get(config.REALDEALS_VENTURE_VIEWS).text
    items = []
    # Each listed article sits in its own "article__wrapper" block with a date
    # (article__listing__meta), headline (article__listing__header) and excerpt.
    for block in page.split('class="article__wrapper"')[1:]:
        head = re.search(r'article__listing__header"><a href="([^"]+)">(.*?)</a>', block, re.S)
        if not head:
            continue
        meta = re.search(r'article__listing__meta">\s*([^<]+)', block)
        excerpt = re.search(r'article__listing__excerpt">(.*?)</p>', block, re.S)
        try:
            day = datetime.datetime.strptime(meta.group(1).strip(), "%d %B %Y").date()
        except (AttributeError, ValueError):
            day = None
        if day and day < since:
            continue
        items.append({
            "source_type": "news_rss",
            "source_name": "Real Deals",
            "url": head.group(1),
            "title": _text(head.group(2)),
            "summary": _text(excerpt.group(1)) if excerpt else "",
            "published": day.isoformat() if day else "",
            "links": [],
        })
    print(f"  Real Deals Venture Views: {len(items)} items since {since}")
    return items
