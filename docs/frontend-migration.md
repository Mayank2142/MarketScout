# React frontend migration

## Implementation order

1. Map the Streamlit workflow and its filesystem conventions to a versioned FastAPI contract.
2. Build the same-origin shell, design tokens, request form, and saved-run navigation.
3. Migrate intake, progress, clarification, recovery, and report inspection using the existing Python service.
4. Add the interactive 3D instrument and a matching still for reduced-motion and WebGL fallback.
5. Run backend contracts, frontend unit tests, and full browser flows on the built app before removing Streamlit.
6. Record the feature checks, visual captures, performance measurements, and operational limits.

## Migration matrix

| Existing workflow | Streamlit implementation | React implementation | API | Dependency or risk | Acceptance evidence | Status |
| --- | --- | --- | --- | --- | --- | --- |
| Choose fixture or live source | Sidebar toggle, separate SQLite directories | Source selector and explicit fixture labelling | `GET /api/v1/settings` | Credentials stay on the server | Missing live configuration leaves fixture search usable | Fixture and disabled-live paths verified |
| Submit a hiring request | Request form and generated run ID | Validated request form with a stable ID on retry | `POST /api/v1/{source}/runs` | Existing request fingerprint protects against duplicate execution | Duplicate starts resolve to the same fixture run | Verified |
| See graph progress | Streamlit status and activity | Poll run status and recent stages | `GET /api/v1/{source}/runs/{id}` | Provider work runs in a bounded worker | Status reads work during and after an action | Verified |
| Clarify or cancel | Checkpoint pause and interrupt ID | Accessible clarification form and cancellation action | `POST …/resume`, `POST …/cancel` | A stale interrupt must be rejected by the service | Resume same ID, reject stale submissions and persist cancellation | Verified |
| Reopen a saved run | UUID entry and `?run=&source=` | Open dialog, run route and legacy redirect | `GET /api/v1/{source}/runs/{id}` | Retain separate fixture and live stores | Reload a finished run and open it with the old URL | Verified |
| Recover interrupted work | Recover action | Recovery action for a pending HTTP action or an inactive checkpoint | `POST …/recover` | Commits acceptance before `202` | Recover after worker dispatch fails or after evidence has been committed | Verified with fixtures |
| View brief and run notes | Overview, findings, evidence, notes tabs | Scope, key metrics, skill chart, findings, evidence and notes | `GET …/brief`, `GET …/evidence/{finding}` | Show saved values, coverage and caveats directly | Browser numbers and limitations match the stored fixture | Verified with fixture |
| Inspect supporting sources | Finding dropdown and evidence table | Searchable, sortable, paginated evidence table | `GET …/evidence/{finding}` | External source links require a safe web URL | Select a finding, filter its evidence, and verify missing source text | Verified with fixture |
| Download a saved brief | Markdown and JSON buttons | Download persisted exports with explicit format and handled errors | `GET …/export/{format}` | Export uses the saved brief, including offline live exports | Both downloads contain the persisted data | Verified with fixture |
| Read a live brief without keys | Local evidence-store fallback | Read-only report, evidence and exports | Same read endpoints | Work depends on provider configuration | Read a seeded saved brief in the live store without credentials | API verified with seeded storage |
| Handle run failures and zero results | Incomplete, failed, cancelled and zero-result states | Dedicated state text and recovery where applicable | Same run and brief endpoints | Distinguish provider failure from a completed zero | API tests separate verified zero from provider failure. Workflow tests cover partial evidence | Verified offline |

The Python CLI and evidence schema remain the workflow and persistence entry points. The web app targets one trusted operator on a local machine, with one API process and one admitted action per data source. Uploads, user accounts and public hosting are outside the original workspace workflow.

## API behavior

- `source` is `fixture` or `live`. Run IDs are UUIDs. `POST /api/v1/{source}/runs` takes `{run_id, request}` and returns `202` with the run ID. Send `{interrupt_id, answers}` for resume, `{interrupt_id}` for cancellation, and `{}` for recovery.
- Poll `GET /api/v1/{source}/runs/{run_id}` while `activity.active` is true. If `activity.recoverable` is true, submit recovery on the same run ID even when its checkpoint snapshot is null. Retry a start with the same run ID and request. Follow the current snapshot after a stale interrupt.
- Browse completed and partial reports with `GET /api/v1/{source}/library?view=briefs` or paused clarifications with `view=needs_input`. Both views accept search text and pagination cursors.
- Failed admissions return `{error: {code}}`, including `409` for conflicting active work and `503` if live settings or storage are unavailable. The browser submits same-origin JSON with `X-Scout-Request: 1`. The API enforces host, origin, format and payload limits. It serves brief content with `Cache-Control: no-store`. [OWASP CSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
- Read brief, evidence and exports from the saved run, without provider calls. The export formats are `md` and `json`. The browser renders provider strings as text and accepts only web links returned by the backend evidence validator.
- Dev requests use the Vite proxy. Uvicorn serves the built workspace and hashed assets on the same origin. Run state persists in SQLite. The bounded activity log covers the current API process.

The live contract is available from `GET /api/openapi.json` when the application is running.

## Design and rendering

- The dark workspace introduces the search. Warm ivory provides the background for forms, reports, and tables. Burnt orange marks actions and measured bars. Satoshi headings, Geist body text, and Geist Mono technical values are self-hosted.
- The hero represents a dial with stacked layers of job-market evidence. React Three Fiber renders procedural geometry and a small studio environment. Pointer movement and the layer control use damping. The scene renders on demand and pauses outside the viewport.
- The homepage preloads the still and heading font. Desktop users load WebGL when they choose **Explore in 3D**. Phones, reduced-motion users and browsers without WebGL can use the same workflow with the still.
- Motion runs interface transitions and GSAP reveals the brief guide on scroll. Reports use native tables and a two-dimensional skills chart with a text description for assistive technology.

## File changes

- Added `frontend/` with the React workspace, reports, design system, original 3D scene and still, npm lockfile, unit tests and browser tests.
- Added `src/scout/api.py`, `src/scout/web_runtime.py` and `tests/test_web_api.py` for the local API, background execution, and migration checks.
- Updated the Python environment lock, README and implementation plan. Retired `src/scout/app.py`, `src/scout/web_brief.py`, `.streamlit/config.toml`, and the former Streamlit-only tests after the replacement passed browser checks. This workspace has a rollback copy under its ignored `tmp/retired-streamlit-ui/` folder.
