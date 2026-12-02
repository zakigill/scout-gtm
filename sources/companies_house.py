"""Companies House: newly registered UK limited partnerships with fund-like names.

Most UK VC funds are limited partnerships, so a new "Acme Ventures III LP" is often
the first public trace of a new fund. The name is all we get; Haiku judges it.
"""

import datetime
import os
import re

import config
from sources import get

SEARCH_URL = "https://api.company-information.service.gov.uk/advanced-search/companies"
PUBLIC_URL = "https://find-and-update.company-information.service.gov.uk/company/"


def looks_like_fund(name):
    return any(re.search(p, name, re.IGNORECASE)
               for p in config.COMPANIES_HOUSE_FUND_NAME_PATTERNS)


def fetch(since):
    today = datetime.date.today()
    r = get(SEARCH_URL, auth=(os.environ["COMPANIES_HOUSE_API_KEY"], ""), timeout=60,
            params={"company_type": "limited-partnership",
                    "incorporated_from": since.isoformat(),
                    "incorporated_to": today.isoformat(), "size": 5000})
    records = r.json().get("items", [])
    items = []
    for c in records:
        name = c.get("company_name", "")
        if not looks_like_fund(name):
            continue
        office = c.get("registered_office_address", {})
        place = ", ".join(v for v in [office.get("locality"), office.get("country")] if v)
        subtype = (c.get("company_subtype") or "limited partnership").replace("-", " ")
        items.append({
            "source_type": "companies_house",
            "source_name": "Companies House",
            "url": PUBLIC_URL + c["company_number"],
            "title": name,
            "summary": f"New UK {subtype} registered on {c.get('date_of_creation')}"
                       f" ({place}). Company number {c['company_number']}.",
            "published": c.get("date_of_creation", ""),
            "links": [],
        })
    print(f"  Companies House: {len(records)} new limited partnerships, "
          f"{len(items)} with fund-like names")
    return items
