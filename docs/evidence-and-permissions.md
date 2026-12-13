# Phase 0 · Evidence and permissions

## Scope

This phase establishes the publication and access rules for the existing application. Projects, memo generation, indexing, embeddings and automatic refresh are outside this release. New consumers must authorize the user, resolve the source, check the intended action and use the same published view. Do not feed raw audit findings into a new chart, prompt, export, index or cache.

## Storage and version inventory

| Boundary | Record and role |
| --- | --- |
| Evidence | `evidence.db` uses schema version 2 with a layout check. `runs` stores the immutable raw brief, manifest and search cutoff. `pages` holds query/page receipts. `postings` holds source identity, disposition and verified analysis. `api_calls` holds attempts and outcomes. An exact v1 layout upgrades transactionally by adding `report_revisions`. Each row stores the verified brief and corresponding derived reviews keyed by run and number. Incompatible layouts fail closed. Back up the workspace before upgrade. Revoking the run blocks every revision. |
| Execution | `checkpoints.db` stores LangGraph checkpoints and pending writes. Reopen using the original thread. The admission journal precedes HTTP 202. It shares the accounts database in shared mode. |
| Identity | Shared accounts, sessions, owned runs and account/workspace allowances stay separate from the private workspace. The server resolves ownership before returning a run, evidence, comparison or export. Currency preferences use an account-scoped LangGraph store. |
| Origin | Browser fixture data lives under `search-fixtures/` within the selected workspace. Live data uses its parent. The API and CLI check the requested source, stored provider, fixture flag, mode and policy revision. Moving a database cannot make a synthetic brief eligible for live AI. |
| Versions | The start manifest pins provider, model ID, model parameters or offline adapter, prompt revisions, limits, review workers, policy revision, formula set, catalog and normalization digests. Catalog hashing includes the India aliases and role profiles. Normalization hashes a rules revision, skill dictionary and city aliases. Bump the explicit revision when changing logic. |
| Search | At the frozen UTC cutoff, the manifest records the approved plan including automatic plans. Attempted variants are recorded with job reservations, including calls that fail or never return. Executed variants require a committed page receipt. Repeated pages do not inflate the distinct variant list. |
| Publication | The formula set is v2. New Run Notes distinguish local, Gemini and offline test execution. Individual findings retain their own formula versions including base-pay-v7, title-evidence-v1 and requested-skill-v6. Outlook uses demand-pressure-v1. JSON run notes carry public version identifiers. Raw operational configuration stays local. |

Missing historical values remain unknown. Old completed reports are read without a backfill. Older pre-search runs can pin new versions when resuming, with missing earlier fields listed in `unknown_before_resume`. An incompatible captured run must be reopened with its matching configuration or started as a fresh run. Never invent a historical catalog from today's settings.

## Server policy

| Capability | Synthetic fixture | Adzuna personal research |
| --- | --- | --- |
| Read, inspect evidence, compare, answer locally | Yes, within the authorized scope | Yes, within the authorized scope |
| Local storage and manual search | Yes | Private, permitted purposes only |
| Local JSON and Markdown exports | Yes | For private research with attribution |
| Transfer evidence to a model | Off in the reviewer. Only the separate synthetic holdout evaluation can explicitly opt in. | Off by default. The server operator must confirm permission. Brief questions also require opt-in. |
| Embedding and redistribution | Only synthetic content is eligible. Do not share private prompts or notes. | Denied |
| Automatic refresh or unspecified actions | Denied | Denied |

These are application restrictions. Verify actual rights under the [provider terms](https://developer.adzuna.com/docs/terms_of_service) and any applicable agreement. No configuration flag creates legal permission. The synthetic pilot adapter is a separate restricted source used by the local load harness. Never pass it to external inference.

Only set `SCOUT_ADZUNA_MODEL_TRANSFER=1` on the server after clearance for sending provider evidence to the configured model. Restart after any change. With transfer disabled, standard live searches use local rules and Adzuna. Assessment mode stops before provider calls. Existing local reports, evidence and saved answers remain accessible within policy. Opt-in questions fall back to saved findings when transfer is disabled. The capability probe, intake-only and search-only verification are distinct operations that do not send job snippets for model review. Credentials, contact details and access keys do not belong in the manifest.

## Single publication path

1. Verify current session, owner, source, provider and action. Check both sides of a comparison independently. Never authorize by a citation digest.
2. Use `read_report` for stored reads and `publish_brief` for public claims. The projection preserves units, confidence, window, sample, caveat and attribution. It recomputes pay eligibility, summary and salary note. A duplicate finding ID invalidates the report.
3. Below five comparable observations, withhold median, quartiles and band. A visible estimate is directional if the report is partial, confidence is low, support is below 15 or coverage is below 50%. Never compare directional medians numerically. A permitted detail view can still show the individual posting amounts.
4. Every published finding and evidence row carries a reference with source, run ID, finding ID, optional posting ID, formula version and a SHA-256 digest of the visible projection and its scope. A redacted claim's digest must not encode the hidden salary. Digests identify content and are neither signatures nor access tokens.
5. The single-brief assistant checks geography and unsupported hiring-duration questions, selects only published finding IDs, validates quoted locations and rechecks authorization after model work. It has no persistent answer store. API responses use no-store. The browser discards inactive evidence queries and clears the workspace on account change. Visible pages periodically recheck access and revalidate on focus. Already downloaded files cannot be recalled.

## Revocation and deletion

The workstation operator can withdraw a completed report from application reads. Use the correct source switch and the directory containing its evidence database. The following example uses placeholders.

```sh
uv run --locked python -m scout.cli --fixture-search --data-dir PATH_TO_FIXTURE_DIRECTORY revoke-report RUN_ID
```

This records `revoked_utc` in the existing manifest. There is no public restore endpoint. After withdrawal the report is unavailable in the library, inspection, questions, comparisons, evidence and exports. The record and original receipts remain on disk for auditing. Access revocation is distinct from erasure. Account revocation invalidates sessions for that account. Close or refresh previously opened tabs when withdrawing access. Restore backups with current revocations applied before reopening the service.

Keep personal data only for the permitted purpose. On expiry or withdrawal of permission, stop collection, restrict the workspace, remove affected source data and copies including relevant checkpoints, backups and exports under the operator's retention procedure, and verify the result. Do not delete shared SQLite files while running. The application does not provide automated secure erasure. Keep the original synthetic data label when exporting.

## Synthetic release baseline

The [frozen benchmark pack](../benchmarks/evidence-phase0.json) runs without credentials. Counts are comparable observations over accepted postings.

| Scenario | Expected result |
| --- | --- |
| Denver | Complete, supported 20/20 |
| Austin | Complete, directional 6/6 |
| Senior remote Austin | Complete, insufficient 1/1 |
| One-attempt Denver | Partial, directional 20/20 |
| Exhausted empty pages | Complete 0/0, no benchmark |
| Provider timeout before first page | Failed with no brief |
| Finance Analyst in Bombay | Financial Analyst in Mumbai, supported 18/18 with finance skills |
| Uneven Denver disclosures | Complete, directional 5/20 |
| Contradictory snippet | SQL recommended, denied Python excluded |
| Stale postings | Complete 0/0 with scope exclusions |

The pack also checks blocked comparisons for partial execution, different roles and insufficient pay. Tests exercise alias normalization, drift, policy denial, suppressed-value digests, cross-account access, revocation during an answer and withdrawal across restart.

```sh
uv run --locked pytest -q tests/test_evidence_phase0.py tests/test_shared_workspace.py tests/test_web_api.py
uv run --locked pytest -q -m "not live"
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run test:e2e
```
