import httpx
import pytest
from conftest import criteria, rows
from langgraph.types import Command

from scout.schemas import MarketBrief

VAGUE = "Engineer, Texas"
TEXAS = criteria(role="Engineer", location="Texas", scope="region", country="us")


def test_clear_request_and_exports(offline):
    offline.mode = "title_only"
    result = offline.run()
    assert not result["dialogue"]
    (params,) = offline.calls
    assert params["title_only"] == "Data Analyst" and params["where"] == "Bangalore"
    assert params["max_days_old"] == 60 and params["results_per_page"] == 50
    brief = result["brief"]
    assert brief.recommendations.skills == ["PostgreSQL"]
    assert brief.insights[-1].count == 16
    assert MarketBrief.model_validate_json(brief.model_dump_json()) == brief


def test_resume_same_thread(offline):
    confirmed = criteria(role="Mechanical Engineer", location="Houston", country="us")
    offline.requests = iter([TEXAS, confirmed])
    prompts = offline.run(VAGUE)["__interrupt__"][0].value
    assert len(prompts) == 2 and not offline.calls
    answers = ["Mechanical", "Houston"]
    done = offline.graph.invoke(Command(resume=answers), offline.config)
    assert done["dialogue"] == list(zip(prompts, answers, strict=True))
    assert offline.calls[0]["where"] == "Houston" and done["criteria"].currency == "USD"
    assert "Houston" in " ".join(done["brief"].run_notes)


@pytest.mark.parametrize("answers", [["Mechanical"], ["Mechanical", " "]])
def test_invalid_answers(offline, answers):
    offline.requests = iter([TEXAS])
    offline.run(VAGUE)
    with pytest.raises(RuntimeError, match="Answer each|blank"):
        offline.graph.invoke(Command(resume=answers), offline.config)
    assert not offline.calls


def test_two_unresolved_rounds(offline):
    offline.requests = iter([TEXAS] * 3)
    offline.run(VAGUE)
    offline.graph.invoke(Command(resume=["unsure", "all"]), offline.config)
    with pytest.raises(RuntimeError, match="Restart"):
        offline.graph.invoke(Command(resume=["unsure"]), offline.config)
    assert not offline.calls


def test_broaden_twice_and_empty_market(offline):
    offline.rows = []
    result = offline.run()
    assert [s["days"] for s in result["searches"]] == [60, 60, 90]
    assert "2 of 2 possible retries" in " ".join(result["brief"].run_notes)
    assert "insufficient evidence" in result["brief"].summary


def test_explicit_window_and_variant_filter(offline):
    offline.rows = rows(3)
    offline.requests = iter(
        [criteria(days=14, variants=["Sales Lead", "Data Specialist", "Data Analyst II"])]
    )
    result = offline.run()
    assert [p["what"] for p in offline.calls] == [
        "Data Analyst",
        "Data Specialist",
        "Data Analyst II",
    ]
    assert {p["max_days_old"] for p in offline.calls} == {14}
    assert len(result["matches"]) == 3 and len(offline.batches) == 1
    assert result["brief"].recommendations.annual_band is None


def test_201_ads(offline):
    offline.rows = rows(201)
    brief = offline.run()["brief"]
    assert sorted(map(len, offline.batches)) == [1] + [20] * 10
    assert brief.coverage.unique_relevant == 201
    assert (brief.pay.p25, brief.pay.median, brief.pay.p75) == (100050, 100100, 100150)
    assert brief.recommendations.annual_band == (100050, 100150)


def test_first_search_failure(offline, monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: httpx.Response(401))
    with pytest.raises(RuntimeError, match="Adzuna HTTP 401"):
        offline.run()


def test_later_failure(offline, monkeypatch):
    offline.rows = rows(3)

    def get(*a, **kwargs):
        return httpx.Response(403) if offline.calls else offline.get(*a, **kwargs)

    monkeypatch.setattr(httpx, "get", get)
    result = offline.run()
    assert len(result["matches"]) == 3 and "403" in result["brief"].run_notes[-1]
