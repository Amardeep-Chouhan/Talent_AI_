# Talent Market Scout

Enter a role and location to get a hiring brief based on real Adzuna postings. The Streamlit app asks for missing details, then offers Markdown for a recruiter and JSON for checking the evidence.

[Graph code](scout/workflow.py) · [State and output models](scout/schemas.py) · [Design write-up](docs/write-up.md) · [Demo script](docs/walkthrough.md)

## Quick start

Use Python 3.12 in the project folder. Get an [OpenAI key](https://platform.openai.com/api-keys) with access to `gpt-5.4-mini` and an [Adzuna app ID and key](https://developer.adzuna.com/). Live runs can incur charges.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

On macOS or Linux, activate with `source .venv/bin/activate` and copy with `cp .env.example .env`. Set the three credentials in your local `.env`. Keep it private.

Run `python -m streamlit run app.py`.

Try **Data Analyst, Bangalore** for a direct search. **Engineer, Texas** should ask about discipline and area. Try answering “Mechanical Engineer” and “Houston, Texas”.

## How the graph decides

```mermaid
flowchart TD
    I[Intake] -->|Ambiguous| C[Clarify and pause]
    C -->|Resume on the same thread| I
    I -->|Clear| P[Plan]
    P --> F[Fetch and deduplicate]
    F -->|New ads| B[Classify in batches]
    F -->|No new ads| A[Analyse]
    B --> A
    A -->|Enough matches, search limit or later outage| R[Report]
    A -->|Too few matches| W[Broaden]
    W -->|Unused title or wider default window| F
    W -->|No permitted change| R
```

- The model reads the request and answers. Python asks about a missing role, a bare engineer or developer, a missing place or a region on the first round. Two unresolved rounds require a restart. Additional preferences never disqualify an ad.
- The model calls a bound LangChain tool. It chooses title-only or keyword search for the original role, then keywords from unused approved variants. Up to two variants must share a word with the role. If the call is malformed, Python uses the first approved keyword query and adds a warning.
- Each query requests one page of 50 ads. Below 15 matches the graph tries up to two broader searches, using unused titles before extending the default 60 days to 90. It preserves the location and explicit window. These limits bound cost on sparse searches.
- Python deduplicates by ID and then by title, company, location and posting date. Only new ads enter `Send` batches of 20, with at most three workers. An additive reducer collects reviews by posting ID.
- The model labels fit and quotes up to eight skills. Python checks each phrase against the title or snippet, merges aliases such as Postgres and PostgreSQL, and counts each skill once per ad. Python computes every statistic.

## Read the brief

Both exports use the same Pydantic object. The summary and coverage separate the initial provider total, retrieved rows across overlapping searches, unique matches and comparable salaries. Each insight has a confidence label and support count. Follow its JSON `posting_ids` into `evidence`. Run notes record answers, assumptions, exclusions and warnings. The brief recommends the requested title, highlights up to five verified skills and ranks up to three hiring employers.

| Decision | Rule and reason |
| --- | --- |
| Disclosure | Divide matched ads with explicitly non-predicted, positive, ordered bounds in the requested currency by all matches. Assume local currency when absent. No exchange rates. |
| Annual pay | Take one midpoint per ad. Multiply monthly by 12 and hourly by 2,080. Assume annual when untagged, excluding values below INR 100,000 or USD 10,000 to catch likely unit errors. Unsupported periods stay out of the statistics. |
| Band | Show the median and inclusive P25–P75 when available. Recommend that range with at least five comparable ads to limit the influence of individual offers. |
| Low | Fewer than five supporting ads makes a finding sensitive to single listings. Pay findings also need at least 25% coverage to avoid relying on a small minority. |
| Medium | Five or more supporting ads clear the small-sample check but may still cover a mixed market. The Low rule takes priority. |
| High | Require 20 supporting ads, at least 70% of matches and no warnings for broad, consistent support. High median confidence also requires P75 minus P25 at most half the median to limit pay dispersion. |
| Outlook | Under five matches gives Competitive with insufficient evidence. Otherwise, over the last 30 days or a shorter requested window, 25+ ads from 10+ known employers means Hard to fill, fewer than 10 ads means Favourable, and the rest means Competitive. The thresholds distinguish broad hiring pressure from low activity. |

## Limits and failure handling

- Adzuna is the only jobs source. The app never opens listing pages. OpenAI receives the request, answers, search choices and selected ad fields including up to 900 description characters. Avoid personal or confidential input.
- Snippets can omit mandatory details and skills. Uncertain ads stay out of the results. Same-day, same-title openings can collapse together. Sampling and unit assumptions can skew estimates. The outlook measures competing demand only. Candidate supply and time to hire are unknown.
- Timeouts, 429 and server errors get up to three retries. A long retry delay stops the query. A first failure raises an error. A later failure preserves earlier evidence. Invalid structured output gets one repair attempt. Failed batches are marked unprocessed. Restarting the session loses checkpoints.

## Offline tests and live examples

```bash
python -m pip install -r requirements-dev.txt
ruff check .
ruff format --check .
pytest -q
```

Tests use a fake model and intercepted HTTP. The 201-ad test injects an oversized response to exercise batching beyond the normal three-page maximum of 150 rows.

For the two live examples, run `python generate_samples.py` with credentials and answer the Texas questions. Inspect `brief.json` and `brief.md` under `samples/clear/` and `samples/ambiguous/` before publishing. The script stops on unexpected routing or run warnings.
