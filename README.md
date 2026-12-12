# Talent Market Scout

Market Scout turns a role and location into a saved hiring brief with advertised pay, verified skill mentions, hiring outlook, and supporting job postings. The browser workspace supports synthetic fixtures and configured live providers. The Python CLI uses the same workflow.

## Run locally

Requirements are Python 3.11–3.14, [uv](https://docs.astral.sh/uv/getting-started/installation/), and Node.js 22.13+ or 24 LTS. Run from the repository root. On Windows with PowerShell, use `npm.cmd` in place of `npm` if script execution is restricted. You can use `.\.local-tools\bin\uv.exe` if this workspace has a local uv install.

```sh
uv sync --locked
npm --prefix frontend ci
npm --prefix frontend run fonts
npm --prefix frontend run build
uv run --locked python -m uvicorn scout.api:app --host 127.0.0.1 --port 8765 --no-proxy-headers
```

Open [the local workspace](http://127.0.0.1:8765/). Choose **Synthetic fixture** and try **Data Analyst · Austin** for a full brief or **Engineer · Texas** to exercise clarification. The fixture data is synthetic.

Set `OPENAI_API_KEY`, `ADZUNA_APP_ID`, and `ADZUNA_APP_KEY` using [the server environment example](.env.example) to enable **Live providers**. The web process keeps fixture runs in `data/search-fixtures/` and live runs in `data/`. Set `SCOUT_DATA_DIR` in the server environment to select a different parent folder. Keep the evidence and checkpoint files together so unfinished runs can resume. Saved live briefs, evidence and exports remain readable when credentials are absent.

For frontend development, start Uvicorn as above, then run `npm --prefix frontend run dev` and open [the Vite workspace](http://127.0.0.1:5173/). The [frontend environment example](frontend/.env.example) configures the development proxy if the API port changes. The browser uses relative API paths.

The headings use Satoshi from Indian Type Foundry. The font command fetches the official WOFF2 into the local build assets. Each checkout obtains its own copy under the Fontshare license. Geist and Geist Mono are installed from Fontsource packages. [Satoshi](https://www.fontshare.com/fonts/satoshi) · [Fontshare license](https://www.fontshare.com/licenses/itf-ffl)

## Browser workflows

- Start a search and follow graph progress. When the request is ambiguous, resume with the answers or cancel at the saved pause.
- Open a run by its UUID or bookmarked URL. Older `?run=…&source=…` links resolve to the same run in the new workspace.
- Recover a run from its checkpoint after an interruption.
- Read the brief, filter findings, inspect supporting postings, and review confidence, coverage, and run notes. Download Markdown or JSON from the saved brief.
- On supported desktop devices, choose **Explore in 3D** and then **Inspect layers**. The still comes from the same scene and stays available on mobile, with reduced motion, and without WebGL.

## Architecture

```mermaid
flowchart LR
    Browser["React workspace"] -->|"Same-origin /api/v1"| API["FastAPI"]
    API --> Worker["Bounded background actions"]
    Worker --> Service["RunService + LangGraph"]
    CLI["Python CLI"] --> Service
    Service --> Stores[("SQLite evidence and checkpoints")]
    API -->|"Read saved evidence and exports"| Stores
    Service --> Providers["Fixture or OpenAI and Adzuna"]
```

The web app is configured for one trusted operator on loopback. Run one Uvicorn process per data directory. The FastAPI worker holds one action per source and returns a run ID for polling. SQLite holds the durable graph checkpoints and brief. The browser renders saved calculations and server-validated evidence links. [Migration matrix and API notes](docs/frontend-migration.md)

```sh
uv run --locked python -m scout.cli --fixture-search run --request "Data Analyst, Austin, Texas"
```

Query the [local OpenAPI contract](http://127.0.0.1:8765/api/openapi.json) once the server is active.

## Sample runs

Package a saved run with the `sample` command. It audits the findings against SQLite and writes the two brief formats and the conversation record together. Use the exact request entered at the start and choose the corresponding `clear` or `ambiguous` journey. [Reliability checks and sample commands](docs/reliability-and-samples.md) · [Technical write-up](docs/technical-writeup.md)

## Assessment materials

The two live samples cover a clear request in Bengaluru and an ambiguous request that resolved to Austin. They include the brief, conversation, and evidence references. The recorded walkthrough demonstrates the same workflow using synthetic fixtures. [Live samples](samples/) · [One-page write-up](docs/technical-writeup.md) · [Captioned walkthrough](https://github.com/Mayank2142/MarketScout/releases/download/v0.1.0/Talent-Market-Scout-fixture-demo.mp4)

## Verify

```sh
uv run --locked ruff check src tests
uv run --locked pytest -q -m "not live"
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run test:e2e
```

The browser suite defaults to installed Chrome and starts a separate API process with an isolated fixture directory. Run `npx playwright install firefox webkit` from `frontend/` to install the additional engines. Set `SCOUT_TEST_BROWSER` to `firefox` or `webkit` when running the suite against that engine. Screenshots and traces go under `output/playwright/`. [Verification report](docs/frontend-verification.md)

The [release verification report](docs/release-verification.md) records the clean-clone setup and smoke checks.

To refresh the static art after changing the instrument, start the built app and run `node frontend/scripts/render-poster.mjs` from the repository root. Rebuild to include the new still.
