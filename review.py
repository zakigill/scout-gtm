"""The Review tab: items a script was not sure about, waiting for Zaki's decision.

Scripts add items with add_items() and read decisions with decisions(). An item is
identified by review_id, a hash of its type, firm and possible match, so re-running
a script never adds the same question twice. When a script applies a decision it
stamps decided_at, which also shows the decision has been acted on.
"""

import datetime
import hashlib

import gspread

import sheet

TAB = "Review"
HEADER = ["review_id", "created", "type", "firm_name", "account_id", "possible_match",
          "reason", "source_link", "decision", "decided_at"]
DECISIONS = ["approve as new firm", "same as possible match", "not a VC", "ignore",
             "exclude", "keep"]

# type values
EXCLUSION_MATCH = "exclusion_match"  # account may be a customer / pipeline firm
FIRM_MATCH = "firm_match"            # a listed firm may already be in Accounts
PUBLIC_FUND = "public_fund"          # account may be a public / government fund (exclude / keep)


def review_id(item_type, firm_name, possible_match):
    key = f"{item_type}|{firm_name}|{possible_match}".lower()
    return "rv_" + hashlib.sha1(key.encode()).hexdigest()[:8]


def ensure_tab():
    """Create the Review tab with its header and decision dropdown, if missing."""
    ss = sheet.spreadsheet()
    try:
        ws = ss.worksheet(TAB)
        # Re-apply the dropdown so new DECISIONS values reach an existing tab.
        ss.batch_update({"requests": [_decision_dropdown(ws)]})
        return ws
    except gspread.WorksheetNotFound:
        pass
    ws = ss.add_worksheet(title=TAB, rows=1000, cols=len(HEADER))
    ws.update([HEADER], "A1")
    ss.batch_update({"requests": [
        _decision_dropdown(ws),
        {"repeatCell": {
            "range": {"sheetId": ws.id, "startRowIndex": 0, "endRowIndex": 1},
            "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
            "fields": "userEnteredFormat.textFormat.bold"}},
        {"updateSheetProperties": {
            "properties": {"sheetId": ws.id, "gridProperties": {"frozenRowCount": 1}},
            "fields": "gridProperties.frozenRowCount"}},
    ]})
    print("Created the Review tab.")
    return ws


def _decision_dropdown(ws):
    col = HEADER.index("decision")
    return {"setDataValidation": {
        "range": {"sheetId": ws.id, "startRowIndex": 1, "endRowIndex": ws.row_count,
                  "startColumnIndex": col, "endColumnIndex": col + 1},
        "rule": {"condition": {"type": "ONE_OF_LIST",
                               "values": [{"userEnteredValue": d} for d in DECISIONS]},
                 "strict": True, "showCustomUi": True}}}


def items():
    _, rows = sheet.read_tab(TAB)
    return rows


def decisions(item_type):
    """{review_id: row} for items of this type that have a decision."""
    return {r["review_id"]: r for r in items()
            if r["type"] == item_type and r.get("decision")}


def add_items(new_items, dry_run=False):
    """Append items not already in the tab. Each item is a dict with HEADER keys."""
    existing = {r["review_id"] for r in items()}
    today = datetime.date.today().isoformat()
    rows = []
    for it in new_items:
        it = dict(it)
        it["review_id"] = review_id(it["type"], it["firm_name"], it["possible_match"])
        if it["review_id"] in existing:
            continue
        existing.add(it["review_id"])
        it.setdefault("created", today)
        rows.append([it.get(c, "") for c in HEADER])
    if rows and not dry_run:
        sheet.tab(TAB).append_rows(rows, value_input_option="RAW",
                                   table_range="A1")
    return len(rows)


def mark_applied(review_ids, dry_run=False):
    """Stamp decided_at on decided items that do not have it yet."""
    if dry_run or not review_ids:
        return
    ws = sheet.tab(TAB)
    values = ws.get_all_values()
    col = HEADER.index("decided_at") + 1
    today = datetime.date.today().isoformat()
    cells = [gspread.Cell(i + 1, col, today) for i, row in enumerate(values)
             if i > 0 and row and row[0] in review_ids
             and (len(row) < col or not row[col - 1])]
    if cells:
        ws.update_cells(cells, value_input_option="RAW")
