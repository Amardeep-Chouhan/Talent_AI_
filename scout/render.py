import re

from .schemas import MarketBrief


def clean(text):
    return re.sub(r"([\\`*_<>\[\]|$])", r"\\\1", " ".join(text.split()))


def pay_advice(pay, band):
    share = "unavailable" if pay.disclosure_percent is None else f"{pay.disclosure_percent}%"
    middle = "unavailable"
    if pay.p25 is not None:
        middle = f"{pay.currency} {pay.p25:,.2f} – {pay.p75:,.2f}"
    label = "Recommended annual band" if band else "Band withheld (fewer than five salaries)"
    return [f"- Pay disclosure — {share}", f"- {label} · middle 50% of annual pay — {middle}"]


def markdown(brief: MarketBrief):
    c, advice = brief.coverage, brief.recommendations
    total = c.adzuna_total_initial_query
    lines = [
        "# Talent market brief\n",
        clean(brief.summary),
        f"\n**{brief.outlook}** — {clean(brief.reason)}",
        "\n## Coverage\n",
        f"- Adzuna total for the first query — {total if total is not None else 'Unavailable'}",
        f"- Retrieved across searches — {c.retrieved} rows before deduplication",
        f"- Unique matches — {c.unique_relevant}. Comparable salaries — {c.comparable_salaries}",
        "\n## Recommendations\n",
        f"- Suggested title — {clean(advice.title)}",
        "- Lead skills — " + (clean(", ".join(advice.skills)) or "Insufficient evidence"),
        *pay_advice(brief.pay, advice.annual_band),
        "\n## Findings\n",
        "| Finding | Confidence | Supporting ads |",
        "| --- | --- | ---: |",
    ]
    lines.extend(f"| {clean(i.finding)} | {i.confidence} | {i.count} |" for i in brief.insights)
    lines.extend(["", "## Run notes", ""])
    lines.extend("- " + clean(note) for note in brief.run_notes)
    lines.append("\nSource — [Adzuna](https://www.adzuna.co.uk/). Supporting IDs are in the JSON.")
    return "\n".join(lines) + "\n"
