# Talent Market Scout

Talent Market Scout turns a hiring request into a saved market brief backed by job postings. It clarifies missing scope, searches the approved market, and reports observed demand, advertised pay, and verified skill mentions. Every measurable finding can be traced to its supporting sample.

![Market Scout workspace with the interactive Demand, Pay and Skills layers](docs/screenshots/workspace.png)

[Quick start](#quick-start) · [Architecture](#architecture) · [Tech stack](#tech-stack) · [Screenshots](#screenshots) · [Repository structure](#repository-structure) · [Verification](#verification) · [Reviewer hosting](docs/reviewer-deployment.md)

## What you can do

- **[Track a market over time](docs/watchlists.md).** Select **Track market** on a brief or **Watchlists** on the research desk. Add a saved search from a different date to follow posting counts, supported pay and required skills. Review local alerts and see gaps or overlapping postings. Weekly scheduling is opt-in for local synthetic searches only.

- **[Search multiple cities](docs/multi-market.md).** Preview a role across up to three Indian cities. Approve the plans together, follow each city in the queue, stop individual searches and compare available briefs. The cities share one attempt budget.

- **Organize research in [private projects](docs/projects.md).** Open **Projects** on the research desk or use **Ctrl/⌘ K**. Pin markets and citations from saved briefs, inspect postings and compare two or three markets. **Load example project** creates two synthetic India briefs without provider credits.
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
- **Choose an operating mode.** Use synthetic fixtures locally, configure live providers for private research, or enable the single-host shared workspace with accounts, run ownership and daily allowances.

## Quick start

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

Open the [local workspace](http://127.0.0.1:8765/) and select **Synthetic fixture**. This mode works without provider credentials.

| Try | What to expect |
| --- | --- |
| `Data Analyst, Austin, Texas` | A saved report with skill findings, pay evidence and both exports. |
| `Senior Data Analyst, Austin, Texas, remote only, past 14 days` | Enable plan review to see the three filters. One synthetic posting qualifies. The report withholds a pay benchmark and shows three exhausted queries. |
| `Engineer, Texas` | A clarification pause. Answer **Mechanical Engineer** and **Austin, Texas** to resume. |
| `Financial Analyst, Mumbai, India` | Inspect financial modeling, Excel and forecasting evidence, with an illustrative annual INR salary band. |
| `Senior C++ Developer, Hyderabad, remote only` | Filter to one posting and see the guard against a thin salary sample. |
| `Product Manager, India` | A nationwide fixture with postings from 32 cities. |
| `Engineer, Gurgaon` | Supply **Civil Engineer** at the pause. The search resumes in Gurugram. |
| `Data Analyst, Denver, Colorado` | A supported pay band from 20 comparable postings, title and skill recommendation evidence, and an explicit below-target explanation. [Reproduction and expected values](docs/pay-evidence-fixture.md) |

Fixtures accept one seniority level, one arrangement (remote, hybrid or onsite), a window of 1–90 days and an optional currency such as `, USD`. Unsupported combinations can prompt for a replacement request. An explicit window stays fixed through title expansion. Use the original Austin request to see the six-posting cohort alongside the single filtered result.

For frontend development, keep the API running and start `npm --prefix frontend run dev`. Open the [Vite workspace](http://127.0.0.1:5173/). The [frontend environment example](frontend/.env.example) shows how to change the proxy target.

Choose **Browse India roles** under the hiring request. Choose one of 32 cities or **All India**, then filter by category or title. Selecting a role fills the editable request. You can also type a request directly. The [India catalog](src/scout/india.py) includes 137 roles across 12 categories spanning software, engineering, finance, product, design, healthcare and more. It recognizes common aliases including SDE, SDET, FP&A Analyst, Bangalore and Gurgaon.

The picker adds `, INR` by default for this request only. Uncheck **Use INR for this search** to use your saved currency. When typing a request, add `, INR` yourself if you have a different currency saved. The app excludes other currencies from pay calculations.

India fixtures use generated employers, skills and annual INR pay. City fixtures have 18 postings across six seniority levels and three work arrangements. Nationwide fixtures include one posting per city. The same illustrative pay scale is used across roles and cities. Use these figures only to test the workflow. Live mode accepts titles beyond the catalog and uses provider evidence for the report.

For terminal use, try the same fixture workflow from the repository root.

```sh
uv run --locked python -m scout.cli --fixture-search run --request "Data Analyst, Austin, Texas"
uv run --locked python -m scout.cli --fixture-search export RUN_ID --format md
```

Use `run --review-search-plan` to pause before retrieval and `review-plan RUN_ID --interrupt INTERRUPT_ID` to approve it. Add `--role` or `--location` to revise that part of the plan while retaining the other filters.

### Configuration and data

Copy [`.env.example`](.env.example) to a private `.env` for live searches. Set the provider credentials on the server. Review the [evidence and permissions contract](docs/evidence-and-permissions.md) before enabling model transfer. Synthetic review works without keys.

| Setting | Purpose |
| --- | --- |
| `GEMINI_API_KEY` | Server-only key for live intake, tool selection, review, optional translation and brief questions. |
| `GEMINI_MODEL` | Configured chat model. The example uses `gemini-3.5-flash-lite`. |
| `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` | Live job search credentials. |
| `ADZUNA_COUNTRIES` | Allowed provider markets. The default list is `us,gb,in`. |
| `SCOUT_ADZUNA_MODEL_TRANSFER` | Defaults to `0`. Set to `1` only after confirming permission to send Adzuna evidence to the model. Full live reports and AI answers about real evidence require this clearance. Saved reports and local question matching work without it. |
| `SCOUT_DATA_DIR` | Optional web data directory. Live runs use the parent folder, and fixture runs use its `search-fixtures/` subfolder. |
| `SCOUT_SHARED_ORIGIN` | Enables shared mode at an exact HTTPS origin. See the [shared workspace setup](docs/shared-workspace.md) for account provisioning and limits. |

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
    Watches -->|"Opt-in local fixtures"| Journal
    API -->|"Commit action before HTTP 202"| Journal[("SQLite action journal")]
    Journal -->|"Claim or recover"| Worker["Fair queue with leases<br/>One active action per source"]
    API -->|"Library, findings, evidence and exports"| Evidence[("SQLite evidence and briefs")]
    API -->|"Reauthorize selected reports"| Decision["Decision memo and pairwise comparisons"]
    Decision -->|"Read published figures"| Evidence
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
    Workflow -->|"Bounded job retrieval"| Jobs["Synthetic fixtures or Adzuna"]
    Workflow -.->|"Structured intake, query selection and review in live mode"| Gemini["Gemini"]
    Assistant -->|"Finding catalogue"| Evidence
    Assistant -.->|"Opt-in evidence selection"| Gemini
```

1. Intake resolves the requested role and location. Clarification saves a resumable checkpoint before any jobs calls.
2. An opt-in approval checkpoint shows the search boundaries before the first jobs call. The graph validates selected arguments against those boundaries on every round.
3. The graph deduplicates each fetched page and can review two batches concurrently with LangGraph `Send`. It merges validated results by posting ID before deciding whether to fetch another page.
4. Python computes metrics from the accepted sample. Pay comparability, search coverage, missing data, and partial outcomes are stored with the report.
5. The browser and CLI reuse the saved report and evidence. The assistant selects only supported findings from the requested brief, so its answer can use the stored figures and caveats.

Shared mode uses HTTPS sessions, scopes reads and writes to each account's runs, and persists both per-account and workspace provider allowances. Ownership, admission quota and the accepted action commit together. The fixture-only reviewer profile uses the same API and adds a Caddy HTTPS proxy and persistent volumes. [API and component notes](docs/frontend-migration.md) · [Shared workspace setup](docs/shared-workspace.md) · [Reviewer deployment](docs/reviewer-deployment.md)

### API overview

Open the [OpenAPI contract](http://127.0.0.1:8765/api/openapi.json) after starting the local server. The following routes use the `/api/v1` prefix. `{source}` is `fixture` or `live`, and `{format}` is `md` or `json`.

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
| Start and follow a run | `POST /{source}/runs` with optional `review_search_plan`, `GET /{source}/runs/{run_id}` |
| Preview and approve city plans | `POST /{source}/batches/preview`, `POST /{source}/batches` |
| Inspect the account queue | `GET /{source}/queue` |
| [Watchlists](docs/watchlists.md) | `GET/POST /watches`, `GET /watches/{id}/captures`, `PATCH/DELETE /watches/{id}` |
| Review alerts or schedule local fixtures | `GET /alerts`, `POST /watches/{id}/review`, `POST/DELETE /watches/{id}/schedule` |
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
| Jobs and persistence | Adzuna API, synthetic job fixtures, SQLite evidence and checkpoints, SQLite-backed LangGraph Store |
| Reviewer hosting | Docker Compose, Caddy and one Uvicorn worker with persistent SQLite |
| Build and testing | uv, npm, Ruff, pytest, ESLint, Vitest, Playwright, axe, GitHub Actions |

The font setup fetches Satoshi from Indian Type Foundry. Geist and Geist Mono are installed from Fontsource. [Satoshi](https://www.fontshare.com/fonts/satoshi) · [Fontshare license](https://www.fontshare.com/licenses/itf-ffl)

## Screenshots

These captures use synthetic fixture data.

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
│   ├── search.py, adzuna.py      Approved queries, retrieval and provider adapter
│   ├── analysis.py, metrics.py   Evidence review and deterministic calculations
│   ├── report.py, render.py      Brief composition and export rendering
│   ├── evidence.py, schema.sql   SQLite evidence and reporting storage
│   ├── brief_questions.py        Grounded questions about one saved brief
│   ├── library.py                Owner-scoped list of reports and paused runs
│   ├── projects.py               Project metadata, market links and citation digests
│   ├── watches.py                Private watch references, reviews and fixture schedules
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
├── ops/                          Caddy profiles and fixture-only container deployment
├── .github/workflows/checks.yml  Locked tests, build and Chromium workflows
├── .env.example                  Server configuration template
├── pyproject.toml                Python package and tooling configuration
└── uv.lock                       Locked Python dependencies
```

## Known limitations

- One jobs provider supplies an observed sample within search and provider limits. Snippet length, missing dates, and unclear work arrangements can reduce usable coverage.
- The agent asks for clarification when the proposed role or market lacks support in the request and answers. A city match requires locality evidence. Mandatory office attendance and temporary remote arrangements can disqualify an otherwise remote-looking listing.
- Run Notes distinguish approved queries, those with retrieved pages and those with verified exhaustion. Early target stops and incomplete coverage limit numeric comparisons. Historical briefs without these counts can still be inspected side by side.
- Pay benchmarks require comparable annual base-pay in the same currency. A thin sample can still support demand or skill findings while withholding pay estimates.
- One host executes one action per source. Up to ten actions can wait across the workspace, three per account. A full queue returns HTTP 429 before charging admission. [Shared pilot results](docs/shared-pilot-results.md)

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

The browser suite starts a loopback server using a separate fixture directory. Use the installed Chrome by default, or install Playwright Chromium and set `SCOUT_BROWSER_CHANNEL=bundled`. For Firefox or WebKit, install that engine and set `SCOUT_TEST_BROWSER`. Run `uv run --locked python -m scout.evaluate_questions --suite holdout --live` to exercise the configured Gemini model on synthetic briefs.

Run `uv run --locked python scripts/benchmark_batch_review.py` to compare the serial and parallel review paths with simulated model latency. [Recorded fixture measurements](benchmarks/parallel-review-fixture.json)

## Samples and project notes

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
