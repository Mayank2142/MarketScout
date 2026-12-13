# Verify the assessment workflow

Use the [locked local setup](../README.md#quick-start). The public Cloudflare workspace hosts review rooms only. The Python graph, checkpoints and private Adzuna evidence run on the research host. No public service has access to provider keys.

## Select the execution mode

| Mode | Settings | Behavior |
|---|---|---|
| Local analysis | Adzuna keys, transfer disabled | Live Adzuna searches, catalog intake, local selection, skill and pay checks. No model reviews the ads. |
| Gemini-assisted | Adzuna keys, Gemini key, authorized transfer enabled | Gemini interprets the request, selects approved tool arguments and reviews postings. Python verifies evidence and computes metrics. |
| Assessment | Same permissions plus `--live --assessment` or server flag `SCOUT_ASSESSMENT_MODE=1` | Block a search if Gemini review cannot be configured. A provider failure remains visible and cannot silently switch to local analysis. |

For model-assisted searches, set `GEMINI_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `ADZUNA_COUNTRIES=us,gb,in` and an available `GEMINI_MODEL` privately. Enable `SCOUT_ADZUNA_MODEL_TRANSFER=1` only with applicable clearance. Scope environment overrides to the authorized process. Restart a running server after changes. Configuration checks do not prove upstream connectivity or available quota. Attempts may cost money.

## Run both paths privately

Leave plan review off for the direct run. Use the same data directory, model and permission settings through resume. These example commands create new live runs.

```sh
uv run --locked python -m scout.cli --live --assessment run --request "Data Analyst, Bangalore"
uv run --locked python -m scout.cli --live --assessment run --request "Engineer, Texas"
uv run --locked python -m scout.cli --live --assessment inspect RUN_ID
```

The direct request should reach retrieval without questions. For the second, check for `clarify_interrupt`, one to three relevant questions, zero jobs calls, and the same run and interrupt IDs after reopening. Use the IDs and order actually returned. For a discipline question followed by a market question, a resume command looks like this.

```sh
uv run --locked python -m scout.cli --live --assessment resume RUN_ID --interrupt INTERRUPT_ID --answer "r1-q1=Mechanical Engineer" --answer "r1-q2=Austin, Texas, United States"
```

Check for a saved brief, zero unfinished calls and a stopping reason. A partial result can meet the target when a prior search variant hit a page cap. Report that limitation. The original dated 30-day cohort drives the outlook even when retrieval widens.

## Audit and export locally

Use the original request text, journey and run ID. A saved export makes no provider calls. Use a new directory for every distinct publication.

```sh
uv run --locked python -m scout.cli --live sample CLEAR_ID --request "Data Analyst, Bangalore" --journey clear --output-dir output/assessment/clear
uv run --locked python -m scout.cli --live sample AMBIGUOUS_ID --request "Engineer, Texas" --journey ambiguous --output-dir output/assessment/ambiguous
```

Each bundle contains `brief.json`, `brief.md`, `conversation.md` and `evidence-index.json`. The verifier compares findings against saved rows, queries and usage. For new Gemini bundles it also checks that selected tool arguments match every fetched page and that accepted IDs occur in successful review receipts. No fresh inference is needed. A verified zero-result search cannot demonstrate actual posting review.

## Recheck a saved report offline

Stop writers and back up the complete workspace before upgrading. Use the same data directory as the original run. Replace `RUN_ID` and `PRIVATE_DIR` in these commands. No provider keys are needed for offline rechecking.

```sh
uv run --locked python -m scout.cli --live --data-dir PRIVATE_DIR reverify RUN_ID
uv run --locked python -m scout.cli --live --data-dir PRIVATE_DIR export RUN_ID --format json
uv run --locked python -m scout.cli --live --data-dir PRIVATE_DIR export RUN_ID --format md --revision 0
```

The live flag identifies the stored source. Reverification reads the original accepted postings, checks receipts, recalculates pay and skill evidence and appends a revision only when the rules changed. A repeat under the same rules verifies the current result. A stale concurrent writer must reopen the latest revision. Failed validation leaves the previous brief in place. A recheck cannot fix an incorrectly scoped search or missing postings. Start a new authorized run for those cases.

Revision zero identifies the original. A numbered revision identifies its parent, source run, verification time and rules fingerprint. Reopen the run after a recheck. A historical export carries a warning when superseded. The Markdown link uses the research workspace origin. From a downloaded file, reopen the run by ID in that workspace. Keep historical downloads separately. New JSON, Markdown, evidence indexes and the saved assistant use the current revision by default. Legacy v1 reports retain their mention-only recommendation policy.

The compatibility flag `sample --recheck-skills` now runs the same persistent recheck before writing a bundle. Always choose a new output directory. Keep provider results private unless separately cleared for redistribution. [Archived examples](../samples/README.md) retain their original model and provider provenance.

## Reviewer hosting gate

The [hosted review service](cloudflare-reviewer.md) accepts review work only. Live hosting needs a separately authorized, persistent HTTPS research host with enforceable free-only limits for storage, compute and provider usage. Application quotas alone cannot guarantee zero charges. Keep live access disabled until these conditions are confirmed. Follow the [shared workspace procedure](shared-workspace.md) with separate reviewer accounts. Verify a clear search, a paused search across a restart, same-run resume, both exports, cross-account denial, quota exhaustion and recovery before sharing a research URL.

## Offline checks

```sh
uv run --locked python -m pytest -q tests/test_assessment_edges.py tests/test_report_revisions.py tests/test_assessment.py tests/test_samples.py tests/test_workflow.py tests/test_gemini.py
```

The tests exercise the new mode guard, clear market routing, invented model filters, aliases, mixed and negated requirements, evidence links, supported pay, restart and resume. Synthetic jobs stay inside offline pytest.
