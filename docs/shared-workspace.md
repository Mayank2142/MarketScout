# Shared Market Scout workspace

> **Adzuna-only update.** The current app uses real Adzuna searches. Any fixture commands, example projects, synthetic schedules, model runs on synthetic data or fixture deployments below are historical. Synthetic job data is restricted to offline pytest. See [current setup and verification](india-depth.md).

The shared mode is intended for a small team on one host. It uses preprovisioned accounts, an HTTPS origin, and the existing checkpointed two-source worker.

## Configure the shared process

Set `SCOUT_SHARED_ORIGIN` to the exact browser origin, including an explicit port if the browser uses one. Set `SCOUT_DATA_DIR` to the intended parent directory. Start one Uvicorn process behind the reverse proxy, with the backend reachable only through the trusted proxy. Forward the browser Host and HTTPS scheme. Configure Uvicorn to trust forwarding headers from the proxy address only. The example uses a proxy on the same host.

~~~powershell
$env:SCOUT_SHARED_ORIGIN = 'https://scout.example.com'
$env:SCOUT_DATA_DIR = 'data'
uv run --locked python -m uvicorn scout.api:app --host 127.0.0.1 --port 8765 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1
~~~

The server rejects mismatched origins and reserves the shared data directory with a process lock. Shared reports, accounts and checkpoints reside under the `shared` subdirectory. [FastAPI deployment behind a proxy](https://fastapi.tiangolo.com/advanced/behind-a-proxy/)

The Caddy reference profile forwards to the loopback application port. Set `SCOUT_PROXY_ADDRESS` to the public hostname or private HTTPS origin and `SCOUT_HTTP_PORT` to the application port. `SCOUT_PROXY_BIND` defaults to loopback. Set it to the intended ingress interface for a reachable pilot. The reference profile was verified locally with a private CA. [Proxy profile](../ops/Caddyfile) · [Caddy reverse proxy documentation](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) · [Pilot evidence](shared-pilot-results.md)

## Provision an account

~~~powershell
uv run --locked python -m scout.shared --data-dir data --create researcher
~~~

Creation prints a generated access key once. Deliver it through an approved channel. Run the same command with `--rotate researcher` to issue a replacement key, or with `--revoke researcher` to disable the account. The account database stores digests of access keys and session tokens. Browser sessions use Secure, HttpOnly, SameSite cookies and expire after 12 hours. Rotation and revocation invalidate existing sessions. A revoked account retains its run ownership, and rotation can restore access.

An authenticated account can list, inspect, resume, export, and compare only runs it owns. An unknown or foreign run returns 404. Session changes create a fresh query cache for the next account. Revocation blocks new live search call reservations. Already dispatched calls and synthetic work can finish.

## Limit provider work

| Variable | Default | What it counts |
| --- | --- | --- |
| `SCOUT_SHARED_RUNS_PER_DAY` | 20 | New fixture and live runs per account |
| `SCOUT_SHARED_LIVE_RUNS_PER_DAY` | 4 | New live runs per account, within the total allowance |
| `SCOUT_SHARED_AI_PER_DAY` | 10 | Model question attempts per account |
| `SCOUT_SHARED_JOBS_CALLS_PER_DAY` | 50 | Adzuna call attempts across the workspace |
| `SCOUT_SHARED_MODEL_CALLS_PER_DAY` | 120 | Google Gemini call attempts across the workspace, including translation previews and brief questions |
| `SCOUT_SHARED_LIVE` | 0 | Set to `1` when the account permits shared live use |

Allowances reset at midnight UTC and persist across restarts. A retry of the same run ID and request keeps the original admission. Each live provider attempt requires a workspace slot and the applicable per-run or per-account slot. A dispatched failure or a process exit around dispatch can consume a slot. Synthetic fixture work stays outside provider allowances. Provider billing and client activity outside this shared process have their own limits.

Live mode is disabled by default. Confirm actual provider limits and terms before enabling it for a team. [Adzuna API terms](https://developer.adzuna.com/docs/terms_of_service)

## Recover an accepted action

The worker stores accepted actions in `accounts.db` alongside ownership and admission quotas. On restart, queued and interrupted actions resume automatically, even before the first graph checkpoint. For a parked failure, correct its cause and choose **Recover run** when available. Unconfirmed provider attempts stay charged and require reconciliation. Use **Needs input** for clarification and plan approval. See [queue limits, cancellation and the live stop switch](multi-market.md).

**Settings** stores each account’s optional report currency in the SQLite-backed LangGraph Store in `accounts.db`. Admission captures the preference with the start action. Editing the preference affects future runs. The brief records whether its currency came from the request or the saved account preference.

## Operations

Use [decision rooms and recovery](team-review.md) for account-bound review access, health checks, profiles and the current backup procedure. The restore tool disables accounts, removes grants and invalidates existing sessions.

- Back up the entire shared directory as a consistent set, including the account database with its action journal, `projects.db`, evidence and checkpoints. Test restoring it on an isolated host. Set retention and deletion procedures before onboarding users.
- [Projects](projects.md) are private to an account. Anyone with the same reviewer key shares its saved notes and boards. Use distinct accounts for separate users.
- Configure proxy rate limits and session auditing for the deployment. Track storage growth, provider usage and service availability with the safe outcome codes and counters.
- Validate the target host, its certificates and team workload before opening access. The local Caddy run verified HTTPS sign-in, account isolation, restore and synthetic burst behavior. [Pilot evidence](shared-pilot-results.md)
