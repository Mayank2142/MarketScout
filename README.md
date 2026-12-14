# ![MarketScout](docs/brand/marketscout.png)

[![Checks](https://img.shields.io/github/actions/workflow/status/Mayank2142/MarketScout/checks.yml?branch=main&label=checks&style=flat-square)](https://github.com/Mayank2142/MarketScout/actions/workflows/checks.yml)
[![Python 3.11 to 3.14](https://img.shields.io/badge/Python-3.11%E2%80%933.14-C65D21?style=flat-square)](pyproject.toml)
[![React 19 and TypeScript](https://img.shields.io/badge/React_19-TypeScript-333333?style=flat-square)](frontend/package.json)

**MarketScout turns a hiring request into a brief you can audit, down to each job posting.** A LangGraph workflow behind FastAPI clarifies the role and location, searches Adzuna, and reports hiring activity, advertised pay and requested skills.

[Open MarketScout](https://marketscout.arket--cout--gent.workers.dev/) · [Read a sample brief](samples/clear/brief.md) · [Run locally](#quick-start) · [Architecture](#architecture) · [API](#api) · [Verification](#verification) · [Reviewer access](#deployment-and-limits)

[![Public MarketScout home with a rotating globe and guest access](docs/screenshots/guest-home.png)](https://marketscout.arket--cout--gent.workers.dev/)

**Explore without an account.** Drag the globe or use the arrow keys. Press Home or choose Recenter to return to the selected market. Switch between Bengaluru and Austin, compare sample coverage and download a summary. Reduced-motion preferences stop automatic rotation.

## What can you tell a hiring manager?

In the [Bengaluru data analyst search](samples/clear/brief.md), 50 relevant postings supported a demand count. Only **one** supplied comparable annual base pay. MarketScout reported the count and withheld the salary range. You can inspect the [evidence index](samples/clear/evidence-index.json) to see which postings contributed to each finding.

| Start with | What happens | Inspect the result |
| --- | --- | --- |
| `Data Analyst, Bangalore` | A clear request goes straight to search. | [Brief](samples/clear/brief.md) · [JSON](samples/clear/brief.json) |
| `Engineer, Texas` | The agent asks for clarification before fetching jobs. The same run resumes for a mechanical engineer in Austin. | [Conversation](samples/ambiguous/conversation.md) · [Brief](samples/ambiguous/brief.md) |

These [historical Adzuna runs](samples/README.md) used OpenAI for tool selection. The web app defaults to Gemini for AI tasks. [Settings → AI provider](docs/ai-providers.md) also supports OpenAI when non-billable access and data-transfer permission have been verified. Local analysis remains available. You can read both samples without credentials.

### Inside the workspace

![Austin data analyst brief with six comparable postings, a directional estimate and export controls](docs/screenshots/market-brief.png)

*An offline browser test shows the report layout. These six synthetic postings illustrate a directional estimate.*

#### Search workspace and evidence inspector

**Plan the search.** Enter a role and market, then choose whether to review the query before retrieval.

![MarketScout search form with the demand, pay and skills layers open](docs/screenshots/workspace.png)

**Inspect a number.** Select a finding, check the denominator and open the supporting postings. The saved-brief assistant links answers back to findings.

![Evidence tab showing the selected pay median, low confidence, filters and a link to its calculation](docs/screenshots/evidence.png)

Both captures use the isolated test workspace. The 3D instrument is optional. Reduced-motion and non-WebGL browsers have a static view.

- **Control the search.** Edit a proposed role or location, approve the revised plan, or reopen a paused search from **Saved briefs → Needs input**. [India search and Hindi/Hinglish intake](docs/india-depth.md) · [Multi-city search](docs/multi-market.md)
- **Compare markets.** Organize briefs in [projects](docs/projects.md), ask questions across up to three [saved markets](docs/ask-my-markets.md), and see why a numeric comparison may be unsafe. [Watchlists](docs/watchlists.md) track changes across captures.
- **Use the findings.** Review a [job description](docs/job-description-studio.md), inspect [skill overlap and possible reposts](docs/signal-lab.md), or export a [decision memo](docs/decision-board.md) with human notes separate from the measured findings.

## Quick start

Use **Python 3.11–3.14**, [uv](https://docs.astral.sh/uv/getting-started/installation/), **Node.js 22.13+** and npm. On Windows, use `npm.cmd` if PowerShell blocks `npm.ps1`.

```sh
git clone https://github.com/Mayank2142/MarketScout.git
cd MarketScout
uv sync --locked --python 3.11
npm --prefix frontend ci
npm --prefix frontend run fonts
npm --prefix frontend run build
```

Copy [`.env.example`](.env.example) to `.env` in the repository root. Choose a mode **before starting the server**. Keep credentials private. Live calls use provider quota and may incur charges.

| Mode | Server settings | What runs |
| --- | --- | --- |
| Local analysis | Set `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. Leave both flags at `0`. | Live Adzuna search with local intake and posting review. |
| Gemini-assisted | Add `GEMINI_API_KEY`, select an available `GEMINI_MODEL` and set `SCOUT_ADZUNA_MODEL_TRANSFER=1` only with [permission](docs/evidence-and-permissions.md). | Gemini proposes scope and tool arguments and reviews posting snippets. Python validates them. |
| OpenAI (optional) | Follow the [private operator setup](docs/ai-providers.md). An API key alone does not unlock usage. | Supports the same scope, tool, review, translation and assistant paths. No automatic model switching. |
| Assessment | Use the authorized model settings plus `SCOUT_ASSESSMENT_MODE=1`. | Requires model-assisted search. Missing authorization or configuration blocks the run. [Assessment guide](docs/assessment-run.md) |

`ADZUNA_COUNTRIES` defaults to `us,gb,in`. Restart after changing settings. Without credentials you can open the UI and run [offline checks](#verification). Synthetic jobs are confined to pytest.

```sh
uv run --locked python -m uvicorn scout.api:app --host 127.0.0.1 --port 8765 --no-proxy-headers
```

Open `http://127.0.0.1:8765/`. Try `Engineer, Texas` with **Review search plan** selected. Confirm the discipline and city, then inspect the proposed titles, posting target and date window before approval.

### Run from the CLI

Stop the web server first if it uses the same data directory. Replace `RUN_ID` with the returned UUID once the brief is available.

```sh
uv run --locked python -m scout.cli --live run --request "Data Analyst, Bangalore"
uv run --locked python -m scout.cli --live export RUN_ID --format md
```

For the model-required path use `--live --assessment` before the subcommand. See [resume and verification commands](docs/assessment-run.md).

## Architecture

The React workspace and CLI share a typed LangGraph workflow. FastAPI saves browser actions before acknowledging them. The CLI calls the service directly. Only the application can execute a validated provider request.

```mermaid
flowchart TD
    UI["React 19 + TypeScript"] --> API["FastAPI"]
    API -->|Save before HTTP 202| Journal[("SQLite action journal")]
    Journal --> Worker["Single-host worker"]
    Worker --> Service["Scout service"]
    CLI["Python CLI"] --> Service
    Service --> Graph["LangGraph StateGraph"]
    Graph <--> Checkpoints[("SQLite checkpoints")]
    Graph -. Authorized proposals and review .-> Gemini["Gemini by default or approved OpenAI"]
    Graph --> Tool["Validated search tool"]
    Tool --> Adzuna["Adzuna Jobs API"]
    Graph <--> Evidence[("Postings, receipts and briefs")]
    API -->|Read saved results| Evidence
    classDef core fill:#222222,stroke:#E07838,color:#F5F0E8
    classDef store fill:#F5F0E8,stroke:#A84717,color:#181818
    class Graph,Service core
    class Journal,Checkpoints,Evidence store
```

### From clarification to a saved brief

```mermaid
sequenceDiagram
    participant U as Recruiter
    participant G as LangGraph
    participant J as Adzuna
    participant S as SQLite
    U->>G: Hiring request
    opt Missing scope or plan review
        G->>S: Checkpoint before retrieval
        G-->>U: Questions or proposed plan
        U->>G: Answer, edit or approve on the same run
    end
    loop Within search and call limits
        G->>J: Validated query
        J-->>G: Job postings
        G->>S: Save page and deduplicate
        G->>G: Review batches and merge by posting ID
        G->>S: Save evidence and exclusions
    end
    G->>S: Save findings and stop reason
    G-->>U: Brief with links to postings
```

Editing a plan sends the request back through intake for fresh approval. Clarification stops after two rounds. Search can expand at most twice within the approved boundaries. A partial report records gaps in coverage. A provider failure alone cannot establish zero demand.

| Engineering decision | Why it matters |
| --- | --- |
| [Checkpointed interrupts](src/scout/graph.py) and a separate [action journal](src/scout/run_journal.py) | The journal covers the gap between HTTP acceptance and the first graph checkpoint. The checkpoint preserves answers and progress after a pause. |
| [Bounded batch review](src/scout/analysis.py) | LangGraph `Send` allows two review batches at once. A stable merge keeps posting counts independent of completion order. |
| [Evidence checks](src/scout/grounding.py) before [calculation](src/scout/metrics.py) | “Python and either SQL or Tableau” keeps Python mandatory. A waiver for one skill leaves the others intact. Location exclusions can override an advertised remote label. |
| [Pay rules](src/scout/salary.py) across all outputs | MarketScout withholds the median and quartiles below five comparable salaries in one currency. A partial sample or assumed full-time hours makes an otherwise usable estimate directional. [Comparison rules](src/scout/compare.py) are stricter. |

### Storage, technology stack and repository map

The [evidence schema](src/scout/schema.sql) keys each run by UUID. Its child tables store page receipts (`pages`), posting dispositions and analysis (`postings`), provider attempts (`api_calls`) and numbered report snapshots (`report_revisions`). [Reverification](docs/assessment-run.md#recheck-a-saved-report-offline) preserves the original cohort. A wrong market requires a new search.

| Area | Implementation |
| --- | --- |
| [Web application](frontend/src/) | React, TypeScript, Vite, TanStack Query, Zod, Recharts and optional Three.js |
| [Research service](src/scout/) | Python, FastAPI, Pydantic, LangGraph, LangChain tools and HTTPX |
| [Saved evidence retrieval](src/scout/retrieval/) | Local SQLite FTS5 search over selected material, with citations back to saved evidence |
| [Operations](ops/) | Caddy for shared HTTPS deployments. A separate Cloudflare Worker and D1 database serve review rooms. |
| [Verification](.github/workflows/checks.yml) | Ruff, pytest, ESLint, Vitest and Playwright |

```text
src/scout/       API, CLI, graph, adapters, persistence and analysis
frontend/        React app, reviewer entry point and e2e browser tests
tests/           Python regressions and isolated browser host
benchmarks/      Saved-question evaluations and pilot results
samples/         Historical Adzuna reports, conversations and evidence indexes
docs/            Architecture notes, runbooks, validation and screenshots
ops/             Server profiles and Cloudflare reviewer deployment
review-form/     Browser-only labeling form
scripts/         Evaluation and operational utilities
```

[Graph state reference](docs/graph-state.md) · [One-page technical write-up](docs/technical-writeup.md) · [Quality thresholds](docs/quality-validation.md)

## API

Use a fresh UUID for each new request. This example asks for plan approval. HTTP 202 confirms the action was saved.

```http
POST /api/v1/live/runs HTTP/1.1
Host: 127.0.0.1:8765
X-Scout-Request: 1
Content-Type: application/json
Content-Length: 103

{"run_id":"41f75339-65a7-4819-84b9-a6c452a85907","request":"Engineer, Texas","review_search_plan":true}
```

```http
HTTP/1.1 202 Accepted
Content-Type: application/json

{"run_id":"41f75339-65a7-4819-84b9-a6c452a85907"}
```

Use `GET /api/v1/live/runs/{run_id}` to check activity. Submit answers to `/resume` or an approval to `/plan` under that run, using its current `interrupt_id`. Once available, fetch `/brief` or `/export/md`. [API examples and routes](docs/research-api.md) · Local schema at `/api/openapi.json`.

## Verification

Run these commands from the root after the [build](#quick-start). The browser suite starts an isolated pytest server and uses Chrome by default. For bundled Chromium, run `npx playwright install chromium` inside `frontend/` and set `SCOUT_BROWSER_CHANNEL=bundled` before running the suite.

```sh
uv run --locked ruff check src tests scripts
uv run --locked pytest -q -m "not live"
uv run --locked python -m scout.evaluate_questions
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run test:e2e
```

[Continuous integration](.github/workflows/checks.yml) runs on pull requests and pushes to `main`. The [claim context tests](tests/test_claim_context.py) check whether corrected markets, pay exclusions and skill alternatives survive publication. [Quality validation](docs/quality-validation.md) separates offline checks from live observations.

## Deployment and limits

The [public frontend](https://marketscout.arket--cout--gent.workers.dev/) runs on a free Cloudflare subdomain and uses the AWS API. Approved members can choose **Sign in → Continue with Google** using Firebase Authentication. Google access is invite-only. Existing workspace keys still open their own separate libraries. [Hosting and authentication guide](docs/hosted-sign-in.md)

**Guest access on shared servers.** Signed-out visitors open the public landing page. Choose **Continue as guest** to browse the [published Bengaluru and Austin examples](samples/README.md), compare sample coverage or download a summary. **Plan a search** creates a draft in memory. Choosing **Sign in with this request** transfers it into the search form with plan review selected. The member still needs to submit it. Guest tools make no AI or jobs requests. The globe uses [Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/) land data.

**Private workspace.** Use the same [sign-in method](docs/hosted-sign-in.md#sign-in-on-the-public-site) each time to return to saved research and live runs. Sign-out clears workspace drafts. The designated operator can check daily provider attempts in **Settings → Workspace usage**. These counters measure calls, not account balances. Local single-user mode opens the workspace directly.

- **Local research** uses `data/` by default. Set `SCOUT_DATA_DIR` to change it. Keep one server process per directory and back up the databases together. The local service is for loopback use.
- **Shared research** requires an exact HTTPS origin, provisioned accounts and provider allowances. Follow the [single-host setup](docs/shared-workspace.md) and [recovery guide](docs/team-review.md). The worker limits concurrency, so busy teams may encounter a queue.
- **[Hosted reviewer workspace](https://marketscout-review.arket--cout--gent.workers.dev/)** requires an access key for private decision rooms. It runs separately from live research. The [labeling form](https://marketscout-review.arket--cout--gent.workers.dev/labels/) reads a supplied file locally. [Cloudflare deployment](docs/cloudflare-reviewer.md)

Adzuna is the only jobs source. Posting counts measure observed advertising activity. They cannot establish candidate supply. Truncated ads can hide pay conditions and skill exemptions. Verify the original listing before making an offer or screening a candidate.

## Contributing

Include a reproducible case and the checks you ran. For interpretation changes, test both a valid example and a near miss. Keep credentials, private exports, raw postings and databases out of pull requests.

## License

MarketScout's original code and documentation are available under the [MIT License](LICENSE). You may use, modify and distribute them, including commercially, provided you retain the copyright and license notices in copies or substantial portions.

Third-party dependencies, fonts and provider data retain their own terms. The software license grants no rights to redistribute job ads or access provider services. See [evidence and permissions](docs/evidence-and-permissions.md).

Maintained by [Mayank Gupta](https://github.com/Mayank2142).
