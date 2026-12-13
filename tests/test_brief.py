from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from scout.model import verified_skills
from scout.render import markdown
from scout.report import confidence, outlook, pay_summary
from scout.schemas import MarketBrief


def test_verbatim_and_aliases():
    ad = SimpleNamespace(
        title="JS Developer", description="JavaScript PostgreSQL Postgres ML Machine Learning"
    )
    phrases = ["Java", "JS", "JavaScript", "ML", "Machine Learning", "Postgres", "PostgreSQL"]
    assert verified_skills(ad, phrases) == ["JavaScript", "Machine Learning", "PostgreSQL"]


def test_zero_and_single_pay():
    assert pay_summary([], "USD").disclosure_percent is None
    rows = [SimpleNamespace(disclosed=True, annual_pay=x) for x in (100, None)]
    rows.append(SimpleNamespace(disclosed=False, annual_pay=None))
    p = pay_summary(rows, "USD")
    assert p.disclosure_percent == 66.7 and p.comparable == 1
    assert p.median == 100 and p.p25 is p.p75 is None


def test_confidence_thresholds():
    assert confidence(4, 4, []) == "Low"
    assert confidence(5, 20, [], pay=True) == "Medium"
    assert confidence(5, 21, [], pay=True) == "Low"
    assert confidence(19, 20, []) == confidence(20, 30, []) == "Medium"
    assert confidence(21, 30, []) == "High"
    assert (
        confidence(21, 30, ["failure"]) == confidence(21, 30, [], pay=True, wide=True) == "Medium"
    )


def test_outlook_thresholds():
    ads = [SimpleNamespace(company=f"Firm {i % 10}") for i in range(25)]
    assert outlook(4, ads[:4], 30)[0] == "Competitive"
    assert outlook(9, ads[:9], 30)[0] == "Favourable"
    assert outlook(10, ads[:10], 30)[0] == "Competitive"
    assert outlook(25, ads, 30)[0] == "Hard to fill"
    assert outlook(25, [ads[0]] * 25, 30)[0] == "Competitive"


def test_corrupt_ids_are_rejected(offline):
    brief = offline.run()["brief"]
    assert "Comparable salaries — 16" in markdown(brief)
    data = brief.model_dump()
    ids = data["insights"][0]["posting_ids"]
    for bad in (ids[1], "missing"):
        ids[0] = bad
        with pytest.raises(ValidationError):
            MarketBrief.model_validate(data)
