# Multi-city searches and recovery

> **Adzuna-only update.** The current app uses real Adzuna searches. Any fixture commands, example projects, synthetic schedules, model runs on synthetic data or fixture deployments below are historical. Synthetic job data is restricted to offline pytest. See [current setup and verification](india-depth.md).

## Try a batch

1. Open **Search multiple cities** on the research desk. The default fixture uses synthetic data. For a configured live workspace select the live source.
2. Pick one India catalog role, one to three distinct cities and a window of 1–90 days. Review the resolved cities, INR, title variants, target and per-city limits in **Preview city searches**. The preview makes no external calls.
3. Choose **Run synthetic searches** or explicitly **Approve live searches**. Each city gets an independent run ID and brief. Reopen the panel to see the latest ten batches for this account and source.
4. Stop an individual search without affecting its siblings. A queued stop takes effect immediately. A running search enters **Cancelling** until the next safe boundary. A request already sent can finish and a completed brief can win that race. For paused work use the run page or **Needs input**.
5. Select **Compare available briefs** once two cities have complete or partial reports. Check coverage and stop reasons first. Failed and cancelled searches provide no demand estimate. Single searches remain available for other countries and custom scopes.

## Admission and attempts

A batch uses one combined allowance. Each city keeps a fixed share, including retries. A city cannot borrow unused attempts from another. Shared accounts spend one start per city and live starts also count toward the account's live limit.

| Cities | Jobs attempts per city | Model attempts per city |
| ---: | ---: | ---: |
| 1 | 18 | 30 |
| 2 | 9 | 15 |
| 3 | 6 | 10 |

The preview shows a snapshot of remaining capacity. Shared live provider attempts are charged when reserved. Another search may use the workspace allowance first. Fixtures never spend live credits. [Daily limits](shared-workspace.md#limit-provider-work)

All browser routes below use `/api/v1/{source}` with `fixture` or `live`. Send JSON and `X-Scout-Request: 1` on same-origin mutations.

| Route | Contract |
| --- | --- |
| POST `/batches/preview` | Supply a new UUID as `batch_id`, a catalog `role`, a `cities` array and optional `days` (default 30). Returns resolved plans, digest, caps and current allowance. |
| POST `/batches` | Send the original fields plus `approved: true` and the preview digest. A successful 202 returns the batch and child IDs. Retry a lost response with the same body. Changed plans require a fresh preview and key. |
| GET `/queue` | Account-scoped recent batch and individual run status, attempts and remaining capacity. |
| POST `/runs/{run_id}/stop` | Send `{}` to stop a queued or running action. Use `/cancel` with the interrupt ID for a paused run. |

The journal commits every child, owner and applicable admission debit together. A repeated accepted key and payload reuses the operation. A conflicting payload returns 409. At most ten actions can wait across both sources and three per account. A batch that cannot fit returns 429 with Retry-After and no new debit. Three qualifying worker or provider failures trigger a 30-second cooldown for that source. New submissions during cooldown receive 503 with Retry-After.

## Operator checks

- Run one process per data directory. Each source executes one action at a time. Within a priority class the least recently served account goes first, oldest action first per account. After two consecutive priority actions, a waiting start gets the next turn. A pause releases the dispatcher.
- Set `SCOUT_DISABLE_LIVE=1` at startup or create an empty `STOP_LIVE` beside the web journal (`web.db` locally, `shared/accounts.db` in shared mode). This blocks new live search reservations. In-flight requests may finish. Remove the switch only after resolving the incident and review parked runs.
- The worker renews a 90-second lease every 20 seconds. After a restart the successor holds the process lock, invalidates stale leases and reclaims interrupted actions. Keep the journal, checkpoints and evidence together when restoring. Check [pilot measurements](shared-pilot-results.md) for the restore test.
- If an attempt is unconfirmed, keep the charge. Compare dispatch counts with the run's evidence receipts and provider records before authorizing fresh work. Automatic replay is blocked for unresolved attempts. External execution cannot be guaranteed exactly once. There is no distributed failover or automated provider reconciliation.
