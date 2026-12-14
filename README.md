<div align="center">

<img src="assets/hero.svg" alt="Talent Market Scout Agent: a LangGraph agent that pauses to ask the user, then fetches real job postings and writes a sourced market brief" width="100%"/>

<br/>

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-StateGraph-8EA2FF?style=flat-square)
![LangChain](https://img.shields.io/badge/LangChain-tool%20calling-46D6B4?style=flat-square)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063?style=flat-square)
![Tests](https://img.shields.io/badge/tests-33%20passing-2EA043?style=flat-square)
![Data](https://img.shields.io/badge/data-Adzuna%20API-FFB547?style=flat-square)

**A hiring request goes in. A market brief comes out, and every number in it traces back to a real job posting.**

[Quick start](#quick-start) &nbsp;|&nbsp; [Five-minute tour](#five-minute-tour-for-reviewers) &nbsp;|&nbsp; [How it works](#how-it-works) &nbsp;|&nbsp; [Sample output](#sample-output) &nbsp;|&nbsp; [Design decisions](#design-decisions) &nbsp;|&nbsp; [Reliability](#reliability) &nbsp;|&nbsp; [Limitations](#honest-limitations)

</div>

---

## The problem

Before a hiring campaign starts, a customer success manager has to answer three questions for the client: **how competitive is this role in this location, what should we pay, and which skills should the job ad lead with?** Today that is hours of manual searching, and the answer rarely comes with evidence.

This agent does it in about a minute. It takes a request such as *"Engineer jobs in Texas"*, notices that "Engineer" is ambiguous, **pauses and asks the user**, resumes where it stopped, pulls real postings from the Adzuna API, and writes a structured brief with confidence tags, a hiring outlook, and a full audit trail of what it did and what it could not know.

<div align="center">
<img src="assets/demo-terminal.svg" alt="Animated terminal: the agent pauses to ask which type of engineer, resumes after the answer, fetches postings, and reports a Competitive hiring outlook" width="100%"/>

<sub>Abridged output of a real run on live Adzuna data (December 2026). The graph pauses at the question, is checkpointed, and resumes on the same thread.</sub>
</div>

## What makes it different

| | |
|---|---|
| **A human in the loop, done properly** | When a request is ambiguous the graph stops at `interrupt()`, saves its state in a checkpointer, and continues from the same node when the answer arrives with `Command(resume=...)`. It does not restart, and it cannot loop forever: two clarification rounds at most, then it proceeds with a written assumption. |
| **Real data, never invented** | Postings come from the Adzuna API through a LangChain `@tool` that the model calls. If the API fails, the brief says so. Mock data exists for tests, must be switched on explicitly, and is labelled `MOCK` everywhere it appears. |
| **Numbers computed by code, words written by the model** | Counts, medians, percentiles and skill frequencies come from plain Python. The model only writes explanations, and any number it states that is not in the computed facts is rejected and replaced with deterministic wording. |
| **Honest about what it does not know** | Every insight carries a confidence tag and the number of postings behind it. Estimated salaries are excluded, thin pay data produces "no salary band" instead of a guess, and each brief lists its limitations and method. |

## Five-minute tour for reviewers

If you only have a few minutes, read these in order:

1. [`app/graph.py`](app/graph.py): the whole graph, plus the two routing decisions as conditional edges.
2. [`app/nodes.py`](app/nodes.py): `clarify_request` (the pause) and `fetch_postings` (model-driven tool calls with code-enforced budgets).
3. [`app/tools.py`](app/tools.py): the Adzuna `@tool`: timeouts, retries, 429 handling, errors returned as data.
4. [`app/analysis.py`](app/analysis.py) and [`app/salary.py`](app/salary.py): confidence rules, salary normalisation, employer-concentration flag.
5. [`app/report.py`](app/report.py): how the model's wording is merged with computed facts, and the number-grounding guard.
6. [`tests/test_hitl.py`](tests/test_hitl.py): proof of pause, checkpoint, and same-thread resume.

Or just open a finished brief: [`samples/clear_request/brief.md`](samples/clear_request/brief.md) and [`samples/ambiguous_request/brief.md`](samples/ambiguous_request/brief.md).

## Quick start

```bash
git clone https://github.com/A-yushupadhyay/talent-market-scout.git
cd talent-market-scout

python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

cp .env.example .env                 # Windows: copy .env.example .env
```

Add two free keys to `.env`:

| Key | Where to get it |
|---|---|
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | [developer.adzuna.com](https://developer.adzuna.com) |
| `GOOGLE_API_KEY` | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) (Gemini free tier) |

Run it:

```bash
# A clear request goes straight through
python run.py "Data Analyst jobs in Bangalore" --save samples/clear_request

# An ambiguous request pauses and asks you a question, then resumes
python run.py "Engineer jobs in Texas" --save samples/ambiguous_request

# Or type the request interactively
python run.py
```

`--save` writes `brief.json`, `brief.md`, `clarification.json` and `run_log.json` (search attempts, dedupe statistics, errors, run notes).

<details>
<summary><b>Offline mode and tests (no API keys needed for tests)</b></summary>

```bash
python -m pytest -v                  # 33 tests, LLM and jobs API are faked, no network

# Labelled mock postings, for demos without Adzuna (the LLM key is still required)
USE_MOCK_JOBS=true python run.py "Data Analyst jobs in Bangalore"                    # macOS / Linux
$env:USE_MOCK_JOBS="true"; python run.py "Data Analyst jobs in Bangalore"            # PowerShell
```

Mock mode is never selected implicitly. If the Adzuna keys are missing and mock mode is off, the tool returns an explicit authentication error and the run says so.

</details>

## How it works

<div align="center">
<img src="assets/pipeline.svg" alt="The agent graph: intake, clarify interrupt, planning, tool-calling fetch, normalise and dedupe, broaden loop, analysis, report, validation" width="100%"/>
</div>

Nine nodes plus a safe-exit node, two decisions made by **conditional edges**, one `interrupt()`.

| Node | Kind | What it does |
|---|---|---|
| `intake_assess` | LLM, structured output | Parses role, location, country, seniority. Decides clear or ambiguous. A code guardrail stops the model from declaring a request "clear" without a role, a location and a valid country. |
| `clarify_request` | Human in the loop | Calls `interrupt()` with 1 to 3 targeted questions. On resume, merges the answers into state and sends the request back to `intake_assess`. |
| `plan_search` | LLM, structured output | Produces title variants, relevance keywords and broader fallback titles. Code cleans, caps and de-duplicates the lists, and guarantees the user's own role is searched. |
| `fetch_postings` | LLM tool calling plus code | The model chooses which planned titles to query by calling `search_jobs`. Code validates every call and owns the budget: country, location, page size, page cap, round-robin paging so every title is queried before any title gets a second page. |
| `normalize_dedupe` | Python | Normalises titles, companies, locations, dates, salaries and URLs. Two-pass deduplication. Title relevance filter. Tags each posting `core` or `broadened`. |
| `broaden_search` | Python | Widens the date window (30, 90, 180 days) and adds related titles. Never changes role, location or seniority. At most two retries. |
| `analyze_market` | Python plus LLM | Demand and pay statistics in Python. Skills extracted by the LLM in batches of 100, with a deterministic vocabulary scan as backup. |
| `generate_report` | LLM wording, code facts | The model returns a `BriefDraft` (words only). Code merges it into a validated `MarketBrief`. |
| `validate_report` | Python | Re-validates the Pydantic schema, cross-checks counts and rating against the computed analysis, renders JSON and Markdown. |

**The two decisions**

- **Decision A** (`route_after_assess`): request clear → plan; ambiguous → pause and ask; still unclear after two rounds → proceed with a recorded assumption; unrecoverable → safe exit.
- **Decision B** (`route_after_dedupe`): enough relevant postings (default 15) → analyse; too few and fewer than two retries used → broaden and fetch again; retries used up or API unavailable → analyse what exists and **say so in the brief**. A broken API skips broadening, because widening a search cannot fix an outage.

**State.** One typed `AgentState` ([`app/state.py`](app/state.py)). Fields that accumulate across loops (`raw_postings`, `search_attempts`, `qa_history`, `errors`, `run_notes`) use an append reducer. Derived data such as `unique_postings` is recomputed on every pass, so a retry can never double count a posting.

<details>
<summary><b>Same graph as Mermaid (text-diffable source)</b></summary>

```mermaid
flowchart TD
    S([START]) --> A[intake_assess]
    A -->|clear| P[plan_search]
    A -->|ambiguous| C[clarify_request<br/>interrupt]
    C -->|Command resume| A
    A -->|fatal| X[abort_request]
    P --> F[fetch_postings<br/>LLM tool calling]
    F --> N[normalize_dedupe]
    N -->|enough, or retries used up, or API down| M[analyze_market]
    N -->|too few, retries under 2| B[broaden_search]
    B --> F
    M --> G[generate_report]
    G --> V[validate_report]
    V --> E([END])
```

</details>

### The pause, in code

```python
def clarify_request(state: AgentState) -> dict:
    questions = state["clarification_questions"]
    answers = interrupt({"questions": questions, "round": ...})   # graph stops here, state is checkpointed
    return {"qa_history": [...], "clarification_rounds": ...}     # runs only after the user answers
```

```python
graph = build_graph()                                             # compiled with MemorySaver
cfg = {"configurable": {"thread_id": "run-1"}}

out = graph.invoke({"original_request": "Engineer jobs in Texas"}, cfg)
while out.get("__interrupt__"):                                   # paused: no search has happened yet
    answers = ask_the_user(out["__interrupt__"][0].value["questions"])
    out = graph.invoke(Command(resume=answers), cfg)              # same thread: continues, does not restart
```

LangGraph re-executes the interrupted node from its first line on resume, with `interrupt()` now returning the answers. That is why `clarify_request` has no side effects before the interrupt. [`tests/test_hitl.py`](tests/test_hitl.py) asserts that the run pauses, that the checkpoint's next node is `clarify_request`, that **nothing was fetched before the pause**, and that the same thread continues through to the finished report.

### Tool calling, with the model on a leash

`search_jobs(role, location, country, page, results_per_page, max_days_old, salary_min)` is a LangChain `@tool` bound to the model. The model picks the queries; the code decides how much to spend:

- queries are validated against the plan (on-topic titles only), capped at four per attempt;
- country, location, page size and date window are always set by code, never trusted from the model;
- if the model emits no usable tool call, the node falls back to the planned titles and notes it in the run log;
- the tool **never raises**. It returns `{ok, error_kind, error, postings, ...}` so the graph decides what a failure means.

## Sample output

Real brief for *"Data Analyst jobs in Bangalore"* (full file: [`samples/clear_request/brief.md`](samples/clear_request/brief.md)):

> **Hiring outlook: Competitive.** 39 distinct employers are hiring for this profile (46 exact-title postings).

| Insight | Confidence | Postings behind it |
|---|---|---|
| 46 unique relevant postings found from 123 raw results; the API reported 197 matches for the primary title | High | 46 |
| 34 of 46 dated postings were published in the last 14 days | High | 46 |
| Only 4 of 46 postings disclose usable pay (9%), so **no salary band is stated** | Low | 4 |
| Skills found in snippets: SQL, Power BI, Azure and others, but only 10 of 46 postings yielded any skill | Low | 10 |

Two more things the briefs do that a plain summary would not:

- **Texas run:** 78 postings carried Adzuna's *predicted* salaries. They were excluded rather than counted as disclosed pay, and one employer holding 31% of postings was flagged as a possible skew on skills, locations and pay.
- **Every brief** ends with run notes: the original request, the questions asked and answers given, search terms, API calls, raw versus unique postings, assumptions, limitations, warnings, and the exact method behind each confidence tag.

Both samples are real runs against the live API: [`samples/clear_request/`](samples/clear_request) and [`samples/ambiguous_request/`](samples/ambiguous_request) (the latter includes `clarification.json` with the question asked and the answer given).

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| **The model proposes, code decides.** Statistics, confidence tags, the outlook rating and every finding are computed in Python. | Output quality depends on numbers that trace to postings. A model asked to "analyse 200 postings" will approximate. | The wording is less free-form than a model-written report. |
| **Number-grounding guard.** Any number above 10 in model text must appear in the facts, the outlook basis or the limitations. Otherwise the text is replaced with deterministic wording and the event is logged. | Stops invented or miscalculated figures from reaching a client. | A correct but unlisted number is also rejected; the fallback sentence is plainer. |
| **Predicted salaries are excluded.** Adzuna flags estimated pay with `salary_is_predicted`. | Counting estimates as disclosure would show near-100% pay transparency in the US sample, when only 8 to 20% was real. | Fewer data points and lower stated confidence. |
| **No salary band under 5 usable salaries; quoted bands with Low confidence are labelled "indicative only" and never repeated in advice.** | A median of three postings is not a benchmark. | The brief sometimes says "we do not know", which is the point. |
| **Skills ranked by distinct employers, then by postings.** | One employer's templated postings once made "Machine Learning" the top skill for software engineers in Texas. | Understates a skill that genuinely dominates one large employer. |
| **Broadening never alters role, location or seniority.** | Silently changing the question would make the answer unusable. | Fewer extra postings; adjacent roles are tagged `broadened` and cap confidence at Low when they outnumber exact matches. |
| **Model chooses queries, code owns the budget.** | Keeps tool calling real while bounding cost and drift. | Less autonomy than an open-ended agent loop. |
| **Errors returned as data.** The tool never raises. | One failed call must not crash a run; the graph can disclose it. | Callers must check `ok`. |
| **Every loop is bounded.** Two broadenings, two clarification rounds, three LLM attempts per call, capped queries and pages. | An agent that can loop forever will eventually do so. | Hard stops can end a search before it is exhaustive. |
| **A deterministic fallback behind every LLM step.** | The pipeline still produces a valid, honest brief if the model fails. | Fallback output is plainer. |

### Prompts

One prompt per job, in [`app/prompts/`](app/prompts): `intake.py` (request understanding and clarification), `planner.py` (search planning), `fetch.py` (tool calling), `skills.py` (skill extraction), `brief.py` (narrative). Each defines the model's role, input, output schema, hard constraints, and what to do with missing data. All structured outputs go through Pydantic with a bounded retry: primary model twice, then a fallback model once.

### Confidence rules

| Insight | High | Medium | Low |
|---|---|---|---|
| Volume, recency, employers, locations | 20+ supporting postings | 8 to 19 | fewer than 8 |
| Compensation | 30+ usable salaries | 15 to 29 | fewer than 15; capped at Medium when under 25% of postings disclose pay; no band below 5 |
| Skills | never (descriptions are snippets) | at most | fewer than half of postings yield any skill |
| Any result where broadened matches outnumber exact matches | never | never | always |

Hiring outlook is a transparent demand-side rule: fewer than 8 exact-title postings means *Hard to fill*; 12 or more distinct employers means *Competitive*; otherwise *Favourable*. It is labelled a proxy in every brief, because the data has no candidate-supply side.

### Salary pipeline

Adzuna sends no pay period, so figures are assumed annual. A value is re-read as monthly (×12) or hourly (×2080) only when the annual reading is implausible for the currency and the converted value is plausible. A range is kept only if **both ends** are plausible and the high end is at most 5× the low end, so a mixed-scale posting cannot stretch the band. Missing pay is never treated as zero. Statistics use per-posting midpoints with linear-interpolation percentiles (median and middle 50%).

### Deduplication

Pass 1 removes exact duplicates by source ID or canonical URL. Pass 2 removes reposts with the same normalised title, employer and location **and** the same description snippet. Same title and employer with a different snippet is kept as a separate vacancy, because two openings can legitimately share a title.

## Reliability

| What goes wrong | What the agent does |
|---|---|
| API timeout or connection error | 3 attempts with backoff, then records the error, continues with what it has, and discloses it. No broadening (it cannot help). |
| Rate limit (HTTP 429) | Same retry policy; if it persists, stops further calls and discloses. |
| Bad credentials (401/403) | Stops at once with a clear message and a safe exit. |
| Empty results or a niche role | Broadens up to twice (wider date window, related titles), then reports honestly, usually *Hard to fill* with Low confidence. |
| Malformed LLM output | Primary model twice, fallback model once, then a deterministic fallback (planner: the user's role only; skills: vocabulary scan; brief: computed wording). |
| Model invents a number | Rejected by the grounding guard, replaced, logged. The rejected figure never appears in the report. |
| Vague or empty answer to a clarifying question | At most two rounds, then proceeds with a recorded assumption. |
| Missing or malformed posting fields | Normalised to `None`; one bad record is skipped and counted, never fatal. |
| More than 200 postings | Skill extraction runs in batches of 100 and merges per-posting sets, so nothing is truncated or double counted. Tested with 450 postings. |

## Testing

```bash
python -m pytest -v        # 33 tests, deterministic, no network, no API keys
```

The LLM and the jobs API are faked, while the graph, `interrupt()`, the checkpointer and the resume are real. Coverage includes: clear and ambiguous requests, pause and same-thread resume (with a check that nothing was fetched before the pause), sufficient and insufficient postings, broadening and the retry cap, round-robin title coverage, duplicates and reposts, missing and mixed-period salaries, mixed-scale ranges, predicted salaries, skill alias merging, 450-posting batching, timeout, rate limit and auth errors, malformed LLM output, ungrounded numbers, low-confidence pay never recommended as a figure, and JSON and Markdown describing the same brief. A test guard blocks real network and LLM calls from ever running by accident.

## Project layout

```
talent-market-scout/
├── run.py                    CLI: runs the graph, handles pause and resume, saves outputs
├── app/
│   ├── graph.py              StateGraph, conditional edges, MemorySaver
│   ├── state.py              typed AgentState with append reducers
│   ├── nodes.py              the nine nodes plus safe exit
│   ├── schemas.py            Pydantic models: ParsedRequest, SearchPlan, MarketBrief, ...
│   ├── llm.py                structured output with bounded retry and fallback model
│   ├── tools.py              Adzuna @tool: retries, timeouts, 429 handling, cache
│   ├── mock_jobs.py          labelled test data (never implicit)
│   ├── normalization.py      cleaning of titles, companies, locations, dates, salaries, URLs
│   ├── deduplication.py      two-pass dedupe with merged-id traceability
│   ├── salary.py             period inference, plausibility checks, percentiles
│   ├── skills.py             alias map, vocabulary scan, batched LLM extraction
│   ├── analysis.py           demand, confidence, outlook, facts, limitations
│   ├── report.py             grounding guard, brief assembly, Markdown renderer
│   ├── config.py             thresholds and settings (env-overridable)
│   └── prompts/              one prompt module per job
├── tests/                    33 tests (hitl, pipeline, analysis)
├── scripts/                  smoke tests for the API and the model, coverage probe
├── samples/                  two real runs: brief.json, brief.md, clarification.json, run_log.json
├── assets/                   README graphics
├── WRITEUP.md                one-page architecture and honest self-assessment
└── .env.example
```

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | none | Adzuna credentials |
| `GOOGLE_API_KEY` | none | Gemini credentials |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | primary model |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.5-flash` | used once if the primary returns invalid output twice |
| `USE_MOCK_JOBS` | `false` | labelled mock postings for offline demos |
| `TARGET_POSTINGS` | `100` | stop paging once an attempt collects this many |
| `MAX_PAGES_PER_QUERY` | `2` | pages per title query |

Fixed thresholds (minimum postings 15, two retries, two clarification rounds, 100-posting batches, 14-day recency window, minimum 5 salaries for a band) live in [`app/config.py`](app/config.py).

## Assessment checklist

| Requirement | Where |
|---|---|
| Explicit `StateGraph` with typed state | `app/state.py`, `app/graph.py` |
| `interrupt()` pause resumed with `Command(resume=...)` | `clarify_request`, `run.py`, `tests/test_hitl.py` |
| Checkpointer, same-thread resume | `MemorySaver` in `build_graph` |
| Conditional edges for both decisions | `route_after_assess`, `route_after_dedupe` |
| Jobs API as a `@tool` bound to the model | `app/tools.py`, `_pick_queries` in `app/nodes.py` |
| Structured output through Pydantic | `app/schemas.py`, `app/llm.py` |
| Dedupe, batching above 200 postings, fallback model | `deduplication.py`, `skills.extract_skills`, `llm.structured_call` |
| Demand, pay and skills analysis with confidence tags | `analysis.py`, `salary.py`, `skills.py` |
| Edge cases: rate limits, timeouts, sparse or messy data | [Reliability](#reliability) and the test suite |
| Two sample runs, write-up | `samples/`, `WRITEUP.md` |

## Honest limitations

- **Skills come from truncated snippets.** Adzuna returns about 500 characters of each description, so skill counts are lower bounds. Confidence is capped and the brief says so.
- **Pay transparency varies a lot.** Only about 9% of the Bangalore sample disclosed usable pay, and most US salaries on Adzuna are estimates. The agent reports "no band" instead of guessing.
- **Volume is a lower bound.** Fetching is capped (typically 100 to 150 raw postings per run). The brief states how many matches the API reported against how many were fetched.
- **The outlook is a demand-side proxy.** It has no candidate-supply data and tends toward *Competitive* in large markets. It is auditable, not a labour-market model.
- **Concentration can skew results.** A single employer with templated postings can distort skills, locations and pay. It is flagged and skills are ranked by distinct employers, but pay statistics still weigh postings rather than employers.
- **Relevance is title-keyword based.** Cheap and explainable, but it can miss unusual titles, and similar postings with different text count as separate vacancies.
- **`MemorySaver` is in-process.** A paused run cannot survive a restart. Skill batches run sequentially.
- **Command-line only.** There is no web UI and no deployment.

## Roadmap

1. A second `interrupt()` to approve or edit the search plan before any API call.
2. A persistent checkpointer (SQLite or Postgres) so a paused run survives restarts.
3. `Send`-based parallel batch analysis.
4. Full job descriptions from the source pages where terms allow, to fix the snippet limit on skills.
5. Per-employer weighting for pay and skills.
6. A labelled evaluation set for the planner and skill extraction.
7. A small web UI that handles the pause, and a LangGraph Store to remember currency and seniority preferences.

---

<div align="center">

Built by **[Ayush Upadhyay](https://github.com/A-yushupadhyay)** as a three-day take-home engineering assessment.

<sub>Job data provided by <a href="https://www.adzuna.com">Adzuna</a>.</sub>

</div>