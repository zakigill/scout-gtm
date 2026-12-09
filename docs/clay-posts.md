# LinkedIn posts from Clay (for T1 hooks)

When you click **Accepted** on someone in the app's Waiting list, the app asks Clay for
their recent posts, so they are ready when the person appears under Send T1. Clay
credits are spent only on people who have accepted, never in bulk. The T1 card's
**Fetch posts again** button is a manual retry. The posts come back into the
**LinkedIn Posts** tab of the "scout-gtm" Sheet and show on the card; the next
**Suggest T1** uses them for the first line.

```
app button  --POST person-->  Clay table (webhook)  --posts enrichment-->
            Google Sheets "Add row"  -->  LinkedIn Posts tab  -->  app ("Check for new posts")
```

## LinkedIn Posts tab

| Column | Filled by | What goes in it |
|--------|-----------|-----------------|
| person_id | Clay (from the webhook) | Passed through unchanged: it links the posts to the People row |
| linkedin_url | Clay (from the webhook) | The profile the posts came from |
| fetched_at | Clay | When the row was added (ISO format if possible) |
| posts_raw | Clay | The posts enrichment's output: a JSON list of posts (text, date, url, repost flag) or plain text |

Rows are never deleted: once fetched, a person's posts stay available for free.

## Setting up the Clay table (once)

Clay's labels may differ slightly; the steps are the same.

1. **New table, webhook source.** In Clay create a table "Scout posts lookup" and
   choose **Import / Webhook** as its source. Clay shows a webhook URL (and, if you
   turn it on, an auth token).
2. **Put the URL in `.env`** (never in code or chat):
   `CLAY_POSTS_WEBHOOK_URL=...` and, if you use one, `CLAY_WEBHOOK_TOKEN=...`.
   Restart the app afterwards:
   `launchctl kickstart -k gui/$(id -u)/com.scout.outreach-app`
3. **Send one test row** by clicking **Fetch posts again** on any T1 card (or **Accepted** on someone in Waiting). The
   table gets the columns `person_id`, `linkedin_url`, `full_name`, `firm_name`,
   `requested_at`.
4. **Add the posts enrichment.** Add an enrichment on `linkedin_url` that returns the
   person's recent LinkedIn posts (search "LinkedIn posts" in Clay's enrichments).
   Ask for the last 5 to 10 posts. Set it to auto-run on new rows.
5. **Add the Google Sheets action.** New column, integration **Google Sheets**, action
   **Add row**, spreadsheet **scout-gtm**, sheet **LinkedIn Posts**. Map:
   `person_id` -> person_id, `linkedin_url` -> linkedin_url, `fetched_at` -> the
   row's created time, `posts_raw` -> the posts enrichment's output (the whole list;
   if Clay only offers single fields, add a formula column that turns the list into
   JSON text and map that). Run it only when the posts column is filled, auto-run on.
6. **Test:** click **Fetch posts again**, wait a minute, click **Check for new
   posts**. The posts appear on the card.
