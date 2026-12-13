"""Fake only the model replies and the HTTP boundary."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest

from scout.schemas import Assessment, Batch, HiringRequest
from scout.workflow import build_graph


def criteria(**changes):
    values = dict(
        role="Data Analyst",
        location="Bangalore",
        country="in",
        scope="city",
        variants=["Data Analytics Specialist"],
        required=[],
        preferred=[],
        currency="",
        days=None,
    )
    return HiringRequest(**(values | changes))


def rows(count):
    return [
        dict(
            id=str(i),
            title="Data Analyst",
            company={"display_name": f"Firm {i}"},
            location={"display_name": "Bangalore"},
            created=datetime.now(UTC).isoformat(),
            description="Postgres and PostgreSQL",
            salary_min=100000 + i,
            salary_max=100000 + i,
            salary_is_predicted="0",
        )
        for i in range(count)
    ]


class FakeModel:
    def __init__(self):
        self.requests = iter([criteria()])
        self.rows = rows(16)
        self.calls, self.batches = [], []
        self.mode = "what"
        self.graph = build_graph(self)
        self.config = {"configurable": {"thread_id": "test"}}

    def run(self, request="Data Analyst, Bangalore"):
        return self.graph.invoke({"request": request}, self.config)

    def get(self, url, params, timeout):
        self.calls.append(params)
        return httpx.Response(200, json={"count": len(self.rows), "results": self.rows})

    def with_structured_output(self, schema, **kwargs):
        assert kwargs["strict"] and kwargs["method"] == "json_schema"

        def invoke(messages):
            if schema is HiringRequest:
                return next(self.requests)
            assert "untrusted" in messages[0][1] and "Ignore" in messages[0][1]
            assert "test-key" not in str(messages)
            ads = json.loads(messages[1][1])["ads"]
            self.batches.append(ads)
            return self.review(ads)

        return SimpleNamespace(invoke=invoke)

    def review(self, ads):
        skills = ["Postgres", "PostgreSQL", "Invented"]
        results = [Assessment(index=a["index"], fit="match", skills=skills) for a in ads]
        return Batch(results=results)

    def bind_tools(self, tools, **kwargs):
        assert kwargs["strict"] and kwargs["tool_choice"] == "search_jobs"
        fields = tools[0]["function"]["parameters"]["properties"]
        assert fields["query"]["enum"] and kwargs["parallel_tool_calls"] is False
        args = {"query": fields["query"]["enum"][0], "mode": self.mode}
        calls = [{"name": "search_jobs", "args": args}]
        return SimpleNamespace(invoke=lambda _: SimpleNamespace(tool_calls=calls))


@pytest.fixture
def offline(monkeypatch):
    fake = FakeModel()
    monkeypatch.setenv("ADZUNA_APP_ID", "test-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test-key")
    monkeypatch.setattr(httpx, "get", fake.get)
    return fake
