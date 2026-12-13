from collections import Counter, defaultdict
from statistics import median, quantiles

from . import schemas

MIN_SUPPORT, HIGH_SUPPORT = 5, 20
PAY_SHARE, HIGH_SHARE, MAX_SPREAD = 0.25, 0.70, 0.50
LOW_DEMAND, HIGH_DEMAND, HIGH_EMPLOYERS = 10, 25, 10


def confidence(count, total, warnings, *, pay=False, wide=False):
    share = count / total if total else 0
    if count < MIN_SUPPORT or (pay and share < PAY_SHARE):
        return "Low"
    if count >= HIGH_SUPPORT and share >= HIGH_SHARE and not warnings and not wide:
        return "High"
    return "Medium"


def outlook(total, recent, days):
    if total < MIN_SUPPORT:
        return "Competitive", "Insufficient evidence from fewer than five matches."
    firms = len({a.company.casefold() for a in recent if a.company != "Unknown"})
    reason = f"{len(recent)} ads from {firms} known employers in the last {days} days."
    if len(recent) >= HIGH_DEMAND and firms >= HIGH_EMPLOYERS:
        return "Hard to fill", reason
    if len(recent) < LOW_DEMAND:
        return "Favourable", reason
    return "Competitive", reason


def pay_summary(ads, currency):
    disclosed = sum(a.disclosed for a in ads)
    values = [a.annual_pay for a in ads if a.annual_pay is not None]
    quartiles = quantiles(values, n=4, method="inclusive") if len(values) > 1 else None
    return schemas.Compensation(
        currency=currency,
        disclosed=disclosed,
        comparable=len(values),
        disclosure_percent=round(100 * disclosed / len(ads), 1) if ads else None,
        median=round(median(values), 2) if values else None,
        p25=round(quartiles[0], 2) if quartiles else None,
        p75=round(quartiles[2], 2) if quartiles else None,
    )


def ranked(ads, *, skills=False):
    groups = defaultdict(list)
    labels = {}
    for ad in ads:
        for name in ad.skills if skills else [ad.company]:
            if name != "Unknown":
                label = labels.setdefault(name.casefold(), name)
                groups[label].append(ad)
    top = sorted(groups, key=lambda name: len(groups[name]), reverse=True)
    return {name: groups[name] for name in top[: 5 if skills else 3]}


def findings(ads, recent, days, pay, skills, warnings):
    items = []

    def add(text, group, **conditions):
        ids = [a.id for a in group]
        tag = confidence(len(ids), len(ads), warnings, **conditions)
        items.append(schemas.Insight(finding=text, confidence=tag, count=len(ids), posting_ids=ids))

    add("Unique matching ads", ads)
    add(f"Posted in the last {days} days", recent)
    add("Disclosed pay", [a for a in ads if a.disclosed], pay=True)
    if pay.median is not None:
        wide = pay.p25 is not None and pay.p75 - pay.p25 > MAX_SPREAD * pay.median
        label = f"Median annual midpoint — {pay.currency} {pay.median:,.2f}"
        add(label, [a for a in ads if a.annual_pay is not None], pay=True, wide=wide)
    for category, groups in (("Hiring employer", ranked(ads)), ("Skill", skills)):
        for name, group in groups.items():
            add(f"{category} — {name}", group)
    return items


def run_notes(state, minimum):
    spec, history = state["criteria"], state["searches"]
    counts = Counter(state["excluded"].values())
    screened = len(state["seen"]) - counts["unprocessed"]
    notes = [
        f"Adzuna as of {state['today']} UTC. Request — {state['request']}",
        *[f"{q} — {a}" for q, a in state["dialogue"]],
        "Required — " + (", ".join(spec.required) or "None"),
        "Preferred — " + (", ".join(spec.preferred) or "None"),
        f"Ads analysed — {screened}. Excluded {counts['unrelated']} unrelated and "
        f"{counts['uncertain']} uncertain. Unprocessed {counts['unprocessed']}.",
        "Demand only. Candidate supply is unknown. Missing currency defaults to the local currency.",
        "Annual pay assumes 2,080 hours or 12 months. Untagged pay assumes a year, "
        "excluding midpoints below INR 100,000 or USD 10,000.",
    ]
    for s in history:
        notes.append(f"{s['title']} · days — {s['days']} · rows — {s['fetched']}.")
    if any(s["reported"] is None or s["reported"] > s["fetched"] for s in history):
        notes.append("Search coverage may be partial. Totals across queries can overlap.")
    if len(state["matches"]) < minimum:
        notes.append(f"Below {minimum} matches after {len(history) - 1} of 2 possible retries.")
    return notes + state["warnings"]


def build_brief(state: schemas.ScoutState, minimum: int):
    spec, ads, history = state["criteria"], state["matches"], state["searches"]
    days = min(30, history[-1]["days"])
    recent = [a for a in ads if (state["today"] - a.posted).days < days]
    label, reason = outlook(len(ads), recent, days)
    pay = pay_summary(ads, spec.currency)
    skills = ranked(ads, skills=True)
    band = (pay.p25, pay.p75) if pay.comparable >= MIN_SUPPORT else None
    advice = schemas.Recommendations(title=spec.role, annual_band=band, skills=list(skills))
    summary = f"Of the ads we screened for {spec.role} in {spec.location}, {len(ads)} matched. "
    if pay.median is None:
        summary += "There is insufficient evidence to estimate annual pay."
    else:
        summary += f"The median annual midpoint was {pay.currency} {pay.median:,.2f}."
    return schemas.MarketBrief(
        summary=summary,
        outlook=label,
        reason=reason,
        pay=pay,
        coverage=schemas.Coverage(
            adzuna_total_initial_query=history[0]["reported"],
            retrieved=sum(s["fetched"] for s in history),
            unique_relevant=len(ads),
            comparable_salaries=pay.comparable,
        ),
        recommendations=advice,
        insights=findings(ads, recent, days, pay, skills, state["warnings"]),
        run_notes=run_notes(state, minimum),
        evidence=ads,
    )
