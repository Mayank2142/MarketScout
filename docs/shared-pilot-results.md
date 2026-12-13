# Single-host HTTPS pilot

## Phase 5 queue results

Five accounts submitted four synchronized bursts of five over local HTTPS with a 650 ms synthetic delay per jobs fetch. All 20 submissions completed. Sixteen waited behind another action. There were no policy rejections, lost submissions or duplicate jobs calls. The shared ledger counted 20 starts, 20 simulated jobs attempts and 60 simulated model attempts.

| Measurement | Median | p95 |
| --- | ---: | ---: |
| Submission | 156 ms | 2,110 ms |
| Queue wait | 1,404 ms | 4,872 ms |
| Submission to observed brief, including polling | 7,914 ms | 12,239 ms |

The proxy and cross-account checks passed. A separate instance restored all six databases, reproduced the export, continued a paused search, accepted the saved plan and retained preferences and quota enforcement. The pilot used synthetic data throughout. Live provider latency and capacity remain unmeasured. [Measurements](../benchmarks/queue-pilot.json) · [Queue and overflow tests](../tests/test_dispatch.py)

## Before the queue

On 13 December 2026, Caddy 2.11.9 proxied HTTPS to Uvicorn on the same Windows workstation. The lab used the repository reverse-proxy profile, a dedicated local CA trusted by the test client, and a synthetic live-source adapter with a 650 ms delay per job fetch. Five provisioned accounts submitted four bursts of five searches. This deliberately tests synchronized use with a small team.

| Check | Observed result |
| --- | --- |
| Run admission | 5 completed, 15 busy responses across 20 attempts |
| Submission latency | 125 ms median, 2.17 s p95 across all attempts |
| Accepted search to brief | 1.63 s median, 3.76 s p95 across the 5 completions |
| HTTPS and account access | Certificate verified. Secure session cookie worked. Anonymous, wrong-origin and cross-account requests were denied. |
| Provider allowance | Filled the synthetic jobs allowance separately from timing. New requests reached the expected stop code before and after restore. |
| Database restore | Quiesced the primary and copied five SQLite databases with integrity checks. A separate Uvicorn instance served an identical export, resumed a paused run and enforced the restored quota. |

This earlier pilot measured only five completed searches. Its completion times exclude the other fifteen attempts, so the two latency distributions cover different populations. [Earlier measurements](../benchmarks/shared-pilot-result.json)

Reproduce with an installed Caddy binary and a new local run directory. The script starts and stops its own processes, verifies HTTPS with its generated CA, and uses synthetic data throughout.

```powershell
uv run --locked python scripts/check_shared_pilot.py --caddy PATH_TO_CADDY --run-dir tmp/pilot-check --output tmp/pilot-result.json
```
