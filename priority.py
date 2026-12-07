"""Signal-first priority: firms with a fresh fund signal are prospected first.

A matched or new-account signal of type fund_launch, first_close, second_close or
new_vehicle marks the account as a signal priority (Accounts: signal_priority = yes,
signal_priority_since, priority_reason). A final close does not create one, and when
it is the firm's newest event it removes the priority (CLAUDE.md: final close =
remove from the target list). Excluded accounts never become priorities.

The "Signal Priority" tab is the working list Zaki prospects from FIRST: the same
columns and checkboxes as "Open Funds (Pre-Signals)" plus signal_type, signal_date and
source_link, newest signal first. It is rebuilt after every monitor run; the
prospected / prospected_on / notes cells are kept.

Run:  python priority.py --backfill [--dry-run]   (mark firms from Signals so far)
"""

import argparse
import datetime
import os

import sheet

TODAY = datetime.date.today().isoformat()
TAB = "Signal Priority"
OPEN_FUNDS_TAB = "Open Funds (Pre-Signals)"
PRIORITY_TRIGGERS = {"fund_launch", "first_close", "second_close", "new_vehicle"}
ACCOUNT_COLUMNS = ["signal_priority", "signal_priority_since", "priority_reason"]
TRIGGER_LABELS = {"fund_launch": "Fund launch", "first_close": "First close",
                  "second_close": "Second close", "new_vehicle": "New fund vehicle",
                  "final_close": "Final close"}

# Same layout as the Open Funds tab. Columns whose header cell holds a formula are
# filled by the Sheet from Accounts / People; code never writes into them.
HEADER = ["account_id", "firm_name", "website", "hq_country", "total_score", "fit_score",
          "status", "open_funds", "funds_closed", "last_closed_fund", "last_close_date",
          "people_in_sheet", "prospected", "prospected_on", "notes",
          "signal_type", "signal_date", "source_link"]
FORMULAS = {
    "total_score": '={"total_score";ARRAYFORMULA(IF(A2:A="","",IFERROR('
                   'VLOOKUP(A2:A,Accounts!A:H,8,0),"")))}',
    "fit_score": '={"fit_score";ARRAYFORMULA(IF(A2:A="","",IFERROR('
                 'VLOOKUP(A2:A,Accounts!A:I,9,0),"")))}',
    "status": '={"status";ARRAYFORMULA(IF(A2:A="","",IFERROR('
              'VLOOKUP(A2:A,Accounts!A:F,6,0),"")))}',
    "people_in_sheet": '={"people_in_sheet";ARRAYFORMULA(IF(A2:A="","",'
                       'COUNTIF(People!B:B,A2:A)))}',
}
# Blocks of plain columns written by code (A:D, H:K, M:R), between the formulas.
BLOCKS = [("A", "D", HEADER[0:4]), ("H", "K", HEADER[7:11]), ("M", "R", HEADER[12:18])]
# "Last monitor run: ..." sits right of the table (column T, row 1). Not above it: the
# header formulas and the Signal Roundup tab read the table from row 2, and the
# rebuild only clears A:R from row 2 down, so this cell survives every rebuild.
LAST_RUN_CELL = "T1"


def reason(signal):
    """'First close, Fund IV, 2 Dec 2026, Sifted'."""
    parts = [TRIGGER_LABELS.get(signal.get("trigger_type"), signal.get("trigger_type", ""))]
    number, fund = str(signal.get("fund_number") or ""), str(signal.get("fund_name") or "")
    if fund:
        parts.append(fund)  # "Passion Capital Growth I" says more than "Fund I"
    elif number:
        parts.append(f"Fund {number}")
    try:
        day = datetime.date.fromisoformat(str(signal.get("event_date"))[:10])
        parts.append(f"{day.day} {day:%b %Y}")
    except ValueError:
        pass
    # "Google Alerts (query...)" -> "Google Alerts"
    parts.append(str(signal.get("source_name", "")).split(" (")[0])
    return ", ".join(p for p in parts if p)


def mark(account, signal):
    """Update the account's priority for a signal it now has (call after the status
    update). Returns True if the account newly became a signal priority."""
    if account.get("status") == "excluded":
        return False
    trigger = signal.get("trigger_type")
    newest = str(signal.get("event_date")) >= str(account.get("latest_signal_date") or "")
    if trigger == "final_close":
        if account.get("signal_priority") == "yes" and newest:
            account["signal_priority"] = ""
            account["signal_priority_since"] = ""
            account["priority_reason"] = f"{reason(signal)} (priority removed)"
        return False
    if trigger not in PRIORITY_TRIGGERS:
        return False
    newly = account.get("signal_priority") != "yes"
    if newly:
        account["signal_priority"] = "yes"
        account["signal_priority_since"] = TODAY
    if newly or newest:
        account["priority_reason"] = reason(signal)
    return newly


# --- Sheet structure --------------------------------------------------------------

def ensure_account_columns():
    """Add the three priority columns to Accounts (once), with a yes dropdown."""
    ws = sheet.tab("Accounts")
    header = ws.row_values(1)
    missing = [c for c in ACCOUNT_COLUMNS if c not in header]
    if not missing:
        return False
    if ws.col_count < len(header) + len(missing):
        ws.add_cols(len(header) + len(missing) - ws.col_count)
    start = len(header) + 1
    ws.update(range_name=f"{sheet_col(start)}1:{sheet_col(start + len(missing) - 1)}1",
              values=[missing], value_input_option="RAW")
    col = (header + missing).index("signal_priority")
    sheet.spreadsheet().batch_update({"requests": [{"setDataValidation": {
        "range": {"sheetId": ws.id, "startRowIndex": 1, "endRowIndex": ws.row_count,
                  "startColumnIndex": col, "endColumnIndex": col + 1},
        "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": "yes"}]},
                 "strict": True, "showCustomUi": True}}}]})
    return True


def ensure_tab():
    """Create the Signal Priority tab (once): header with formulas, bold, frozen,
    checkboxes in prospected."""
    names = [w.title for w in sheet.spreadsheet().worksheets()]
    if TAB in names:
        return sheet.tab(TAB), False
    ws = sheet.spreadsheet().add_worksheet(TAB, rows=300, cols=len(HEADER),
                                           index=names.index(OPEN_FUNDS_TAB))
    ws.update(range_name="A1", values=[[FORMULAS.get(c, c) for c in HEADER]],
              value_input_option="USER_ENTERED")
    col = HEADER.index("prospected")
    sheet.spreadsheet().batch_update({"requests": [
        {"repeatCell": {"range": {"sheetId": ws.id, "startRowIndex": 0, "endRowIndex": 1},
                        "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
                        "fields": "userEnteredFormat.textFormat.bold"}},
        {"updateSheetProperties": {"properties": {"sheetId": ws.id,
                                                  "gridProperties": {"frozenRowCount": 1}},
                                   "fields": "gridProperties.frozenRowCount"}},
        {"setDataValidation": {
            "range": {"sheetId": ws.id, "startRowIndex": 1, "endRowIndex": ws.row_count,
                      "startColumnIndex": col, "endColumnIndex": col + 1},
            "rule": {"condition": {"type": "BOOLEAN"}}}},
    ]})
    return ws, True


def sheet_col(n):
    letters = ""
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


# --- The tab --------------------------------------------------------------------

def latest_priority_signals(signals):
    """{account_id: newest priority signal} from matched / new-account signals."""
    latest = {}
    for s in signals:
        if (s.get("match_status") in ("matched", "new_account")
                and s.get("trigger_type") in PRIORITY_TRIGGERS and s.get("account_id")):
            current = latest.get(s["account_id"])
            if current is None or str(s["event_date"]) > str(current["event_date"]):
                latest[s["account_id"]] = s
    return latest


def tab_rows(accounts, signals):
    """Rows for the tab, newest signal first. Keeps prospected / prospected_on / notes
    from the tab itself, or from the Open Funds tab for a firm prospected there."""
    tab_exists = TAB in [w.title for w in sheet.spreadsheet().worksheets()]
    _, current = sheet.read_tab(TAB) if tab_exists else (None, [])
    _, open_funds = sheet.read_tab(OPEN_FUNDS_TAB)
    state = {r["account_id"]: r for r in open_funds if r.get("prospected") is True}
    state.update({r["account_id"]: r for r in current})
    latest = latest_priority_signals(signals)
    rows = []
    for a in accounts:
        if a.get("signal_priority") != "yes" or a.get("status") == "excluded":
            continue
        s = latest.get(a["account_id"], {})
        kept = state.get(a["account_id"], {})
        rows.append({
            "account_id": a["account_id"], "firm_name": a["firm_name"],
            "website": a.get("website_domain", ""), "hq_country": a.get("hq_country", ""),
            "open_funds": a.get("open_funds", ""), "funds_closed": a.get("funds_closed", ""),
            "last_closed_fund": a.get("last_closed_fund_name", ""),
            "last_close_date": a.get("last_closed_fund_close_date", ""),
            "prospected": kept.get("prospected") is True,
            "prospected_on": kept.get("prospected_on", ""), "notes": kept.get("notes", ""),
            "signal_type": TRIGGER_LABELS.get(s.get("trigger_type"), ""),
            "signal_date": s.get("event_date", ""), "source_link": s.get("source_url", ""),
        })
    rows.sort(key=lambda r: (str(r["signal_date"]), r["firm_name"]), reverse=True)
    return rows


def refresh_tab(accounts, signals, dry_run=False):
    """Rebuild the tab's plain columns. Returns the rows."""
    rows = tab_rows(accounts, signals)
    if dry_run:
        return rows
    ws = sheet.tab(TAB)
    if ws.row_count < len(rows) + 1:
        ws.add_rows(len(rows) + 1 - ws.row_count)
    last = ws.row_count
    ws.batch_clear([f"{a}2:{b}{last}" for a, b, _ in BLOCKS])
    if rows:
        ws.batch_update([{"range": f"{a}2:{b}{len(rows) + 1}",
                          "values": [[r.get(c, "") for c in cols] for r in rows]}
                         for a, b, cols in BLOCKS], value_input_option="RAW")
    return rows


def write_last_run():
    """Stamp the tab with the time of the last full monitor run (UTC)."""
    run_no = os.environ.get("GITHUB_RUN_NUMBER")
    when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    text = f"Last monitor run: {when} " + (f"(run #{run_no})" if run_no else "(local run)")
    ws = sheet.tab(TAB)
    if ws.col_count < 20:
        ws.add_cols(20 - ws.col_count)
    ws.update(range_name=LAST_RUN_CELL, values=[[text]], value_input_option="RAW")
    return text


# --- Backfill ---------------------------------------------------------------------

def backfill(dry_run):
    """Mark firms from the signals written so far, oldest event first, so a later
    final close can still remove a priority."""
    if not dry_run:
        ensure_account_columns()
        ensure_tab()
    header, accounts = sheet.read_tab("Accounts")
    by_id = {a["account_id"]: a for a in accounts}
    _, signals = sheet.read_tab("Signals")
    marked = []
    for s in sorted(signals, key=lambda s: str(s.get("event_date"))):
        account = by_id.get(s.get("account_id"))
        if account is None or s.get("match_status") not in ("matched", "new_account"):
            continue
        if mark(account, s):
            marked.append(account)
    for a in marked:
        print(f"  {a['firm_name']:28} {a['priority_reason']}")
    skipped = {s["account_id"] for s in signals if s.get("trigger_type") in PRIORITY_TRIGGERS
               and by_id.get(s.get("account_id"), {}).get("status") == "excluded"}
    for acc_id in skipped:
        print(f"  (not a priority: {by_id[acc_id]['firm_name']} is excluded)")
    if dry_run:
        print(f"Dry run: {len(marked)} firms would be marked; nothing written.")
        return marked
    header = sheet.tab("Accounts").row_values(1)
    sheet.write_tab("Accounts", header, accounts)
    rows = refresh_tab(accounts, signals)
    print(f"{len(marked)} firms marked; Signal Priority tab has {len(rows)} rows.")
    return marked


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backfill", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.backfill:
        backfill(args.dry_run)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
