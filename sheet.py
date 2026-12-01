"""All reads and writes to the Google Sheet "scout-gtm".

Tabs are always opened by name (never by position). Row 1 is the header.
"""

import os
import warnings

# google-auth warns about Python 3.9 on every import; it is noise for this project.
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", message=".*OpenSSL.*")

import gspread  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

_spreadsheet = None


def spreadsheet():
    """Open the spreadsheet once and reuse the connection."""
    global _spreadsheet
    if _spreadsheet is None:
        gc = gspread.service_account(filename=os.environ["GOOGLE_APPLICATION_CREDENTIALS"])
        _spreadsheet = gc.open_by_key(os.environ["GOOGLE_SHEET_ID"])
    return _spreadsheet


def tab(name):
    return spreadsheet().worksheet(name)


def read_tab(name):
    """Return (header, rows) where rows is a list of dicts.

    Values come back unformatted (numbers as numbers), so comparing them with
    what we are about to write is reliable. Rows that are blank apart from a
    FALSE checkbox are skipped.
    """
    values = tab(name).get_all_values(value_render_option="UNFORMATTED_VALUE")
    if not values:
        return [], []
    header = [str(h) for h in values[0]]
    rows = []
    for raw in values[1:]:
        raw = list(raw) + [""] * (len(header) - len(raw))
        if all(v in ("", False, "FALSE") for v in raw):
            continue
        rows.append(dict(zip(header, raw)))
    return header, rows


def write_tab(name, header, rows):
    """Overwrite the data area (row 2 down) of a tab with rows (list of dicts).

    The header row is never touched, so dropdowns and formatting on it stay.
    RAW input keeps ISO date text as text instead of Sheets turning it into dates.
    """
    ws = tab(name)
    needed = len(rows) + 1
    if ws.row_count < needed:
        ws.add_rows(needed - ws.row_count)
    data = [[row.get(col, "") for col in header] for row in rows]
    if data:
        ws.update(data, "A2", value_input_option="RAW")
    # Clear any leftover rows below the new data (only if the table shrank).
    if ws.row_count > needed:
        last_col = gspread.utils.rowcol_to_a1(1, len(header)).rstrip("1")
        ws.batch_clear([f"A{needed + 1}:{last_col}{ws.row_count}"])
