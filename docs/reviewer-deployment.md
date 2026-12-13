# Reviewer HTTPS deployment

> **Adzuna-only update.** The current app uses real Adzuna searches. Any fixture commands, example projects, synthetic schedules, model runs on synthetic data or fixture deployments below are historical. Synthetic job data is restricted to offline pytest. See [current setup and verification](india-depth.md).

This profile serves the existing MarketScout UI and API on one host using synthetic postings. It needs a Docker Compose host and an HTTPS hostname routed to it. The app runs on a private container network with one Uvicorn worker. Caddy handles HTTPS and is the only trusted forwarding proxy. The named data volume holds accounts, preferences, checkpoints and briefs.

## Start the reviewer workspace

On a host with Docker Engine and Compose, point the review hostname to that host and allow inbound TCP 80 and 443. Run from the project checkout.

```sh
export SCOUT_REVIEWER_ORIGIN=https://scout.example.com
export SCOUT_REVIEWER_BIND=0.0.0.0
docker compose -f ops/reviewer.compose.yml config --quiet
docker compose -f ops/reviewer.compose.yml up -d --build
docker compose -f ops/reviewer.compose.yml exec app python -m scout.shared --data-dir /var/lib/scout --create reviewer
```

Send the generated workspace access key through a private channel. Use the account CLI to rotate or revoke it after review. Fixture mode starts without Google Gemini or Adzuna credentials, and the profile rejects live submissions. It uses its own data volume. [Account management](shared-workspace.md#provision-an-account) · [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https)

For a loopback smoke test, set `SCOUT_REVIEWER_ORIGIN=https://localhost:9443`, `SCOUT_REVIEWER_HTTPS_PORT=9443`, and `SCOUT_REVIEWER_HTTP_PORT=9080`. The default bind is `127.0.0.1`. Use the test instance’s Caddy root certificate to validate the local HTTPS connection. A remote reviewer should use the host’s publicly trusted certificate.

## Verify reviewer access

1. Open the HTTPS URL from a separate network in a fresh browser session. Verify that the certificate is accepted and the reviewer key opens the workspace.
2. Start **Data Analyst, Denver, Colorado** with **Synthetic fixture**. Check the supported pay evidence and download Markdown and JSON.
3. Start **Engineer, Texas** with **Review search plan before fetching jobs** selected. Answer **Mechanical Engineer** and **Austin, Texas**, review the plan, and verify that approval finishes the original run.
4. Save a currency preference and pause another run. Restart the app service. Verify that the preference, earlier exports and paused run remain available and that the run resumes.
5. Back up the quiesced data volume and verify the copied SQLite databases on a separate instance. Check that it returns an identical export and can continue the restored pause. Keep the Caddy state volume with the deployment configuration.

The profile has one active fixture action at a time. Record run completion and busy responses on the external host before admitting a group of reviewers. [Local HTTPS and restore pilot](shared-pilot-results.md)

The repository includes two audited live briefs alongside the hosted workflow’s synthetic evidence. [Published live samples](../samples/README.md)

## Local verification

The Docker Compose stack passed a loopback HTTPS check with a trusted local CA and a temporary reviewer account. Both fixture journeys finished and exported reports. An app restart preserved the account session, export bytes, currency preference and pending plan. The plan resumed on its original run ID. The live submission endpoint returned 403.

A separate Caddy pilot restored five SQLite databases into a new service instance. It returned an identical JSON export, preserved the saved currency and quota, and continued the restored clarification through plan approval. Five accounts made 20 synchronized submissions against a synthetic provider, yielding five completed runs and 15 busy responses. [Restore and traffic check](../scripts/check_shared_pilot.py)
