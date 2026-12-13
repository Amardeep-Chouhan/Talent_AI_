from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from scout import jobs

TODAY = date(2026, 12, 12)
INDIA = SimpleNamespace(country="in", currency="INR", location="Pune")
AD = {"id": 1, "title": "Analyst", "created": TODAY.isoformat(), "description": "x" * 1000}
PAY = {"salary_min": 40, "salary_max": 60, "salary_is_predicted": "0"}


def test_tool_deduplication_and_malformed_rows(offline, monkeypatch):
    repost = AD | {"id": 2, "description": "new"}
    rows = [None, {}, AD, AD, repost, AD | {"id": 3, "title": "Other"}]
    monkeypatch.setattr(jobs, "get_page", lambda *_: (rows, 16))
    plan = {"titles": ["Analyst"], "days": 14, "target": 50}
    ads, log = jobs.jobs_tool(INDIA, plan, TODAY).invoke({"query": "Analyst", "mode": "what"})
    assert log["fetched"] == 6 and len(ads) == 4
    assert len(ads[0].description) == 900
    assert jobs.unique_ads(ads[:1], ads[1:]) == [ads[-1]]


def test_utc_cutoff():
    late = AD | {"created": "2026-12-12T00:30:00+05:30"}
    assert jobs.normalize(late, INDIA, TODAY, 1) is None
    assert jobs.normalize(late, INDIA, TODAY, 2).posted == date(2026, 12, 11)


def test_retry_after_timeout_and_server_error(monkeypatch):
    responses = iter(
        [
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(503),
            httpx.Response(200, json={"results": []}),
        ]
    )
    delays = []

    def get(*args, **kwargs):
        if not delays:
            raise httpx.TimeoutException("timeout")
        return next(responses)

    monkeypatch.setattr(jobs.time, "sleep", delays.append)
    monkeypatch.setattr(httpx, "get", get)
    assert jobs.get_page("unused", {}) == ([], None)
    assert delays == [1, 7, 4]


@pytest.mark.parametrize("code", [401, 429, 500, 200])
def test_failure_is_distinct_from_empty_results(monkeypatch, code):
    delays = []
    monkeypatch.setattr(jobs.time, "sleep", delays.append)
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: httpx.Response(code, json={}))
    with pytest.raises(RuntimeError, match="Adzuna"):
        jobs.get_page("unused", {})
    assert len(delays) == (3 if code in (429, 500) else 0)


def test_pay_periods():
    for period, factor in {"hour": 2080, "month": 12, "year": 1}.items():
        row = PAY | {"salary_period": period}
        assert jobs.compensation(row, "INR", "INR")[1] == 50 * factor
        assert jobs.compensation(row, "INR", "USD")[1] is None


@pytest.mark.parametrize("currency,floor", [("INR", 100_000), ("USD", 10_000)])
def test_untagged_floor_and_unverified_pay(currency, floor):
    row = dict(salary_is_predicted=False, salary_min=floor, salary_max=floor)
    assert jobs.compensation(row, currency, currency)[1] == floor
    assert jobs.compensation(row | {"salary_min": floor - 2}, currency, currency)[1] is None
    for flag in (1, "1", True, None, "unknown"):
        unverified = row | {"salary_is_predicted": flag}
        assert jobs.compensation(unverified, currency, currency) == (False, None)
