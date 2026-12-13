from datetime import date
from operator import add
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field, model_validator


class HiringRequest(BaseModel, str_strip_whitespace=True):
    role: str
    location: str
    scope: Literal["city", "region", "country", "missing"]
    country: str
    required: list[str]
    preferred: list[str]
    days: int | None = Field(gt=0)
    currency: str
    variants: list[str]


class Assessment(BaseModel):
    index: int
    fit: Literal["match", "unrelated", "uncertain"]
    skills: list[str]


class Batch(BaseModel):
    results: list[Assessment]


class Plan(TypedDict):
    titles: list[str]
    days: int
    target: int


class Search(TypedDict):
    title: str
    days: int
    reported: int | None
    fetched: int


class Listing(BaseModel):
    id: str
    title: str
    company: str
    location: str
    posted: date
    disclosed: bool
    annual_pay: float | None


class Posting(Listing):
    description: str


class Evidence(Listing):
    skills: list[str]


class Insight(BaseModel):
    finding: str
    confidence: Literal["High", "Medium", "Low"]
    count: int
    posting_ids: list[str]


class Coverage(BaseModel):
    adzuna_total_initial_query: int | None
    retrieved: int
    unique_relevant: int
    comparable_salaries: int


class Compensation(BaseModel):
    currency: str
    disclosed: int
    disclosure_percent: float | None
    comparable: int
    median: float | None
    p25: float | None
    p75: float | None


class Recommendations(BaseModel):
    title: str
    annual_band: tuple[float, float] | None
    skills: list[str]


class MarketBrief(BaseModel):
    summary: str
    coverage: Coverage
    insights: list[Insight]
    pay: Compensation
    recommendations: Recommendations
    outlook: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str
    run_notes: list[str]
    evidence: list[Evidence]

    @model_validator(mode="after")
    def check_evidence(self):
        ids = {ad.id for ad in self.evidence}
        if len(ids) != len(self.evidence) or self.coverage.unique_relevant != len(ids):
            raise ValueError("Evidence must contain one record per matched ad.")
        for item in self.insights:
            support = set(item.posting_ids)
            if not support <= ids or not len(support) == len(item.posting_ids) == item.count:
                raise ValueError("Each finding needs one distinct matched ID per supporting ad.")
        return self


class ScoutState(TypedDict, total=False):
    request: str
    dialogue: list[tuple[str, str]]
    rounds: int
    criteria: HiringRequest
    today: date
    plan: Plan
    searches: Annotated[list[Search], add]
    seen: Annotated[list[Posting], add]
    pending: list[Posting]
    reviews: Annotated[list[tuple[str, Assessment | None]], add]  # None marks an unprocessed ad
    matches: list[Evidence]
    excluded: dict[str, str]
    warnings: Annotated[list[str], add]
    halt: bool
    brief: MarketBrief
