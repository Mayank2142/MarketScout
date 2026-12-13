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

Use `--recheck-skills` with a new output path to reapply current request-verification rules to the saved extractions in a v2 brief. This records a rule fingerprint in the derived bundle and leaves the original database unchanged. Other metric discrepancies still block packaging. Keep all live outputs private unless separately cleared for redistribution. The [historical samples](../samples/README.md) retain their original provider and model provenance.

## Offline checks

```sh
uv run --locked python -m pytest -q tests/test_assessment.py tests/test_samples.py tests/test_workflow.py tests/test_gemini.py
```

The tests exercise the new mode guard, clear market routing, invented model filters, aliases, mixed and negated requirements, evidence links, supported pay, restart and resume. Synthetic jobs stay inside offline pytest.
