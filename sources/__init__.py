"""Signal sources for monitor.py. Each module has fetch(since) -> list of items.

An item is a dict:
  source_type  one of the Sheet's source_type values (news_rss, companies_house, ...)
  source_name  e.g. "Sifted", "Companies House"
  url          link to the story or record (used to dedupe against Signals.source_url)
  title        headline, or the company name for registry records
  summary      standfirst / description text (may be "")
  published    ISO date the story or record appeared
  links        outbound links found in the item (used for the website check)
"""

import requests

USER_AGENT = "Mozilla/5.0 (compatible; scout-gtm monitor)"


def get(url, **kwargs):
    kwargs.setdefault("timeout", 30)
    headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    r = requests.get(url, headers=headers, **kwargs)
    r.raise_for_status()
    return r
