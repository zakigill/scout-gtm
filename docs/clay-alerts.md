# Clay alerts into the signal monitor

Clay pushes each new alert as a row into the **Clay Inbox** tab of the "scout-gtm"
Sheet. On each run the monitor reads the rows where `processed` is blank, classifies
them with Haiku like any news item (`source_type = clay_alert`), writes a signal when
there is one, and then fills in `processed = yes`, `processed_at` and `signal_id`.
Rows are never deleted, so the tab doubles as a log of every alert.

Clay alerts skip the monitor's keyword filter (you have already chosen them in Clay),
but they still go through Haiku, the matching rules and the Review tab like
everything else.

## Clay Inbox columns

| Column | Filled by | What goes in it |
|--------|-----------|-----------------|
| received_at | Clay | When the alert arrived, ISO format if possible (2026-12-02 or 2026-12-02T09:15) |
| firm_name | Clay | The VC firm the alert is about |
| website | Clay | The firm's website or domain (helps matching and the website check) |
| headline | Clay | The alert's title or news headline |
| url | Clay | Link to the article, post or page (used to avoid duplicates) |
| alert_type | Clay | Short label, e.g. `news`, `funding`, `job_change`, `web_change`, `venture_link` |
| raw_text | Clay | Snippet, description or body text of the alert |
| processed | monitor | Leave empty. The monitor writes `yes` |
| processed_at | monitor | Leave empty |
| signal_id | monitor | Leave empty. Filled if a signal was written |

A row needs at least a `headline` or `raw_text`, otherwise it is skipped. If `url` is
empty the monitor makes a stable stand-in ID, so the row is still only read once.

## Setting up the push in Clay

Clay's labels may differ slightly from these; the steps are the same.

1. **Give Clay access to the Sheet.** The Google account you connect in Clay needs
   edit access to "scout-gtm" (Share the Sheet with that account if it is not yours).
2. **Open the Clay table** that receives your alerts (the one already running for
   fund news / signals).
3. **Add the action.** Add a new column, choose an integration / action, search for
   **Google Sheets**, and pick the **Add row** action.
4. **Connect and choose the target.** Connect your Google account, choose the
   spreadsheet **scout-gtm** and the sheet (tab) **Clay Inbox**.
5. **Map the columns** (Clay column on the right, as named in your table):

   | Clay Inbox column | Clay table column |
   |-------------------|-------------------|
   | received_at | the row's created / received date |
   | firm_name | company name |
   | website | company domain or website |
   | headline | alert title or news headline |
   | url | article / source URL |
   | alert_type | a fixed text per table, e.g. `news` (or the alert's own type column) |
   | raw_text | description / snippet / summary |
   | processed, processed_at, signal_id | leave unmapped |

6. **Run condition.** Set the action to run only when `headline` (or `raw_text`) is
   not empty, so half-filled rows are not pushed.
7. **Turn on auto-run** for the column so every new alert row is pushed as it lands.
   Test with one row first: it should appear at the bottom of Clay Inbox.
8. **Check from the monitor side:** `python monitor.py --dry-run --sources clay_inbox`
   shows how the row would be classified without changing anything.

## Optional: watching BBB Venture Link through Clay

The British Business Bank's Venture Link pages (the funds BBB has committed to)
block our scripts, but a browser-based scraper can read them. If your Clay plan
includes a website scraping enrichment, a small table that scrapes the Venture Link
fund list on a schedule and pushes **new** fund rows here with
`alert_type = venture_link` would give the monitor one signal per new BBB-backed
fund. Put the fund name and manager in `headline`, e.g.
"British Business Bank commits to Acme Ventures Fund II".
