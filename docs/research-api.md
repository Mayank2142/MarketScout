# MarketScout research API

[Quick start](../README.md#quick-start) · [Server routes](../src/scout/api.py) · [Shared accounts](shared-workspace.md)

These routes belong to the Python research server. The hosted reviewer has a separate API. Start the local server and open `http://127.0.0.1:8765/api/openapi.json` for the generated schema. The health endpoint `GET /api/v1/health` returns `{"ok":true}` when the app is up. To check configuration before submitting, read `GET /api/v1/settings`. A configured provider can still be offline or out of quota.

## Start a run

Use a fresh UUID for each new request. An actual submission can consume provider quota. This example uses the local loopback server. It asks for a plan review before any jobs fetch. The curl client supplies the body length. In Windows PowerShell, use `curl.exe`.

```sh
curl -i -H 'Content-Type: application/json' -H 'X-Scout-Request: 1' --data '{"run_id":"41f75339-65a7-4819-84b9-a6c452a85907","request":"Engineer, Texas","review_search_plan":true}' http://127.0.0.1:8765/api/v1/live/runs
```

On success the server returns `202 Accepted` with this body.

```json
{"run_id":"41f75339-65a7-4819-84b9-a6c452a85907"}
```

Use the same headers on subsequent writes. A supplied `Origin` must match the server origin. Shared mode requires a matching HTTPS origin, the account session and access to the run. Keep keys out of client payloads.

## Follow a run across pauses

Poll `GET /api/v1/live/runs/{run_id}` with the returned UUID. Use the full run path as the prefix for each action below. Read the latest state before resuming. Pending questions and plan approvals have different interrupt IDs.

| Response field | Client action |
| --- | --- |
| `activity.active` | The worker is processing the action. Wait and poll again. The response can have `run: null`. |
| `activity.recoverable` | After an interruption, inspect `activity.uncertain_calls` and any error. If recovery is appropriate, send `POST /recover` with `{}` on the same run. |
| `run.pending_questions` | Present the questions. Send the current `run.interrupt_id` and answers keyed by the returned IDs to `POST /resume`. |
| `run.pending_plan` | Inspect scope, titles, target and limits. Use `POST /plan` to approve or edit. An edit goes through scope resolution and requires a new approval. |
| `run.brief_available` | Read `GET /brief`. Check the report status, stop reason and sample size before using its findings. |
| `activity.error_code` or `run.error_code` | Inspect the error before attempting another action. A failed request does not imply zero matching jobs. |

The following bodies are alternatives. Replace all placeholders, including the question keys, with values from the current run. Clarification can request up to three answers. Each accepted continuation returns HTTP 202 with the same run ID.

**Answer a clarification** with `POST /resume`.

```json
{
  "interrupt_id": "CURRENT_INTERRUPT",
  "answers": {
    "ROLE_QUESTION_ID": "Mechanical Engineer",
    "MARKET_QUESTION_ID": "Austin, Texas"
  }
}
```

**Edit the proposed city** with `POST /plan`.

```json
{"interrupt_id":"CURRENT_INTERRUPT","plan":{"action":"edit_scope","location":"Dallas, Texas"}}
```

**Approve the current plan** with `POST /plan`. This example disallows a wider date window.

```json
{"interrupt_id":"CURRENT_INTERRUPT","plan":{"action":"approve","allow_window_expansion":false}}
```

## Trace a finding

1. Read `GET /api/v1/live/runs/{run_id}/brief`. Choose an ID from `insights`, such as `observed_postings`.
2. Request `GET /api/v1/live/runs/{run_id}/evidence/{finding_id}`. Check the posting IDs and support count. Keep disclosure separate from comparable pay.
3. Download `GET /api/v1/live/runs/{run_id}/export/json` or `GET /api/v1/live/runs/{run_id}/export/md`. Read the [interpretation rules](quality-validation.md#qualifiers-and-evidence-checks) before comparing figures.

## Other routes

All paths below use the `/api/v1` prefix. Use `live` for `{source}` and `md` or `json` for `{format}`. The [workflow state reference](graph-state.md) explains how pauses and results are persisted.

| Operation | Routes |
| --- | --- |
| [Project boards](projects.md) | `GET` or `POST /projects`, `GET` or `PATCH /projects/{id}`, `POST /projects/{id}/open` |
| Markets and citations | `POST /projects/{id}/runs`, `DELETE /projects/{id}/runs/{run_id}`, `POST /projects/{id}/pins` |
| Translation preview | `POST /projects/{id}/translate` with `question` (live projects only) |
| [Ask my markets](ask-my-markets.md) | `POST /projects/{id}/questions` with `question` and 1–3 distinct `run_ids` |
| [Job description studio](job-description-studio.md) | `GET /studio/vocabulary`, `GET /projects/{id}/studio/markets/{run}` |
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
| [Watchlists](watchlists.md) | `GET/POST /watches`, `GET /watches/{id}/captures`, `PATCH/DELETE /watches/{id}` |
| Review alerts | `GET /alerts`, `POST /watches/{id}/review` |
| Continue or stop a run | `POST /{source}/runs/{run_id}/resume`, `/plan`, `/cancel`, `/recover`, `/stop` |
| Find reports or paused runs | `GET /{source}/library` with optional `q`, `before` cursor and `view=briefs` or `view=needs_input` |
| Read a brief or ask a question | `GET /{source}/runs/{run_id}/brief`, `POST /{source}/runs/{run_id}/questions` |
| Compare two saved briefs | `GET /compare` with `left_source`, `left_id`, `right_source` and `right_id` |
| Compare two or three briefs and export a decision memo | `POST /decision/{kind}` where kind is `preview`, `md`, `json` or `print` |
| Inspect or export saved evidence | `GET /{source}/runs/{run_id}/evidence/{finding_id}`, `GET /{source}/runs/{run_id}/export/{format}` |
