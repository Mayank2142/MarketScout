# Project boards

> **Adzuna-only update.** The current app uses real Adzuna searches. Any fixture commands, example projects, synthetic schedules, model runs on synthetic data or fixture deployments below are historical. Synthetic job data is restricted to offline pytest. See [current setup and verification](india-depth.md).

Use **Projects** on the home page or press **Ctrl/⌘ K**, type “projects” and tab to the result. Choose a data source and a name. Role, goal and notes are optional. A role describes the project and does not silently change the scope of attached searches.

## Try the workflow

1. Choose **Load example project** on the research desk to create synthetic Data Analyst briefs for Bengaluru and Mumbai. This uses two fixture admissions under the account quota and no provider credits. **Stop setup** stops the remaining setup steps. An already accepted search can finish and is available in the library.
2. Alternatively, create a project, open **Attach saved brief** and choose two existing briefs. The picker filters by role and location. Synthetic and live briefs stay in separate projects.
3. Select a market or a requested skill. The postings below the cards come from that finding's saved evidence. Filter by employer, title or ID, sort and pin a citation. Open the full brief and use browser Back to return to the filters. On mobile, use **Selected market** to switch cards.
4. Use **Compare with #…** for the next pair in board order or **Compare selected market and next two** to open the [decision board](decision-board.md). Select any two or three saved briefs in the library for a custom order. The board shows coverage and blockers even when no numeric difference is supported.
5. Use **Edit project & private notes** to rename or update notes. **Archive project** hides it from recent boards. Restore from the archived section on the projects page. **Remove from project** detaches the market and its pins. It leaves the underlying brief and any other projects unchanged.

The optional desktop 3D instrument maps Demand, Pay and Skills to saved findings. The posting selector and city and skill controls work independently with reduced motion or unavailable graphics. The scene loads on request and pauses offscreen. The home instrument remains an illustration.

## Persistence and access

- Saved projects, notes, pins, the most recently opened board and original briefs survive restart. Search drafts, recent India selections, shortlists, pending answers and posting filters stay in memory for the current signed-in tab. Refreshing the document or signing out clears that temporary state.
- Each project belongs to the authenticated account or the single local operator. People sharing an access key share all data for that account. Avoid sensitive notes in a reviewer workspace.
- The server stores only metadata and references in `projects.db`. Back up the entire data directory as a consistent set. Attach and pin operations use the authorized brief route. Browsers fetch brief and posting data through the original ownership and policy checks. A changed digest cannot silently point a saved citation at a different finding.
- A project supports 12 attached markets and 20 pins per market. Each account supports 100 projects including archived items. These are single-host bounds. Archiving retains the project and its notes.

## API contract

All routes below are relative to `/api/v1/projects`. Mutations require same-origin JSON and `X-Scout-Request: 1`. For changes to existing content send the current integer `revision` in the JSON body. A stale revision returns `409 project_changed`. Reload and reconcile before saving again.

| Method and route | Body or result |
| --- | --- |
| GET / | Projects in most recently opened or changed order |
| POST / | Required name and source, optional role, goal and notes |
| GET /{id} | One private board with market references and citation digests |
| POST /{id}/open | Empty object, updates recency without changing the content revision |
| PATCH /{id} | Revision and any editable details or archived flag |
| POST /{id}/runs | Revision and run_id of an accessible published brief |
| DELETE /{id}/runs/{run_id} | Revision, removes only this link and its pins |
| POST /{id}/pins | Revision, run_id, finding_id, digest and boolean pinned |

## Verification

Run the [standard checks](../README.md#verification). The project API regression in `tests/test_shared_workspace.py` exercises ownership, restart, stale revisions, digest rejection and evidence preservation. `frontend/e2e/projects.spec.ts` covers the synthetic example, keyboard navigation, draft protection, market switching, real WebGL layers in Chromium, missing WebGL, browser Back, axe checks and a no-provider-call assertion for the saved-board journey. Automated accessibility checks are a baseline. Manual screen-reader and device testing remains useful.
