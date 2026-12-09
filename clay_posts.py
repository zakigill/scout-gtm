"""Recent LinkedIn posts, fetched from Clay only when Zaki clicks "Fetch posts".

Flow (setup in docs/clay-posts.md):
1. request(person) POSTs {person_id, linkedin_url, ...} to a Clay table's webhook
   (CLAY_POSTS_WEBHOOK_URL in .env). Clay credits are spent only for that person.
2. The Clay table finds the person's recent posts and adds a row to the
   "LinkedIn Posts" tab: person_id, linkedin_url, fetched_at, posts_raw.
3. latest(person_id) reads the newest row for that person and turns posts_raw into
   [{date, text, url, is_repost}], newest first. Rows are never deleted, so posts
   fetched once stay available without spending credits again.
"""

import json
import os
from datetime import datetime

import requests
from dotenv import load_dotenv

import config
import sheet

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

TAB = config.LINKEDIN_POSTS_TAB


def configured():
    return bool(os.environ.get("CLAY_POSTS_WEBHOOK_URL"))


def request(person):
    """Ask Clay for this person's posts. Raises with a short reason on failure."""
    url = os.environ.get("CLAY_POSTS_WEBHOOK_URL")
    if not url:
        raise RuntimeError("CLAY_POSTS_WEBHOOK_URL is not set in .env (docs/clay-posts.md)")
    if not str(person.get("linkedin_url", "")).strip():
        raise RuntimeError("No LinkedIn URL for this person yet")
    headers = {}
    if os.environ.get("CLAY_WEBHOOK_TOKEN"):
        headers["x-clay-webhook-auth"] = os.environ["CLAY_WEBHOOK_TOKEN"]
    body = {"person_id": person["person_id"], "linkedin_url": person["linkedin_url"],
            "full_name": person.get("full_name", ""), "firm_name": person.get("firm_name", ""),
            "requested_at": datetime.now().isoformat(timespec="seconds")}
    r = requests.post(url, json=body, headers=headers, timeout=20)
    if r.status_code >= 300:
        # The webhook URL is a secret: report the status only.
        raise RuntimeError(f"Clay webhook answered HTTP {r.status_code}")


def all_posts():
    """{person_id: newest posts list} for everyone in the tab ({} if no tab yet)."""
    if TAB not in [w.title for w in sheet.spreadsheet().worksheets()]:
        return {}
    _, rows = sheet.read_tab(TAB)
    newest = {}
    for r in sorted(rows, key=lambda r: str(r.get("fetched_at", ""))):
        if str(r.get("person_id", "")).strip():
            newest[str(r["person_id"]).strip()] = parse(r.get("posts_raw", ""))
    return newest


def latest(person_id):
    return all_posts().get(str(person_id))


# Field names differ between Clay's post providers; the first one present wins.
TEXT_KEYS = ("text", "post_text", "commentary", "content", "body", "description")
DATE_KEYS = ("date", "posted_at", "postedAt", "posted_date", "published_at", "time")
URL_KEYS = ("url", "post_url", "postUrl", "link", "share_url")


def _first(d, keys):
    for k in keys:
        if d.get(k):
            return str(d[k])
    return ""


def parse(raw):
    """posts_raw (JSON from Clay, or plain text) -> [{date, text, url, is_repost}]."""
    raw = str(raw or "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return [{"date": "", "text": raw[:3000], "url": "", "is_repost": False}]
    if isinstance(data, dict):  # e.g. {"posts": [...]}
        data = next((v for v in data.values() if isinstance(v, list)), [data])
    posts = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            posts.append({"date": "", "text": str(item), "url": "", "is_repost": False})
            continue
        text = _first(item, TEXT_KEYS)
        if not text:
            continue
        repost = any(str(item.get(k, "")).lower() in ("true", "1", "repost")
                     for k in ("is_repost", "isRepost", "reposted", "type"))
        posts.append({"date": _first(item, DATE_KEYS)[:10], "text": text,
                      "url": _first(item, URL_KEYS), "is_repost": repost})
    return sorted(posts, key=lambda p: p["date"], reverse=True)


def ensure_tab():
    """Create the LinkedIn Posts tab with its header (only after Zaki has agreed)."""
    if TAB in [w.title for w in sheet.spreadsheet().worksheets()]:
        return False
    ws = sheet.spreadsheet().add_worksheet(TAB, rows=200,
                                           cols=len(config.LINKEDIN_POSTS_HEADER))
    ws.update([config.LINKEDIN_POSTS_HEADER], "A1", value_input_option="RAW")
    ws.format("1:1", {"textFormat": {"bold": True}})
    ws.freeze(rows=1)
    return True
