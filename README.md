# Talent Market Scout

Talent Market Scout turns a hiring request into a saved market brief backed by job postings. It clarifies missing scope, searches the approved market, and reports observed demand, advertised pay, and verified skill mentions. Every measurable finding can be traced to its supporting sample.

![Market Scout workspace with the interactive Demand, Pay and Skills layers](docs/screenshots/workspace.png)

[Quick start](#quick-start) · [Architecture](#architecture) · [Tech stack](#tech-stack) · [Screenshots](#screenshots) · [Repository structure](#repository-structure) · [Verification](#verification)

## What you can do

- **Start, clarify, and resume a market search.** Enter a role and location in plain language. An ambiguous request pauses before retrieval, and the saved checkpoint resumes with the same run ID.
- **Inspect and export a brief.** Follow findings back to postings, sample sizes, confidence and caveats. Download the stored report in Markdown or JSON. Advertised pay benchmarks require five comparable annual observations in one currency.
- **Find and compare earlier research.** Search completed and partial briefs by role, location or run ID. Open two side by side and see which figures support a direct comparison.
- **Ask the brief a question.** Get answers from saved findings with links to evidence. Live briefs offer optional OpenAI-assisted selection of relevant findings.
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
| `Engineer, Texas` | A clarification pause. Answer **Mechanical Engineer** and **Austin, Texas** to resume. |
| `Data Analyst, Bengaluru` | A second synthetic market. Open **Saved briefs** and compare it with Austin to see how the app handles different currencies. |

For frontend development, keep the API running and start `npm --prefix frontend run dev`. Open the [Vite workspace](http://127.0.0.1:5173/). The [frontend environment example](frontend/.env.example) shows how to change the proxy target.

For terminal use, try the same fixture workflow from the repository root.

```sh
uv run --locked python -m scout.cli --fixture-search run --request "Data Analyst, Austin, Texas"
uv run --locked python -m scout.cli --fixture-search export RUN_ID --format md
```

### Configuration and data

Copy [`.env.example`](.env.example) to a private `.env` for live searches. Set the provider credentials on the server.

| Setting | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Opt-in live intake, tool selection, review and brief questions. |
| `OPENAI_MODEL` | Configured chat model. The example uses `gpt-4.1-mini`. |
| `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` | Live job search credentials. |
| `ADZUNA_COUNTRIES` | Allowed provider markets. The default list is `us,gb,in`. |
| `SCOUT_DATA_DIR` | Optional web data directory. Live runs use the parent folder, and fixture runs use its `search-fixtures/` subfolder. |
| `SCOUT_SHARED_ORIGIN` | Enables shared mode at an exact HTTPS origin. See the [shared workspace setup](docs/shared-workspace.md) for account provisioning and limits. |

Run one server process per data directory. Keep SQLite evidence and checkpoint files together for restart and recovery. Saved local live briefs can be read and exported when provider credentials are unavailable.

## Architecture

```mermaid
flowchart TD
    Browser["React workspace"] -->|"Same-origin /api/v1"| API["FastAPI boundary"]
    API -->|"Start, resume, cancel, recover"| Worker["Background worker<br/>One active action per source"]
    API -->|"Library, findings, evidence and exports"| Evidence[("SQLite evidence and briefs")]
    API -->|"Ask this brief"| Assistant["Saved-brief assistant"]
    API -.->|"Shared mode"| Accounts[("SQLite accounts, sessions and quotas")]
    Worker --> Workflow["RunService + LangGraph"]
    CLI["Python CLI"] --> Workflow
    Workflow <-->|"Pause, resume and recovery"| Checkpoints[("SQLite graph checkpoints")]
    Workflow <-->|"Store pages, reviews and findings"| Evidence
    Workflow -->|"Bounded job retrieval"| Jobs["Synthetic fixtures or Adzuna"]
    Workflow -.->|"Structured intake, query selection and review in live mode"| OpenAI["OpenAI"]
    Assistant -->|"Finding catalogue"| Evidence
    Assistant -.->|"Opt-in evidence selection"| OpenAI
```

1. Intake resolves the requested role and location. Clarification saves a resumable checkpoint before any jobs calls.
2. The graph validates proposed search arguments, then retrieves pages within the run budget. It deduplicates and reviews the posting evidence.
3. Python computes metrics from the accepted sample. Pay comparability, search coverage, missing data, and partial outcomes are stored with the report.
4. The browser and CLI reuse the saved report and evidence. The assistant selects only supported findings from the requested brief, so its answer can use the stored figures and caveats.

The shared mode enforces single-process operation, uses HTTPS sessions, scopes reads and writes to the account's runs, and persists daily allowances. Production proxy validation, backup recovery and representative load checks remain rollout gates. [API and component notes](docs/frontend-migration.md) · [Shared workspace setup](docs/shared-workspace.md)

### API overview

Open the [OpenAPI contract](http://127.0.0.1:8765/api/openapi.json) after starting the local server. The following routes use the `/api/v1` prefix. `{source}` is `fixture` or `live`, and `{format}` is `md` or `json`.

| Operation | Routes |
| --- | --- |
| Session and capabilities | `GET /session`, `POST /session`, `POST /session/end`, `GET /settings` |
| Start and follow a run | `POST /{source}/runs`, `GET /{source}/runs/{run_id}` |
| Continue or stop a run | `POST /{source}/runs/{run_id}/resume`, `/cancel`, `/recover` |
| Search saved briefs | `GET /{source}/library` with optional search text and pagination cursor |
| Read a brief or ask a question | `GET /{source}/runs/{run_id}/brief`, `POST /{source}/runs/{run_id}/questions` |
| Inspect or export saved evidence | `GET /{source}/runs/{run_id}/evidence/{finding_id}`, `GET /{source}/runs/{run_id}/export/{format}` |

Browser mutations use JSON and the `X-Scout-Request: 1` header. The background run routes return `202 Accepted`, and the browser polls the run endpoint for progress.

## Tech stack

| Layer | Tools |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, React Router, TanStack Query, Zod |
| UI, motion and visualization | Tailwind CSS, Radix UI, Recharts, Three.js, React Three Fiber, Drei, Motion, GSAP |
| API and CLI | Python, FastAPI, Uvicorn, Pydantic, HTTPX |
| Agent workflow | LangGraph, LangChain tool binding, OpenAI structured outputs |
| Jobs and persistence | Adzuna API, synthetic job fixtures, SQLite for evidence, checkpoints and shared account data |
| Build and testing | uv, npm, Ruff, pytest, ESLint, Vitest, Playwright, axe |

The font setup fetches Satoshi from Indian Type Foundry. Geist and Geist Mono are installed from Fontsource. [Satoshi](https://www.fontshare.com/fonts/satoshi) · [Fontshare license](https://www.fontshare.com/licenses/itf-ffl)

## Screenshots

These captures use synthetic fixture data.

### Market brief

![Austin data analyst fixture brief with sample counts, pay disclosures and advertised pay](docs/screenshots/market-brief.png)

### Side-by-side comparison

![Comparison of Bengaluru and Austin fixture briefs, with pay differences withheld for differing currencies](docs/screenshots/market-comparison.png)

## Repository structure

```text
MarketScout/
├── src/scout/
│   ├── api.py, web_runtime.py     HTTP API and background actions
│   ├── cli.py                    Terminal workflows and exports
│   ├── graph.py, service.py      Agent graph, checkpoints and run lifecycle
│   ├── search.py, adzuna.py      Approved queries, retrieval and provider adapter
│   ├── analysis.py, metrics.py   Evidence review and deterministic calculations
│   ├── report.py, render.py      Brief composition and export rendering
│   ├── evidence.py, schema.sql   SQLite evidence and reporting storage
│   ├── brief_questions.py        Grounded questions about one saved brief
│   ├── library.py                Search and pagination over saved briefs
│   ├── shared.py                 Accounts, sessions, ownership and daily allowances
│   └── evaluate_questions.py     Saved-brief question evaluation
├── frontend/
│   ├── src/pages/                Workspace, run, library and comparison routes
│   ├── src/features/             Search, clarification, activity and report views
│   ├── src/components/three/     Opt-in 3D instrument
│   ├── e2e/                     Browser workflows and visual checks
│   └── scripts/                  Font setup and poster rendering
├── tests/                        Python workflow, metrics, API and account tests
├── samples/                      Two audited live briefs and their conversations
├── docs/                         Technical guides, quality checks and screenshots
├── .env.example                  Server configuration template
├── pyproject.toml                Python package and tooling configuration
└── uv.lock                       Locked Python dependencies
```

## Verification

The local regression suite passed **92 Python tests, 9 frontend tests and 12 Chrome tests**. The quality report also covers the **10-case saved-data benchmark**, **8-case OpenAI recheck**, and the additional London and Chicago market runs. [Quality validation](docs/quality-validation.md)

```sh
uv run --locked ruff check src tests
uv run --locked pytest -q -m "not live"
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run test:e2e
uv run --locked python -m scout.evaluate_questions
```

The browser suite starts a loopback server using a separate fixture directory. It defaults to installed Chrome. For additional engines, install Firefox and WebKit using Playwright and set `SCOUT_TEST_BROWSER` accordingly. The question evaluator's explicit `--live` option exercises the configured OpenAI model on saved public samples.

## Samples and project notes

| Assessment run | Evidence |
| --- | --- |
| Data Analyst in Bengaluru · direct request | [Brief](samples/clear/brief.md) · [JSON](samples/clear/brief.json) · [Conversation](samples/clear/conversation.md) |
| Mechanical Engineer in Austin · clarification and resume | [Brief](samples/ambiguous/brief.md) · [JSON](samples/ambiguous/brief.json) · [Conversation](samples/ambiguous/conversation.md) |

Use the CLI `sample` command to audit and package an existing run. [Sample commands and reliability checks](docs/reliability-and-samples.md)

- [One-page technical write-up](docs/technical-writeup.md)
- [Shared workspace runbook](docs/shared-workspace.md)
- [Quality validation and measured coverage](docs/quality-validation.md)
- [Product roadmap](docs/product-roadmap.md)
- [Captioned fixture walkthrough from the assessment release](https://github.com/Mayank2142/MarketScout/releases/tag/v0.1.0)
