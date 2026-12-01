import os
import datetime
import requests
import gspread
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()  # reads .env on your laptop; does nothing on GitHub


def test_companies_house():
    r = requests.get(
        "https://api.company-information.service.gov.uk/search/companies",
        params={"q": "ventures fund LP", "items_per_page": 3},
        auth=(os.environ["COMPANIES_HOUSE_API_KEY"], ""),
        timeout=30,
    )
    r.raise_for_status()
    names = [c["title"] for c in r.json().get("items", [])]
    print("Companies House OK:", names)
    return names


def test_claude():
    client = Anthropic()
    msg = client.messages.create(
        model="claude-haiku-5-5",
        max_tokens=20,
        messages=[{"role": "user", "content": "Reply with just: connection OK"}],
    )
    text = msg.content[0].text
    print("Claude OK:", text)
    return text


def test_sheet(ch_names, claude_reply):
    gc = gspread.service_account(filename=os.environ["GOOGLE_APPLICATION_CREDENTIALS"])
    sheet = gc.open_by_key(os.environ["GOOGLE_SHEET_ID"]).sheet1
    sheet.append_row([
        datetime.datetime.now().isoformat(timespec="seconds"),
        "test run",
        ", ".join(ch_names),
        claude_reply,
    ])
    print("Google Sheet OK: row added")


if __name__ == "__main__":
    names = test_companies_house()
    reply = test_claude()
    test_sheet(names, reply)
    print("All three connections working.")