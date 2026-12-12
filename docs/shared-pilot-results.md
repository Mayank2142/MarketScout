# Single-host HTTPS pilot

On 13 December 2026, Caddy 2.11.9 proxied HTTPS to Uvicorn on the same Windows workstation. The lab used the repository reverse-proxy profile, a dedicated local CA trusted by the test client, and a synthetic live-source adapter with a 650 ms delay per job fetch. Five provisioned accounts submitted four bursts of five searches. This deliberately tests synchronized use with a small team.

| Check | Observed result |
| --- | --- |
| Run admission | 5 completed, 15 busy responses across 20 attempts |
| Submission latency | 125 ms median, 2.17 s p95 across all attempts |
| Accepted search to brief | 1.63 s median, 3.76 s p95 across the 5 completions |
| HTTPS and account access | Certificate verified. Secure session cookie worked. Anonymous, wrong-origin and cross-account requests were denied. |
| Provider allowance | Filled the synthetic jobs allowance separately from timing. New requests reached the expected stop code before and after restore. |
| Database restore | Quiesced the primary and copied five SQLite databases with integrity checks. A separate Uvicorn instance served an identical export, resumed a paused run and enforced the restored quota. |

These timings use a synthetic provider on loopback. The busy responses show that synchronized users hit the single active live-run limit. For a pilot where bursts like this are normal, add a bounded durable queue before expanding access. For staggered access, keep the current worker and measure actual latency and busy rates through the intended host. [Recorded measurements](../benchmarks/shared-pilot-result.json)

Reproduce with an installed Caddy binary and a new local run directory. The script starts and stops its own processes, verifies HTTPS with its generated CA, and uses synthetic data throughout.

```powershell
uv run --locked python scripts/check_shared_pilot.py --caddy PATH_TO_CADDY --run-dir tmp/pilot-check --output tmp/pilot-result.json
```
