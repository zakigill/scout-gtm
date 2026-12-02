"""Clay alerts, pushed by a Clay table into the Sheet tab "Clay Inbox".

Clay adds one row per alert (docs/clay-alerts.md). Rows with a blank "processed" are
read as news items and go through Haiku like any other news. After a real run each
row gets processed = yes, processed_at and, if a signal was written, its signal_id.
Rows are never deleted.
"""

import datetime
import hashlib

import gspread

import config
import sheet


def ensure_tab():
    """Create the Clay Inbox tab with its header, if missing."""
    ss = sheet.spreadsheet()
    try:
        return ss.worksheet(config.CLAY_INBOX_TAB)
    except gspread.WorksheetNotFound:
        pass
    ws = ss.add_worksheet(title=config.CLAY_INBOX_TAB, rows=1000,
                          cols=len(config.CLAY_INBOX_HEADER))
    ws.update([config.CLAY_INBOX_HEADER], "A1")
    ss.batch_update({"requests": [
        {"repeatCell": {
            "range": {"sheetId": ws.id, "startRowIndex": 0, "endRowIndex": 1},
            "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
            "fields": "userEnteredFormat.textFormat.bold"}},
        {"updateSheetProperties": {
            "properties": {"sheetId": ws.id, "gridProperties": {"frozenRowCount": 1}},
            "fields": "gridProperties.frozenRowCount"}},
    ]})
    print(f"Created the {config.CLAY_INBOX_TAB} tab.")
    return ws


def _url(row, row_number):
    """Signals dedupe on source_url; an alert without a link gets a stable stand-in."""
    if str(row.get("url", "")).startswith("http"):
        return row["url"]
    key = f"{row.get('received_at')}|{row.get('firm_name')}|{row.get('headline')}"
    return "clay-inbox:" + hashlib.sha1(key.encode()).hexdigest()[:10]


def fetch(since):
    """All unprocessed rows, whatever their date: Clay alerts are never too old to read."""
    values = sheet.tab(config.CLAY_INBOX_TAB).get_all_values()
    header = values[0] if values else config.CLAY_INBOX_HEADER
    items = []
    for n, raw in enumerate(values[1:], start=2):  # n = row number in the Sheet
        row = dict(zip(header, raw + [""] * (len(header) - len(raw))))
        if row.get("processed") or not (row.get("headline") or row.get("raw_text")):
            continue
        title = row.get("headline") or f"Clay alert: {row.get('firm_name', '')}"
        context = f"Firm: {row['firm_name']}. " if row.get("firm_name") else ""
        items.append({
            "source_type": "clay_alert",
            "source_name": f"Clay ({row.get('alert_type') or 'alert'})",
            "url": _url(row, n),
            "title": title,
            "summary": (context + row.get("raw_text", ""))[:1500],
            "published": str(row.get("received_at", ""))[:10],
            "links": [row["website"]] if row.get("website") else [],
            "clay_row": n,
        })
    print(f"  Clay Inbox: {len(items)} unprocessed rows")
    return items


def mark_processed(rows):
    """rows: {row number: signal_id or ''}. Sets processed, processed_at, signal_id."""
    if not rows:
        return
    ws = sheet.tab(config.CLAY_INBOX_TAB)
    col = {name: i + 1 for i, name in enumerate(config.CLAY_INBOX_HEADER)}
    now = datetime.datetime.now().isoformat(timespec="seconds")
    cells = []
    for row, signal_id in rows.items():
        cells += [gspread.Cell(row, col["processed"], "yes"),
                  gspread.Cell(row, col["processed_at"], now),
                  gspread.Cell(row, col["signal_id"], signal_id)]
    ws.update_cells(cells, value_input_option="RAW")
