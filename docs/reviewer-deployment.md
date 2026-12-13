# Reviewer HTTPS deployment

The current [hosted reviewer runs on Workers Free and D1](cloudflare-reviewer.md). The following instructions describe the alternative self-hosted deployment.

The [review profile](team-review.md) hosts account-bound decision memos over HTTPS. The app uses one Uvicorn worker and a dedicated volume. Caddy is the only trusted forwarding proxy. The profile rejects provider credentials. No job searches are available in this profile. Never mount a live workspace or a database snapshot.

## Start the reviewer workspace

On a host with Docker Engine and Compose, point the review hostname to that host and allow inbound TCP 80 and 443. Run from the project checkout.

```sh
export SCOUT_REVIEWER_ORIGIN=https://scout.example.com
export SCOUT_REVIEWER_BIND=0.0.0.0
docker compose -f ops/reviewer.compose.yml config --quiet
docker compose -f ops/reviewer.compose.yml up -d --build
docker compose -f ops/reviewer.compose.yml exec app python -m scout.shared --data-dir /var/lib/scout --create reviewer
```

Send the generated workspace access key through a private channel. Use the account CLI to rotate or revoke it after review. Create a distinct account for each participant. The profile rejects live submissions. It uses its own data volume. [Account management](shared-workspace.md#provision-an-account) · [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https)

For a loopback smoke test, set `SCOUT_REVIEWER_ORIGIN=https://localhost:9443`, `SCOUT_REVIEWER_HTTPS_PORT=9443`, and `SCOUT_REVIEWER_HTTP_PORT=9080`. The default bind is `127.0.0.1`. Use the test instance’s Caddy root certificate to validate the local HTTPS connection. A remote reviewer should use the host’s publicly trusted certificate.

## Verify reviewer access

1. Open the HTTPS URL from a separate network in a fresh browser session. Verify that the certificate is accepted and the reviewer key opens the workspace.
2. Create a project and use **Decision room** to write a manually cleared memo. Add a second account as a viewer. Confirm the project, notes and original runs remain inaccessible.
3. Open an expiring link after signing in as its named recipient. Revoke the link and verify that subsequent access is denied. Check a different account and anonymous session as well.
4. Verify the readiness probe and the backup and recovery procedure on the actual volume. Keep proxy certificates outside the app data directory.

The [local exercise](team-review.md#local-acceptance-exercise) used the Caddy executable and isolated workers. It does not verify a stable public deployment. Check billing controls, rate limiting, network exposure and recovery before granting external access.
