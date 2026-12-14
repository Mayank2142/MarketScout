# Talent Market Scout

**[Open the hosted reviewer workspace](https://marketscout-review.arket--cout--gent.workers.dev/)** · [Independent review form](https://marketscout-review.arket--cout--gent.workers.dev/labels/) · [Deployment and recovery](docs/cloudflare-reviewer.md)

The public HTTPS service hosts private, account-bound decision rooms. The review form processes a supplied evaluation file in the browser. Use the local application below for live Adzuna research. No private briefs or provider credentials are deployed.

Talent Market Scout turns a hiring request into a saved market brief backed by job postings. It clarifies missing scope, searches the approved market, and reports observed demand, advertised pay, and verified skill mentions. Every measurable finding can be traced to its supporting sample.

![Market Scout workspace with the interactive Demand, Pay and Skills layers](docs/screenshots/workspace.png)

[Quick start](#quick-start) · [Assessment setup](docs/assessment-run.md) · [Architecture](#architecture) · [Tech stack](#tech-stack) · [Screenshots](#screenshots) · [Repository structure](#repository-structure) · [Verification](#verification) · [India and Adzuna](docs/india-depth.md)

## What you can do

See the [release audit](docs/release-audit.md) for the phase-by-phase checks, rollback results and limits on public use. You can [save and reopen a private comparison memo](docs/decision-board.md) using a local JSON file. The app checks the original markets and evidence before restoring your notes.

- **[Review a hiring decision](docs/team-review.md).** Open **Projects**, select a project and choose **Decision room**. Write a separate memo, cite its sections, and record decisions. An enabled HTTPS workspace can grant viewer or editor access and issue expiring, account-bound links. Saved briefs and project notes remain private.

- **[Explore the Signal lab](docs/signal-lab.md).** Open a saved brief and choose **Signal lab**. Inspect related catalog roles, trace skill pairs to postings, and label borderline title matches or possible reposts privately. Watchlists flag unusual changes after five comparable prior weeks. Classifier experiments run offline only. Forecasts remain disabled.

- **[Track a market over time](docs/watchlists.md).** Select **Track market** on a brief or **Watchlists** on the research desk. Add a saved search from a different date to follow posting counts, supported pay and required skills. Review local alerts and see gaps or overlapping postings. Capture live searches manually.

- **[Search multiple cities](docs/multi-market.md).** Preview a role across up to three Indian cities. Approve the plans together, follow each city in the queue, stop individual searches and compare available briefs. The cities share one attempt budget.

- **Organize research in [private projects](docs/projects.md).** Open **Projects** on the research desk or use **Ctrl/⌘ K**. Pin markets and citations from saved briefs, inspect postings and compare two or three markets.
- **[Ask my markets](docs/ask-my-markets.md).** Select up to three briefs on a project board. Ask “How many ads require both SQL and Python?” or “Show Python requirements.” Open the cited posting or pin its source finding. Questions use saved evidence locally and consume no provider credits.
- **[Review a job description](docs/job-description-studio.md).** Open the studio on a project, paste the role or use the example, then confirm skill requirements. Test one change against an attached market and prepare an editable role brief, intake questions and manager memo. Only **Save private copy** stores the draft on the server.
- **Explore the [evidence and decision board](docs/decision-board.md).** Filter individual postings, inspect employer concentration and skill overlap, and open **Why this figure?** for calculation details. Export a decision memo in Markdown or JSON, or print it with human notes kept separate.
- **Shortlist Indian cities.** Choose up to three cities, then fill one search at a time with role aliases, seniority, work mode, date window and optional INR. The picker asks before replacing an edited request.

- **Start, clarify, and resume a market search.** An ambiguous request pauses before retrieval. Open it from **Saved briefs → Needs input** and continue on the same run ID. Recover an accepted browser action from its run page after a server restart.
- **Review the search plan before retrieval.** Inspect the proposed titles, geography, filters, posting target, and time window. A role or location edit keeps the other saved filters and creates a fresh approval. Approved limits apply to every expansion and appear in Run Notes.
- **Inspect and export a brief.** Follow findings back to postings, sample sizes, confidence and caveats. The dashboard and both export formats withhold unsupported median and quartile figures. Posting-level pay remains available in the evidence view.
- **Find and compare earlier research.** Search completed and partial briefs by role, location or run ID. See why each search stopped and which figures support a direct comparison.
- **Remember a default report currency.** Save or clear it under **Settings**. Each account’s setting persists across runs. An explicit currency in a hiring request takes precedence for that run.
- **Ask the brief a question.** Get answers from saved findings with links to evidence. Live briefs offer optional Gemini-assisted selection of relevant findings.
- **Explore the interface in 3D.** The desktop instrument has separate Demand, Pay and Skills layers. Reports also have data-driven coverage tiles that open the matching evidence. Mobile, reduced-motion and non-WebGL browsers use a static hero.
- **Choose a workspace.** Run locally for private research or use an authorized single-host workspace with accounts, run ownership and daily allowances.

## Quick start

**Reviewing the Joveo assessment?** Follow the [Gemini and Adzuna setup](docs/assessment-run.md). Default searches use live Adzuna data with local rules. Assessment mode requires explicit model-transfer clearance and Gemini credentials. The [public samples](samples/README.md) document earlier OpenAI runs. The [assessment guide](docs/assessment-run.md#verify-what-ran) explains how to check Gemini receipts and reproduce the pay and skill tests offline. Current private provider evidence stays outside Git.


Use Python **3.11–3.14**, [uv](https://docs.astral.sh/uv/getting-started/installation/), and Node.js **22.13+**. Run these commands from a terminal. On Windows, use `npm.cmd` if PowerShell blocks `npm.ps1`.

```sh
git clone https://github.com/Mayank2142/MarketScout.git
cd MarketScout
uv sync --locked
npm --prefix frontend ci
npm --prefix frontend run fonts
npm --prefix frontend run build
uv run --locked python -m uvicorn scout.api:app --host 127.0.0.1 --port 8765 --no-proxy-headers
```

Open the [local workspace](http://127.0.0.1:8765/). **Adzuna is the only jobs provider.** Before starting the server, copy `.env.example` to `.env` and set `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. Restart after any configuration changes. A search uses real API credits. Missing credentials leave retrieval disabled.

- Search `Data Analyst, Bangalore` directly or try `Engineer, Texas` and clarify the role and city. Select **Review search plan** to inspect the queries before retrieval.
- Browse [147 Indian roles across 38 cities](docs/india-depth.md) by title, alias or skill. Delhi NCR is a separate, explicit search scope.
- Open **Hindi / Hinglish** and preview `Gurgaon mein finance analyst ki jobs dikhao` locally. Confirm the English draft and review the plan. Previewing makes no jobs calls.
- Inspect flagged salary changes and possible reposts in the report. Similar ads with distinct IDs and URLs remain separate.

The CLI uses the same live workflow. Replace `RUN_ID` with the returned ID.

```sh
uv run --locked python -m scout.cli --live run --request "Data Analyst, Bangalore"
uv run --locked python -m scout.cli --live export RUN_ID --format md
```

Use `run --review-search-plan` to pause before retrieval and `review-plan RUN_ID --interrupt INTERRUPT_ID` to approve it. Add `--role` or `--location` to revise that part of the plan while retaining the other filters.

### Configuration and data

Copy [`.env.example`](.env.example) to a private `.env` for live searches. Set the provider credentials on the server. Review the [evidence and permissions contract](docs/evidence-and-permissions.md) before enabling model transfer. Synthetic jobs are restricted to offline pytest.

| Setting | Purpose |
| --- | --- |
| `GEMINI_API_KEY` | Server-only key for live intake, tool selection, review, optional translation and brief questions. |
| `GEMINI_MODEL` | Configured chat model. The example uses `gemini-3.5-flash-lite`. |
| `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` | Live job search credentials. |
| `ADZUNA_COUNTRIES` | Allowed provider markets. The default list is `us,gb,in`. |
| `SCOUT_ASSESSMENT_MODE` | Set to `1` to block fallback to local search when Gemini review is unavailable. Defaults to `0`. |
| `SCOUT_ADZUNA_MODEL_TRANSFER` | Defaults to `0`. Set to `1` only after confirming permission to send Adzuna evidence to the model. With transfer disabled, live searches use local catalog intake, deterministic title review and explicit pay checks. Gemini evidence review and AI answers require clearance. Saved reports and local question matching work without it. |
| `SCOUT_DATA_DIR` | Optional web data directory. Use a separate private directory per server. |
| `SCOUT_SHARED_ORIGIN` | Enables shared mode at an exact HTTPS origin. See the [shared workspace setup](docs/shared-workspace.md) for account provisioning and limits. |

### Assessment mode

Use [the reviewer instructions](docs/assessment-run.md) to verify the complete Gemini and Adzuna workflow. The standard configuration uses local rules and makes no Gemini calls for the search. Setting a model key by itself does not authorize transfer.

With permission to send the posting snippets to Gemini, configure `GEMINI_API_KEY` and `SCOUT_ADZUNA_MODEL_TRANSFER=1` privately. Set `SCOUT_ASSESSMENT_MODE=1` before starting the web server to require model-assisted searches. The CLI equivalent is `--live --assessment`. Missing permissions or credentials block these searches. The browser identifies the analysis mode before submission. Run Notes identify successful selections and review responses separately from provider attempts.

```sh
uv run --locked python -m scout.cli --live --assessment run --request "Data Analyst, Bangalore"
uv run --locked python -m scout.cli --live --assessment run --request "Engineer, Texas"
```

The local parser combines supported catalog occupations with Indian markets, US city and state pairs, or UK cities with a country qualifier. It asks for missing information outside this coverage. The model-assisted path can resolve a broader range of occupations. Recommendations distinguish explicit skill requests from incidental mentions and keep unsupported salary ranges hidden.

### Gemini setup

Create a [Gemini API key](https://aistudio.google.com/apikey) and set `GEMINI_API_KEY` in the private server `.env`. Restart the server. The default is [Gemini 3.5 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite). The adapter uses the native [GenerateContent REST API](https://ai.google.dev/api/generate-content) with structured JSON and validated function proposals. Only the application executes approved job searches. No OpenAI key or fallback is used.

In a live project, choose **Translate to English with Gemini** to preview an English question. Only the question is sent for translation. Review the result and select **Use translation**, then **Ask markets**. Regular project answers are computed locally. Fixture projects never send language requests. Each translation or AI-assisted brief question consumes one model attempt and may incur provider charges.

Existing exports and sample results keep their original model provenance. Runs with a different model configuration cannot resume under Gemini. Start a separate run or a new [study baseline](docs/market-study.md). Gemini integration tests use mocked HTTP responses. Historical benchmark scores do not evaluate Gemini.

Run one server process per data directory. Keep the action journal, evidence and checkpoint databases together for recovery. Saved local live briefs can be read and exported when provider credentials are unavailable.

## Architecture

```mermaid
flowchart TD
    Browser["React workspace"] -->|"Same-origin /api/v1"| API["FastAPI boundary"]
    API --> Watches["Private watchlists and alerts"]
    Watches -->|"Authorized captures"| Trends["Historical sample checks"]
    API -->|"Commit action before HTTP 202"| Journal[("SQLite action journal")]
    Journal -->|"Claim or recover"| Worker["Fair queue with leases<br/>One active action per source"]
    API -->|"Library, findings, evidence and exports"| Evidence[("SQLite evidence and briefs")]
    API -->|"Reauthorize selected reports"| Decision["Decision memo and pairwise comparisons"]
    Decision -->|"Read published figures"| Evidence
    API -->|"Account and membership check"| ReviewRoom["Decision memo, discussion and expiring links"]
    ReviewRoom --> Projects
    API -->|"Owner-scoped projects, notes and references"| Projects[("projects.db")]
    API -->|"Ask this brief"| Assistant["Saved-brief assistant"]
    API -.->|"Shared mode"| Accounts[("SQLite accounts, sessions and quotas")]
    API -->|"Load and save report defaults"| Preferences[("Account-scoped LangGraph Store")]
    Accounts -.- Journal
    Worker --> Workflow["RunService + LangGraph"]
    CLI["Python CLI"] --> Workflow
    Workflow <-->|"Clarification, search-plan approval and recovery"| Checkpoints[("SQLite graph checkpoints")]
    Workflow -->|"Send up to two review batches"| Review["Posting review and deterministic merge"]
    Review -->|"Commit verified posting records"| Evidence
    Workflow <-->|"Store pages, reviews and findings"| Evidence
    Workflow -->|"Bounded job retrieval"| Jobs["Adzuna"]
    Workflow -.->|"Authorized model-assisted searches"| Gemini["Gemini"]
    Assistant -->|"Finding catalogue"| Evidence
    Assistant -.->|"Opt-in evidence selection"| Gemini
```

1. Intake resolves the requested role and location. Clarification saves a resumable checkpoint before any jobs calls.
2. An opt-in approval checkpoint shows the search boundaries before the first jobs call. The graph validates selected arguments against those boundaries on every round.
3. The graph deduplicates each fetched page and can review two batches concurrently with LangGraph `Send`. It merges validated results by posting ID before deciding whether to fetch another page.
4. Python computes metrics from the accepted sample. Pay comparability, search coverage, missing data, and partial outcomes are stored with the report.
5. The browser and CLI reuse the saved report and evidence. The assistant selects only supported findings from the requested brief, so its answer can use the stored figures and caveats.

Shared mode uses HTTPS sessions, scopes reads and writes to each account's runs, and persists both per-account and workspace provider allowances. Ownership, admission quota and the accepted action commit together. [API and component notes](docs/frontend-migration.md) · [Shared workspace setup](docs/shared-workspace.md) ·

### API overview

Open the [OpenAPI contract](http://127.0.0.1:8765/api/openapi.json) after starting the local server. The following routes use the `/api/v1` prefix. `{source}` is `live`, and `{format}` is `md` or `json`.

| Operation | Routes |
| --- | --- |
| [Project boards](docs/projects.md) | `GET` or `POST /projects`, `GET` or `PATCH /projects/{id}`, `POST /projects/{id}/open` |
| Markets and citations | `POST /projects/{id}/runs`, `DELETE /projects/{id}/runs/{run_id}`, `POST /projects/{id}/pins` |
| Translation preview | `POST /projects/{id}/translate` with `question` (live projects only) |
| [Ask my markets](docs/ask-my-markets.md) | `POST /projects/{id}/questions` with `question` and 1–3 distinct `run_ids` |
| [Job description studio](docs/job-description-studio.md) | `GET /studio/vocabulary`, `GET /projects/{id}/studio/markets/{run}` |
| Private working copy | `GET` or `POST /projects/{id}/studio`, `DELETE /projects/{id}/studio/{version}` |
| Session and capabilities | `GET /session`, `POST /session`, `POST /session/end`, `GET /settings` |
| Currency preference | `GET /settings/preferences`, `POST /settings/preferences` |
| India request preview | `GET /discovery`, `POST /live/discovery` with `question` and `use_gemini` |
| Possible reposts and conflicting pay | `GET /live/runs/{run_id}/duplicates?offset=0` |
| Decision rooms and incoming memberships | `GET /reviews`, `GET` or `POST /reviews/{project}`, `POST /reviews/open` |
| Health, readiness and operator metrics | `GET /health`, `GET /ready`, `GET /operations` |
| Signal lab and private reviews | `GET /live/runs/{run_id}/signals`, `POST /live/runs/{run_id}/signals/review` |
| Start and follow a run | `POST /{source}/runs` with optional `review_search_plan`, `GET /{source}/runs/{run_id}` |
| Preview and approve city plans | `POST /{source}/batches/preview`, `POST /{source}/batches` |
| Inspect the account queue | `GET /{source}/queue` |
| [Watchlists](docs/watchlists.md) | `GET/POST /watches`, `GET /watches/{id}/captures`, `PATCH/DELETE /watches/{id}` |
| Review alerts | `GET /alerts`, `POST /watches/{id}/review` |
| Continue or stop a run | `POST /{source}/runs/{run_id}/resume`, `/plan`, `/cancel`, `/recover`, `/stop` |
| Find reports or paused runs | `GET /{source}/library` with optional `q`, `before` cursor and `view=briefs` or `view=needs_input` |
| Read a brief or ask a question | `GET /{source}/runs/{run_id}/brief`, `POST /{source}/runs/{run_id}/questions` |
| Compare two saved briefs | `GET /compare` with left and right sources and run IDs |
| Compare two or three briefs and export a decision memo | `POST /decision/{kind}` where kind is `preview`, `md`, `json` or `print` |
| Inspect or export saved evidence | `GET /{source}/runs/{run_id}/evidence/{finding_id}`, `GET /{source}/runs/{run_id}/export/{format}` |

Browser mutations use JSON and the `X-Scout-Request: 1` header. The background run routes return `202 Accepted` after saving the action. The status endpoint can return `activity.recoverable` with a null `run` when the worker stopped before the first graph checkpoint.

## Tech stack

| Layer | Tools |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, React Router, TanStack Query, Zod |
| UI, motion and visualization | Tailwind CSS, Radix UI, Recharts, Three.js, React Three Fiber, Drei, Motion, GSAP |
| API and CLI | Python, FastAPI, Uvicorn, Pydantic, HTTPX |
| Agent workflow | LangGraph, LangChain tools, Gemini function calling and structured outputs |
| Jobs and persistence | Adzuna API, SQLite evidence and checkpoints, SQLite-backed LangGraph Store |
| Reviewer hosting | Docker Compose, Caddy and one Uvicorn worker with persistent SQLite |
| Build and testing | uv, npm, Ruff, pytest, ESLint, Vitest, Playwright, axe, GitHub Actions |

The font setup fetches Satoshi from Indian Type Foundry. Geist and Geist Mono are installed from Fontsource. [Satoshi](https://www.fontshare.com/fonts/satoshi) · [Fontshare license](https://www.fontshare.com/licenses/itf-ffl)

## Screenshots

Historical offline test captures illustrate report layouts. The application now accepts only live Adzuna searches.

### Market brief

![Denver data analyst fixture with supported advertised pay, recommendation evidence and a provisional outlook](docs/screenshots/market-brief.png)

### Side-by-side comparison

![Bengaluru and Austin fixture comparison showing search coverage and why pay differences are unavailable](docs/screenshots/market-comparison.png)

## Repository structure

```text
MarketScout/
├── src/scout/
│   ├── api.py, web_runtime.py     HTTP API and background actions
│   ├── batches.py                 City plans, attempt budgets and queue view
│   ├── run_journal.py             Durable admission, fair dispatch and recovery
│   ├── cli.py                    Terminal workflows and exports
│   ├── graph.py, service.py      Agent graph, checkpoints and run lifecycle
│   ├── intent.py                 Shared filter parsing, source wording and jurisdiction suffixes
│   ├── search.py, adzuna.py      Approved queries, retrieval and provider adapter
│   ├── analysis.py, metrics.py   Evidence review and deterministic calculations
│   ├── report.py, render.py      Brief composition and export rendering
│   ├── evidence.py, schema.sql   SQLite evidence and reporting storage
│   ├── brief_questions.py        Grounded questions about one saved brief
│   ├── library.py                Owner-scoped list of reports and paused runs
│   ├── projects.py               Project metadata, market links and citation digests
│   ├── watches.py                Private watch references and reviews
│   ├── signals.py                Related roles, evidence-backed connections and review cases
│   ├── shadow.py                 Offline classifier evaluation on authorized numeric features
│   ├── trends.py                 Longitudinal quality gates, overlap checks and alert rules
│   ├── decision.py               Pairwise comparisons and decision memo rendering
│   ├── shared.py                 Accounts, sessions, ownership and daily allowances
│   └── evaluate_questions.py     Saved-brief question evaluation
├── frontend/
│   ├── src/pages/                Workspace, projects, run, library, comparison and settings
│   ├── src/features/             Search, clarification, plan approval, activity and reports
│   ├── src/components/three/     Opt-in 3D instrument
│   ├── e2e/                     Browser workflows and visual checks
│   └── scripts/                  Font setup and poster rendering
├── tests/                        Python workflow, metrics, API and account tests
├── benchmarks/                   Frozen synthetic assistant evaluation briefs and questions
├── samples/                      Two audited live briefs and their conversations
├── docs/                         Technical guides, quality checks and screenshots
├── ops/                          Caddy profiles and historical deployment examples
├── .github/workflows/checks.yml  Locked tests, build and Chromium workflows
├── .env.example                  Server configuration template
├── pyproject.toml                Python package and tooling configuration
└── uv.lock                       Locked Python dependencies
```

## Shared use and recovery

See the [decision room and recovery guide](docs/team-review.md) for membership roles, operator metrics, environment profiles, backup and restore commands, and measured localhost HTTPS results. Public links are disabled. Reviewer and staging profiles cannot perform live searches. The offline load exercise is separate from normal operation.

## Known limitations

- One jobs provider supplies an observed sample within search and provider limits. Snippet length, missing dates, and unclear work arrangements can reduce usable coverage.
- Market checking uses request text and supported aliases. There is no global city registry. Review the proposed market when a name could refer to more than one jurisdiction. A city match requires locality evidence. Mandatory office attendance and temporary remote arrangements can disqualify an otherwise remote-looking listing.
- Run Notes distinguish approved queries, those with retrieved pages and those with verified exhaustion. Early target stops and incomplete coverage limit numeric comparisons. Historical briefs without these counts can still be inspected side by side.
- A brief explains which pay evidence is missing and what to verify before setting an offer. Location-specific rates, inclusive packages and unclear paid schedules are checked before annualization. [Examples and review limits](docs/quality-validation.md#reading-the-recommendations)
- Pay benchmarks require comparable annual base-pay in the same currency. A thin sample can still support demand or skill findings while withholding pay estimates.
- One host executes one action per source. Up to ten actions can wait across the workspace, three per account. A full queue returns HTTP 429 before charging admission. [Shared pilot results](docs/shared-pilot-results.md)

## Report accuracy and revisions

- **Location and scope.** The graph checks city, state and country separately, including `Austin TX USA`, `London (UK)` and `Portland ME`. Each dispatched page must match the resolved market. Checks cover conflicting provider locations, excluded cities and incompatible residency clauses. A reply offering two markets can trigger another question. A correction such as “Austin, TX. Actually use Dallas, TX.” must support Dallas before a query proceeds. Indirect replies such as “the capital of Texas” require a city. A known city such as Austin can complete Texas. For an unfamiliar short reply, give both city and state. Use “statewide” to confirm the wider market. Unresolved replies pause again and stop after two clarification rounds.
- **Filters.** “Past 4w, office only, all figures to be in GBP” keeps the 28-day limit, onsite filter and reporting currency through plan edits. A four-day work week and two days in the office do not limit posting age. Calendar months, business-day and quarter requests prompt for a rolling period. For “yesterday only” the agent asks for a rolling period. “Report all salaries in INR” selects comparable INR amounts, without conversion. Run Notes show the source and matched wording of explicit filters and explain corrections to model suggestions.
- **Corrections and eligibility.** A correction like “Austin, TX. Sorry, Dallas, TX.” supersedes Austin. If the proposed search still uses Austin, the agent asks again before contacting Adzuna. A posting that excludes the requested state, temporarily allows remote work or requires office visits cannot establish fully remote demand. [Decision checks](docs/quality-validation.md#qualifiers-and-evidence-checks)
- **Pay.** At USD 50/hour, both `Hours: 30 per week` and `30 h/wk` give USD 78,000 over 52 weeks. At 40 paid weeks the same schedule gives USD 60,000. The parser accepts written counts such as “forty-six paid weeks”. When weekly hours are written in words, an explicit paid duration is required. USD 8,000 per month paid for half the year yields USD 48,000. The evidence table shows the month count used. A rate list such as “USD 90,000 for Dallas. USD 75,000 for Austin.” stays out of the benchmark until one applicable rate can be verified. Recognized seasonal limits and inclusive packages trigger exclusions when the verifier cannot establish annual base pay. Check the original listing before quoting figures, especially when pay differs by city. A closed base-pay range contributes its midpoint. A floor, ceiling, unresolved choice of rates or unclear schedule counts as disclosure only. The labeled 2,080-hour assumption applies only to full-time hourly listings without schedule evidence. Even one such assumption limits the benchmark to directional use. A monthly rate paid for a single quarter uses three months. The evidence table explains exclusions for unresolved schedules, location-specific rates and inclusive packages. Five comparable observations are needed for a benchmark. [Supported-pay example](docs/pay-evidence-fixture.md)
- **Skills.** The verifier checks the vacancy, candidate, seniority, negation and surrounding clause for both model and local proposals. The brief shows distinct posting counts. The verifier checks adjacent sentences for exceptions such as “This does not apply to junior applicants.” Historical and conditional requirements should remain mentions. Unfamiliar wording or truncated excerpts can still conceal an exception. “SQL is not mandatory, but preferred” supports a preference. “SQL required, but only for senior hires” cannot justify screening junior hires. Confirm a single posting’s preference with the hiring manager before using it to screen candidates.
- **Sparse searches.** The approved catalog supplies occupation-specific variants across markets. Run Notes explain missing alternatives, restricted plans and fixed date limits. [Verification and limitations](docs/quality-validation.md#assessment-regression-checks)
- **Saved reports.** [Recheck an older report offline](docs/assessment-run.md#recheck-a-saved-report-offline). The default report, assistant, comparison, evidence and exports use the latest verified revision. Rechecking a report keeps its original postings. Start a new search if the market or eligible population was wrong. Revision zero preserves the original. Rechecking leaves all provider records intact.

### Check the assessment edge cases

```sh
uv run --locked python -m pytest -q tests/test_market_decisions.py tests/test_assessment_language.py tests/test_intent_variations.py tests/test_language_challenge.py tests/test_scope_and_evidence.py tests/test_assessment_edges.py tests/test_report_revisions.py
```

The [market decision tests](tests/test_market_decisions.py) check specific amounts, blocked searches and recommendation contents. These offline checks exercise the graph, provider boundary, saved assistant, comparison and exports. [What to inspect and why](docs/assessment-run.md#verify-what-ran) · [Test cases](tests/test_scope_and_evidence.py)

## Verification

The locked Python and frontend suites, production build and Chromium workflows run for pushes to `main` and pull requests. The quality report records the published-sample regression, the historical held-out OpenAI evaluation, and what the live market samples support. [GitHub Actions checks](https://github.com/Mayank2142/MarketScout/actions/workflows/checks.yml) · [Quality report](docs/quality-validation.md)

```sh
uv run --locked ruff check src tests
uv run --locked pytest -q -m "not live"
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run test:e2e
uv run --locked python -m scout.evaluate_questions
```

The browser tests start an isolated offline pytest server without provider credentials. Install Chrome or install Playwright Chromium and set `SCOUT_BROWSER_CHANNEL=bundled`. Synthetic holdouts run only in offline pytest.


## Samples and project notes

These are historical live Adzuna samples with their original model provenance. Keep new private exports outside version control.

| Assessment run | Evidence |
| --- | --- |
| Data Analyst in Bengaluru · direct request | [Brief](samples/clear/brief.md) · [JSON](samples/clear/brief.json) · [Conversation](samples/clear/conversation.md) · [Evidence index](samples/clear/evidence-index.json) |
| Mechanical Engineer in Austin · clarification and resume | [Brief](samples/ambiguous/brief.md) · [JSON](samples/ambiguous/brief.json) · [Conversation](samples/ambiguous/conversation.md) · [Evidence index](samples/ambiguous/evidence-index.json) |

Use the CLI `sample` command to audit and package an existing run. [Sample commands and reliability checks](docs/reliability-and-samples.md)

- [One-page technical write-up](docs/technical-writeup.md) · [Graph state reference](docs/graph-state.md)
- [Shared workspace runbook](docs/shared-workspace.md)
- [Quality validation and measured coverage](docs/quality-validation.md)
- [Personal market study method](docs/market-study.md)
- [Single-host HTTPS and restore pilot](docs/shared-pilot-results.md)
- [Product roadmap](docs/product-roadmap.md)
- [Captioned fixture walkthrough from the assessment release](https://github.com/Mayank2142/MarketScout/releases/tag/v0.1.0)
