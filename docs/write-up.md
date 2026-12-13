# How Talent Market Scout builds a brief

## Architecture and state

I split the work at the point where interpretation ends and counting begins. The model reads hiring criteria, chooses an approved search through a LangChain tool and classifies snippets. Python owns the search boundaries, evidence checks and calculations. A recruiter can follow any insight’s posting IDs back to the matching ads in the JSON.

The LangGraph state keeps the original request and answers alongside the current criteria, plan and search history. Each fetch adds unique ads to `seen`. Only the new ones enter `pending`. Parallel workers append reviews in batches of 20. The analysis node joins them to ads by ID in retrieval order. It counts confirmed matches before deciding whether to broaden. A page of unrelated ads should never satisfy the stopping rule.

## Pause and resume

“Engineer, Texas” leaves two decisions open. The graph asks which discipline and which part of Texas. A stated experience preference alone does not need clarification. The clarification node starts with `interrupt()`, so its restart cannot repeat a paid call. Streamlit sends `Command(resume=answers)` to the same checkpointed thread. Intake rereads the question–answer pairs. If the role or location remains unresolved after two rounds, the user gets a restart message.

## Where it can go wrong

A snippet may omit a required skill or work arrangement. Treating that ad as uncertain can undercount demand. A title variant can also attract adjacent roles. A one-page search can miss relevant ads. The brief separates the provider’s first total from observed matches.

A first-query outage raises an error. Later outages preserve prior results. A failed classification batch appears as unprocessed in the notes. An annual-pay assumption can still misread a monthly figure. Five comparable ads are enough to suggest a band, but the confidence tag shows when coverage is thin. Hiring difficulty reflects advertised demand alone. Candidate availability remains unknown.

I have run it live on a small number of requests, including “Data Analyst, Bangalore” and “Engineer, Texas”. The pipeline completed and every insight traced back to real postings, but three weaknesses showed. First, deduplication matches title, employer, location and date, so one job posted in several cities counts as several ads. In the Texas run, four IBM ads were really two jobs, which inflated the employer ranking and pulled the pay median upward. Second, a broad title such as Software Engineer mixes seniority levels, which widens the pay range. Third, the outlook reads Hard to fill once a 50-ad sample contains 25 ads from 10 employers, which is easy to reach. I set those thresholds myself, and they need calibration against real hiring outcomes.

## Next step

I would ask a recruiter to label a small set of ambiguous ads. Comparing their decisions with the agent’s matches and exclusions would show which missing details cause the most errors and whether the confidence thresholds deserve adjustment. I would also collapse multi-location reposts into one opening.