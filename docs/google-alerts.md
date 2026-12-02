# Google Alerts for the signal monitor

Google Alerts can deliver results as an RSS feed. The monitor reads every feed listed
in `config.GOOGLE_ALERTS_FEEDS`, unwraps Google's redirect links, and sends each item
through the same keyword filter and Haiku classifier as the news feeds
(`source_type = google_alert`).

## Recommended alerts (8)

Aimed at European VC fund launches and closes. Copy each query exactly (quotes and
brackets included).

| # | Query | Why |
|---|-------|-----|
| 1 | `"first close" ("venture capital" OR "VC fund")` | First closes: the strongest raising signal |
| 2 | `"final close" ("venture capital" OR "VC fund") (Europe OR UK OR Nordic OR Germany OR France)` | Final closes, so finished raises drop off the target list |
| 3 | `("Fund II" OR "Fund III" OR "Fund IV") "venture capital" (launches OR closes OR raises)` | Numbered follow-on funds (the ICP's sweet spot) |
| 4 | `("debut fund" OR "maiden fund" OR "first fund") (VC OR "venture capital") Europe` | Emerging managers raising Fund I |
| 5 | `"new fund" ("seed fund" OR "early-stage") (London OR Berlin OR Paris OR Stockholm OR Amsterdam OR Copenhagen OR Madrid OR Milan)` | City-level fund news the big outlets miss |
| 6 | `("EIF" OR "European Investment Fund") (commits OR backs OR invests) "venture capital fund"` | EIF commitments reported by the managers themselves |
| 7 | `site:british-business-bank.co.uk (fund OR "Venture Link")` | Watches BBB's own site, including Venture Link, which blocks our scripts but not Google |
| 8 | `("anchor investor" OR "cornerstone investor") ("venture capital fund" OR "VC fund") Europe` | Anchor LP news, a calendar hook for T1 messages |

Alerts 7 and 8 are the most likely to be quiet; drop any alert that is still empty
after a month.

**Stand-in for EU-Startups.** On 2 Dec 2026 EU-Startups put its site and RSS feed
behind a Cloudflare bot check, so `sources/rss.py` gets "403 Forbidden" for it. While
that lasts, add a ninth alert: `site:eu-startups.com fund (close OR closes OR launches)`.

## Setting up each alert (exact clicks)

You must be signed in to a Google account, or the RSS option does not appear.

1. Go to <https://www.google.com/alerts>.
2. Paste the query into the box at the top ("Create an alert about...").
3. Click **Show options** (under the box).
4. Set the options:
   * **How often**: As-it-happens
   * **Sources**: Automatic
   * **Language**: English
   * **Region**: Any region
   * **How many**: All results
   * **Deliver to**: RSS feed
5. Click **Create Alert**.
6. In the "My alerts" list, find the alert and click its **RSS icon** (the orange
   symbol on the right). A page of XML opens: copy that page's address from the
   browser bar. It looks like
   `https://www.google.com/alerts/feeds/<numbers>/<numbers>`.
7. Repeat for each query.

To edit an alert later, click the **pencil icon** next to it in "My alerts".

## Adding the feeds to the monitor

Paste each feed address into `config.py`:

```python
GOOGLE_ALERTS_FEEDS = [
    "https://www.google.com/alerts/feeds/.../...",
    "https://www.google.com/alerts/feeds/.../...",
]
```

Then check with a dry run: `python monitor.py --dry-run --sources google_alerts`.
The feed addresses are not secret, but they are personal to your Google account.
