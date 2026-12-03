"""SEC EDGAR Form D: new US private-placement notices filed by venture capital funds.

European VCs that take US LPs often file a Form D for their fund (Balderton files
through Luxembourg vehicles, for example). Structured data, so no Haiku: each filing
becomes a ready-made result.

* EDGAR daily form index for each day of the window; keep forms D and D/A.
* Read each filing's primary_doc.xml; keep industryGroup "Pooled Investment Fund"
  with investmentFundType in config.SEC_FUND_TYPES ("Venture Capital Fund").
* New D -> trigger new_vehicle. D/A (amendment) -> trigger other, with the total
  amount sold so far recorded.
* Only filings with a European link count: the fund or one of its related persons
  (GP, directors) has an address in a target country. Everything else, mostly US VCs,
  is only counted for the US expansion. Name matching alone is not enough: in the
  first 14-day test a US "Mission" fund matched the Spanish firm Mission, and short
  vehicle names ("TA", "AP") came close to dozens of accounts.

SEC asks every client to identify itself (env SEC_USER_AGENT, with a contact email)
and to stay under 10 requests a second.
"""

import datetime
import html
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

import config

ARCHIVES = "https://www.sec.gov/Archives/edgar"
ROW = re.compile(r"^(D|D/A)\s+(.+?)\s+(\d+)\s+(\d{8})\s+(\S+)\s*$")
# Words that start the fund-specific part of a vehicle name; the manager's name is
# what comes before ("Khosla Ventures Opportunity IV" -> "Khosla Ventures").
FUND_WORDS = re.compile(
    r"\b(fund|funds|growth|opportunit\w*|seed|select|co-?invest\w*|feeder|parallel|"
    r"annex|gp|general partner|series|spv|[ivx]+|\d+[a-z]?)\b", re.IGNORECASE)


def _session():
    agent = os.environ.get("SEC_USER_AGENT", "").strip().strip('"')
    if not agent:
        raise RuntimeError("SEC_USER_AGENT is not set (see .env.example)")
    s = requests.Session()
    s.headers.update({"User-Agent": agent, "Accept-Encoding": "gzip, deflate"})
    return s


class _Spacing:
    """Keeps requests at least SEC_REQUEST_PAUSE_S apart across all threads, so
    reading several filings at once never goes over SEC's limit."""

    def __init__(self, gap):
        self.gap = gap
        self.lock = threading.Lock()
        self.next_slot = 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            slot = max(now, self.next_slot)
            self.next_slot = slot + self.gap
        time.sleep(max(0.0, slot - now))


_spacing = _Spacing(config.SEC_REQUEST_PAUSE_S)
_local = threading.local()  # one requests session per thread (sessions are not shared)


def _get(url):
    if not hasattr(_local, "session"):
        _local.session = _session()
    _spacing.wait()
    r = _local.session.get(url, timeout=30)
    r.raise_for_status()
    return r.text


def manager_name(vehicle):
    """'Balderton Capital IX Z, S.L.P.' -> 'Balderton Capital'."""
    name = vehicle.split(",")[0]
    name = re.sub(r"\(.*?\)", " ", name)
    m = FUND_WORDS.search(name)
    if m and m.start() > 0:
        name = name[:m.start()]
    name = re.sub(r"\b(l\.?p\.?|llc|ltd|s\.?l\.?p\.?|scsp|sca)\b\.?", " ", name, flags=re.I)
    return " ".join(name.split()).strip(" -&").title() if name.strip() else ""


def _tags(xml, tag):
    return [html.unescape(v.strip()) for v in re.findall(rf"<{tag}>(.*?)</{tag}>", xml, re.S)]


def _money_m(value):
    try:
        return round(float(value) / 1_000_000, 2)
    except (TypeError, ValueError):
        return None  # "Indefinite" or blank: never guessed


def parse_filing(xml, form, filed, url):
    """Return an item for a VC fund filing, or None for anything else."""
    if "Pooled Investment Fund" not in _tags(xml, "industryGroupType"):
        return None
    fund_type = (_tags(xml, "investmentFundType") or [""])[0]
    if fund_type not in config.SEC_FUND_TYPES:
        return None
    issuer = (_tags(xml, "entityName") or [""])[0]
    countries = _tags(xml, "stateOrCountryDescription")  # issuer first, then people
    country = countries[0] if countries else ""
    european = sorted({c.title() for c in countries
                       if c.upper() in config.SEC_TARGET_COUNTRIES})
    # Entity names among the related persons (firstName "N/A" / "-"): usually the GP.
    gp_names = [last for first, last in re.findall(
        r"<firstName>(.*?)</firstName>\s*(?:<middleName>.*?</middleName>\s*)?"
        r"<lastName>(.*?)</lastName>", xml, re.S)
        if first.strip().upper() in ("N/A", "NA", "-", "")]
    candidates = []
    for name in [issuer] + gp_names:
        m = manager_name(html.unescape(name))
        if m and m not in candidates:
            candidates.append(m)
    sold = _money_m((_tags(xml, "totalAmountSold") or [""])[0])
    target = _money_m((_tags(xml, "totalOfferingAmount") or [""])[0])
    amendment = form == "D/A"
    numbers = re.findall(r"\b([IVX]+|\d+)\b", issuer.split(",")[0])
    if amendment:
        summary = (f"Form D amendment for {issuer} ({country}): total amount sold "
                   f"{'$' + format(sold, ',') + 'm' if sold is not None else 'not stated'}"
                   f"{', offering ' + ('$' + format(target, ',') + 'm') if target else ''}.")
    else:
        summary = (f"New Form D for venture capital fund {issuer} ({country})"
                   f"{', offering $' + format(target, ',') + 'm' if target else ''}.")
    day = datetime.datetime.strptime(filed, "%Y%m%d").date()
    return {
        "source_type": "sec_form_d",
        "source_name": "SEC Form D",
        "url": url,
        "title": issuer,
        "summary": summary,
        "published": day.isoformat(),
        "links": [],
        "firm_candidates": candidates,
        "country": country,
        "in_target_country": country.upper() in config.SEC_TARGET_COUNTRIES,
        "european_link": european,  # target countries in any address on the filing
        "us_address": _is_us_state(country),
        # Ready-made classification: no Haiku for structured filings.
        "result": {
            "category": "vc_fund_event",
            "trigger_type": "other" if amendment else "new_vehicle",
            "firm_name": candidates[0] if candidates else "",
            "fund_name": issuer.split(",")[0],
            "fund_number": numbers[-1] if numbers else "",
            "amount_m": sold, "target_m": target, "currency": "USD",
            "firm_country": country.title(), "evidence": "", "summary": summary,
            "check": "",
        },
    }


US_STATES = {
    "ALABAMA", "ALASKA", "ARIZONA", "ARKANSAS", "CALIFORNIA", "COLORADO", "CONNECTICUT",
    "DELAWARE", "DISTRICT OF COLUMBIA", "FLORIDA", "GEORGIA", "HAWAII", "IDAHO", "ILLINOIS",
    "INDIANA", "IOWA", "KANSAS", "KENTUCKY", "LOUISIANA", "MAINE", "MARYLAND",
    "MASSACHUSETTS", "MICHIGAN", "MINNESOTA", "MISSISSIPPI", "MISSOURI", "MONTANA",
    "NEBRASKA", "NEVADA", "NEW HAMPSHIRE", "NEW JERSEY", "NEW MEXICO", "NEW YORK",
    "NORTH CAROLINA", "NORTH DAKOTA", "OHIO", "OKLAHOMA", "OREGON", "PENNSYLVANIA",
    "RHODE ISLAND", "SOUTH CAROLINA", "SOUTH DAKOTA", "TENNESSEE", "TEXAS", "UTAH",
    "VERMONT", "VIRGINIA", "WASHINGTON", "WEST VIRGINIA", "WISCONSIN", "WYOMING",
    "PUERTO RICO",
}


def _is_us_state(country):
    return country.upper() in US_STATES


def _filings(since):
    """Every D and D/A in the daily indexes since `since`: (form, cik, filed, path)."""
    _session()  # fail early with a clear message if SEC_USER_AGENT is missing
    today = datetime.date.today()
    rows, day = [], since
    while day <= today:
        if day.weekday() < 5:
            q = (day.month - 1) // 3 + 1
            url = f"{ARCHIVES}/daily-index/{day.year}/QTR{q}/form.{day:%Y%m%d}.idx"
            try:
                index = _get(url)
            except requests.HTTPError:
                index = ""  # holidays and today's not-yet-published index
            for line in index.splitlines():
                m = ROW.match(line)
                if m:
                    form, _, cik, filed, path = m.groups()
                    rows.append((form, cik, filed, path))
        day += datetime.timedelta(days=1)
    return rows


def _read_filing(row):
    form, cik, filed, path = row
    acc = re.search(r"(\d{10}-\d{2}-\d{6})", path).group(1)
    folder = f"{ARCHIVES}/data/{cik}/{acc.replace('-', '')}"
    try:
        xml = _get(f"{folder}/primary_doc.xml")
    except requests.RequestException:
        return None
    return parse_filing(xml, form, filed, f"{folder}/{acc}-index.htm")


def fetch(since, workers=None):
    rows = _filings(since)
    items = []
    # Several filings are read at once (config.SEC_WORKERS); results come back in
    # index order, so a run gives the same items as reading them one by one.
    with ThreadPoolExecutor(max_workers=workers or config.SEC_WORKERS) as pool:
        for n, item in enumerate(pool.map(_read_filing, rows), 1):
            if item:
                items.append(item)
            if n % 200 == 0:
                # This step takes minutes (one request per filing): show it moving.
                print(f"    SEC: {n}/{len(rows)} filings read, "
                      f"{len(items)} VC funds so far", flush=True)
    print(f"  SEC Form D: {len(rows)} D / D/A filings since {since}, "
          f"{len(items)} venture capital funds")
    return items
