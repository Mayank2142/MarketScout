# Watchlists and change alerts

> **Adzuna-only update.** The current app uses real Adzuna searches. Any fixture commands, example projects, synthetic schedules, model runs on synthetic data or fixture deployments below are historical. Synthetic job data is restricted to offline pytest. See [current setup and verification](india-depth.md).

## Start a history

Open **Watchlists** from the research desk, saved briefs or command menu. On a report, **Track market** preselects that run. Confirm **Track** to store a private reference. No jobs or model requests are made when linking a saved brief. A replay links the same run once.

For a synthetic example, run `Data Analyst, Pune, India, INR`. Link the brief, then repeat the same search on later UTC dates. The synthetic provider reuses IDs deliberately. Charts need at least three qualifying dates per measure. Repeating a search today cannot unlock a chart.

A watch belongs to one account and source. The key covers normalized role and geography, seniority, work mode, currency, window, approved query rounds, posting target, provider, model configuration, limits, versions and pay methodology. A material change creates a separate history. Existing same-day market comparisons still use their original [comparison rules](../src/scout/compare.py).

## Reading the chart

| Measure | Evidence required |
| --- | --- |
| Relevant postings | At least 15 unique source IDs with matching evidence, full review, known versions and receipts proving every approved query exhausted. A capped, failed or partial search cannot establish coverage. |
| Comparable pay coverage | Comparable annual pay observations divided by relevant postings for a qualifying sample. |
| Annual median | The existing supported benchmark gate, including at least 15 comparable salaries, at least 50% coverage and medium or high confidence. |
| Required skill | Share of at least 15 reviewed nonempty snippets explicitly requiring the skill, counted at most once per ad. Preferred and incidental mentions are excluded. |

Only the first qualifying capture per UTC day counts. The widest executed window determines possible overlap. Shared IDs refer to the preceding qualifying capture. Newly observed IDs exclude all IDs seen in earlier qualifying captures. A new ID matching employer, title and location is a possible repost. These are observations from one provider. Disappearing ads cannot establish that jobs were filled.

The history uses discrete bars in capture order. A break longer than seven calendar days is marked as a missing weekly capture. Missing data is never interpolated. Failed scheduled searches appear as gaps. Manual tracking includes only briefs the user links. The separate private market study is never imported.

## Notifications and controls

**Mark reviewed** records a receipt per watch, rule version and capture. New qualifying captures and research stale for 14 days appear in the app. A threshold of 25 enables two additional checks.

- Comparable pay coverage improved by at least 25 percentage points since the preceding qualifying capture and the latest median is supported.
- A skill was required in at least 25% of reviewed snippets in each of three consecutive qualifying captures.

A gap breaks these sequences. Overlapping samples can repeat the same ads. The signals do not establish independent growth. Clear the threshold to disable change alerts. **Mute** hides alerts and keeps the watch active. **Pause** blocks new links and clears future slots. **Remove watch** deletes the tracking references and review receipts while retaining original briefs.

## Scheduling boundary

Only local, standard-plan synthetic searches support an opt-in weekly schedule. Live provider policy currently permits manual searches. Shared workspaces have manual tracking only. There is no automatic live retrieval, email, webhook or model call.

Choose UTC or Asia/Kolkata, a first run within 31 days and 1–12 weekly slots. Approve the maximum number of synthetic runs. Maximum live spend is zero. The server checks every 30 seconds while running. A slot expires 15 minutes after its start. Missed slots consume schedule capacity without starting catch-up work. A rejected admission or revoked anchor stops future dispatch. Stop an already admitted run from the [queue](multi-market.md).

The slot and child run ID are deterministic for each watch and UTC instant. Slot consumption, child reference and queue admission commit together. A restart uses the existing queue recovery logic.

## Data and routes

The journal (`web.db` or shared `accounts.db`) holds watch signatures, capture references, timestamps, schedule state and alert acknowledgements. Existing saved reports and posting evidence remain authoritative for results, windows, quality flags and stop reasons. Reads recheck access and derive the series without storing a second collection of posting text. Restore the journal and evidence databases together.

All paths below use the `/api/v1` prefix. Mutations require same-origin JSON with `X-Scout-Request: 1`.

| Route | Use |
| --- | --- |
| GET /watches | List accessible watches |
| POST /watches | Link a saved `source` and `run_id`, returning the matching watch ID |
| GET /watches/{id}/captures | Read the series, gaps, overlap, controls and alerts |
| GET /alerts | List unread notifications for this account |
| POST /watches/{id}/review | Acknowledge an alert by `token` |
| PATCH /watches/{id} | Set `paused`, `muted` and nullable integer `threshold` (5–100) |
| POST /watches/{id}/schedule | Set `zone`, local `first` in YYYY-MM-DDTHH:mm, `weeks` and `consent: true` |
| DELETE /watches/{id}/schedule or /watches/{id} | Stop future scheduling or remove the watch with an empty JSON object |

See [backend scenarios](../tests/test_watches.py) and [browser checks](../frontend/e2e/watches.spec.ts). All dates in the multi-week tests are simulated.
