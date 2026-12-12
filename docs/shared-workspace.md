# Shared Market Scout workspace

The shared mode is intended for a small team on one host. It uses preprovisioned accounts, an HTTPS origin, and the existing checkpointed two-source worker.

## Configure the shared process

Set `SCOUT_SHARED_ORIGIN` to the exact browser origin, including an explicit port if the browser uses one. Set `SCOUT_DATA_DIR` to the intended parent directory. Start one Uvicorn process behind the reverse proxy, with the backend reachable only through the trusted proxy. Forward the browser Host and HTTPS scheme. Configure Uvicorn to trust forwarding headers from the proxy address only. The example uses a proxy on the same host.

~~~powershell
$env:SCOUT_SHARED_ORIGIN = 'https://scout.example.com'
$env:SCOUT_DATA_DIR = 'data'
uv run --locked python -m uvicorn scout.api:app --host 127.0.0.1 --port 8765 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1
~~~

The server rejects mismatched origins and reserves the shared data directory with a process lock. Shared reports, accounts and checkpoints reside under the `shared` subdirectory. [FastAPI deployment behind a proxy](https://fastapi.tiangolo.com/advanced/behind-a-proxy/)

## Provision an account

~~~powershell
uv run --locked python -m scout.shared --data-dir data --create researcher
~~~

Creation prints a generated access key once. Deliver it through an approved channel. Run the same command with `--rotate researcher` to issue a replacement key, or with `--revoke researcher` to disable the account. The account database stores digests of access keys and session tokens. Browser sessions use Secure, HttpOnly, SameSite cookies and expire after 12 hours. Rotation and revocation invalidate existing sessions. A revoked account retains its run ownership, and rotation can restore access.

An authenticated account can list, inspect, resume, export, and compare only runs it owns. An unknown or foreign run returns 404. Session changes create a fresh query cache for the next account. The worker continues a run already admitted before revocation.

## Limit provider work

| Variable | Default | What it counts |
| --- | --- | --- |
| `SCOUT_SHARED_RUNS_PER_DAY` | 20 | New fixture and live runs per account |
| `SCOUT_SHARED_LIVE_RUNS_PER_DAY` | 4 | New live runs per account, within the total allowance |
| `SCOUT_SHARED_AI_PER_DAY` | 10 | Model question attempts per account |
| `SCOUT_SHARED_LIVE` | 0 | Set to `1` when the account permits shared live use |

Allowances reset at midnight UTC and persist across restarts. A retry of the same run ID and request keeps the original admission. Existing per-run provider caps still apply during resume and recovery. These limits count admitted operations and model attempts. The provider account remains responsible for billed usage.

Live mode is disabled by default. Confirm actual provider limits and terms before enabling it for a team. [Adzuna API terms](https://developer.adzuna.com/docs/terms_of_service)

## Operations

- Back up the entire shared directory as a consistent set, including account data, evidence and checkpoints. Test restoring it on an isolated host. Set retention and deletion procedures before onboarding users.
- Configure proxy rate limits and session auditing for the deployment. Track storage growth, provider usage and service availability with the safe outcome codes and counters.
- Test the intended proxy and TLS configuration, browser sign-in, recovery and representative concurrent use before opening access. The local checks exercise HTTPS session handling, cross-account denial, atomic quotas and restart behavior.
