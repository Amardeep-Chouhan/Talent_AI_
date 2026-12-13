import math
import os
import time
from datetime import UTC, date, datetime
from typing import Literal

import httpx
from langchain.tools import tool

from .schemas import HiringRequest, Plan, Posting, Search

TARGET_PER_SEARCH = 50
CURRENCIES = (
    {"in": "INR", "sg": "SGD", "au": "AUD", "nz": "NZD", "za": "ZAR"}
    | {"us": "USD", "ca": "CAD", "mx": "MXN", "br": "BRL"}
    | {"gb": "GBP", "ch": "CHF", "pl": "PLN"}
    | dict.fromkeys(("fr", "de", "it", "nl", "at", "be", "es"), "EUR")
)
# Untagged small amounts may be hourly or monthly, even if both bounds are present.
ANNUAL_FLOOR = {"INR": 100_000, "USD": 10_000}
FACTORS = {"year": 1, "annual": 1, "month": 12, "hour": 2080}


def compensation(row, local, requested):
    if row.get("salary_is_predicted") not in ("0", False):
        return False, None
    try:
        low, high = float(str(row["salary_min"])), float(str(row["salary_max"]))
    except (KeyError, TypeError, ValueError, OverflowError):
        return False, None
    currency = str(row.get("currency") or local).strip().upper()
    if not 0 < low <= high or not math.isfinite(high) or currency != requested:
        return False, None
    midpoint = low / 2 + high / 2
    period = str(row.get("salary_period") or "").strip().lower()
    if not period and midpoint < ANNUAL_FLOOR.get(currency, 0):
        return True, None
    annual = midpoint * FACTORS.get((period or "year").removesuffix("ly"), 0)
    return True, annual if annual > 0 and math.isfinite(annual) else None


def normalize(row, criteria, today, days):
    if not isinstance(row, dict) or type(row.get("id")) not in (str, int):
        return None
    created = datetime.fromisoformat(row["created"])
    posted = created.astimezone(UTC).date() if created.tzinfo else created.date()
    title = " ".join(row["title"].split())
    if not title or not str(row.get("id") or "").strip() or not 0 <= (today - posted).days < days:
        return None
    disclosed, pay = compensation(row, CURRENCIES[criteria.country], criteria.currency)
    return Posting(
        id=str(row["id"]).strip(),
        title=title[:150],
        posted=posted,
        company=((row.get("company") or {}).get("display_name") or "").strip() or "Unknown",
        location=((row.get("location") or {}).get("display_name") or "").strip(),
        description=(row.get("description") or "")[:900],
        disclosed=disclosed,
        annual_pay=pay,
    )


def unique_ads(seen, ads):
    ids, keys, keep = set(), set(), []
    for ad in [*seen, *ads]:
        key = (ad.title.casefold(), ad.company.casefold(), ad.location.casefold(), ad.posted)
        if ad.id not in ids and key not in keys:
            keep.append(ad)
            keys.add(key)
        ids.add(ad.id)
    return keep[len(seen) :]


def get_page(url, params):
    for attempt in range(4):
        delay = 2**attempt
        try:
            response = httpx.get(url, params=params, timeout=12)
            status = response.status_code
            if status == 200:
                payload = response.json()
                if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                    raise RuntimeError("Invalid Adzuna results.")
                total = payload.get("count")
                return payload["results"], total if type(total) is int and total >= 0 else None
            if status != 429 and status < 500:
                raise RuntimeError(f"Adzuna HTTP {status}. Check credentials and country.")
            wait = response.headers.get("Retry-After", "0")
            if not wait.isdecimal() or int(wait) > 10:
                raise RuntimeError("Adzuna requested a longer pause. Retry later.")
            delay = max(delay, int(wait))
        except httpx.RequestError:
            pass
        except ValueError:
            raise RuntimeError("Unreadable Adzuna response.") from None
        if attempt < 3:
            time.sleep(delay)
    raise RuntimeError("Adzuna unavailable or rate limited after three retries.")


def jobs_tool(criteria: HiringRequest, plan: Plan, today: date):
    @tool
    def search_jobs(query: str, mode: Literal["title_only", "what"]):
        """Choose an approved Adzuna title. Use title_only for precise titles or what for keywords."""
        if query not in plan["titles"]:
            raise RuntimeError("Unapproved query.")
        url = f"https://api.adzuna.com/v1/api/jobs/{criteria.country}/search/1"
        params = {
            "app_id": os.environ["ADZUNA_APP_ID"],
            "app_key": os.environ["ADZUNA_APP_KEY"],
            mode: query,
            "where": criteria.location,
            "max_days_old": plan["days"],
            "results_per_page": plan["target"],
        }
        rows, reported = get_page(url, params)
        ads = []
        for row in rows:
            try:
                if ad := normalize(row, criteria, today, plan["days"]):
                    ads.append(ad)
            except (ValueError, AttributeError, KeyError, TypeError, OverflowError):
                continue
        log = Search(title=query, days=plan["days"], reported=reported, fetched=len(rows))
        return ads, log

    return search_jobs
