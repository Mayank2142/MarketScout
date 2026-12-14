# Verify the assessment workflow

Use the [locked local setup](../README.md#quick-start). The public Cloudflare workspace hosts review rooms only. The Python graph, checkpoints and private Adzuna evidence run on the research host. No public service has access to provider keys.

## Select the execution mode

| Mode | Settings | Behavior |
|---|---|---|
| Local analysis | Adzuna keys, transfer disabled | Live Adzuna searches, catalog intake, local selection, skill and pay checks. No model reviews the ads. |
| Gemini-assisted | Adzuna keys, Gemini key, authorized transfer enabled | Gemini interprets the request, selects approved tool arguments and reviews postings. Python verifies evidence and computes metrics. |
| Assessment | Same permissions plus `--live --assessment` or server flag `SCOUT_ASSESSMENT_MODE=1` | Block a search if Gemini review cannot be configured. A provider failure remains visible and cannot silently switch to local analysis. |

For model-assisted searches, set `GEMINI_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `ADZUNA_COUNTRIES=us,gb,in` and an available `GEMINI_MODEL` privately. Enable `SCOUT_ADZUNA_MODEL_TRANSFER=1` only with applicable clearance. Scope environment overrides to the authorized process. Restart a running server after changes. Configuration checks do not prove upstream connectivity or available quota. Attempts may cost money.

## Verify what ran

For the browser, set `SCOUT_ASSESSMENT_MODE=1` in the private research environment alongside the authorized transfer flag and credentials. Restart the server. In the CLI use `--live --assessment` for the search and resume commands. If required settings are missing, resolve them before starting a run.

1. In the saved JSON check `run_notes.versions.execution_mode` is `gemini`. Record the model, cutoff and revision. A recheck updates verification rules while the original search time stays fixed.
2. For a run with accepted ads, confirm positive `run_notes.counts.model_selections` and `model_review_calls_ok`. Check the title, country, location and days on each saved search. Use the sample command below to reconcile the actual receipts. Attempt counts by themselves are insufficient.
3. Check the conversation, stop reason and coverage. Verify the support count of a finding against the distinct posting IDs in its evidence index. A partial brief can reach the posting target.
4. For a paid hourly role, check disclosure separately from annual comparability. A stated 30 h/wk at USD 50/hour yields USD 78,000 over 52 weeks. With 40 stated paid weeks the same rate produces USD 60,000. Verify the schedule in the pay evidence drawer. A minimum, conflicting hours, an inclusive package or a variable schedule cannot justify one exact base-pay figure. A closed salary range contributes its midpoint. Four comparable postings out of six stay below the minimum of five. A separate, stricter threshold applies to numeric comparisons.
5. Inspect the recommended skills separately from mentions. An unrelated team's requirement may appear in mentions. A requirement attached only to another role must stay out of the recommendation.

The public examples retain the execution history of the older OpenAI implementation. They show the two user journeys and thin-pay behavior. The [supported-pay example](pay-evidence-fixture.md) and [offline regressions](../tests/test_scope_and_evidence.py) exercise current logic without new provider transfers. No real listing redistribution is implied by permission to process it privately.

## Recheck decision quality offline

Run `uv run --locked python -m pytest -q tests/test_market_decisions.py`. Provider traffic is blocked in these tests. A user who rejects Austin must never dispatch an Austin query. A calendar clarification must preserve the work arrangement and currency after restart. Review the approved plan before the first page and the actual arguments after expansion.

The pay cases require an exact amount for supported schedules and a recorded reason for exclusions. Five matching listings at USD 50 per hour, 30 hours per week and 40 paid weeks give USD 60,000. Cross-city rates are withheld. Check skill ownership separately from mention counts. The impact cases check the API, Markdown, JSON, assistant and comparison against expected results.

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

## Verify a decision

In the [decision tests](../tests/test_market_decisions.py), the graph reopens a Texas clarification after restart. A stale Austin proposal after an explicit correction to Dallas must result in zero job calls. The publication tests use five distinct listings to check the API, evidence, Markdown, JSON and saved-answer behavior at the salary threshold. A verified six-month rate must carry six paid months to the [evidence table](../frontend/src/features/report/Explorer.tsx). An unresolved two-city rate cannot establish a benchmark.

```sh
uv run --locked python -m pytest -q tests/test_market_decisions.py
```

See [aggregate Gemini evidence](quality-validation.md#market-decision-verification) for results on stored live runs. Keep original postings and provider receipts private.

## Offline checks

The [language regression suite](../tests/test_assessment_language.py) covers 90 input cases, 19 downstream outcomes and three assessment-mode API checks. The [variation tests](../tests/test_intent_variations.py) cover plan edits, weekly hours, competing pay and applicant context. The [separate challenge set](../tests/test_language_challenge.py) checks false promotions and missed requests independently. These cases are now regression tests. Their pass rate cannot estimate accuracy on unseen employer postings.

```sh
uv run --locked python -m pytest -q tests/test_assessment_language.py tests/test_intent_variations.py tests/test_language_challenge.py
```

For existing runs, use the saved-report recheck above. Prompts and text rules are versioned. A pause made with incompatible settings requires the original configuration or a fresh request. Do not overwrite a frozen run manifest.

```sh
uv run --locked python -m pytest -q tests/test_scope_and_evidence.py tests/test_assessment_edges.py tests/test_report_revisions.py tests/test_assessment.py tests/test_samples.py tests/test_workflow.py tests/test_gemini.py
```

The tests exercise the new mode guard, clear market routing, invented model filters, aliases, mixed and negated requirements, evidence links, supported pay, restart and resume. Synthetic jobs stay inside offline pytest.

The regression suite includes 75 scope and evidence challenges and nine follow-up cases that take the failures through retrieval or export. Additional cases cover edited plans, partial-day requests, abbreviated schedules, sparse pay and short model quotes. These tests deliberately exercise known failures. They do not measure real-market accuracy or Gemini's live error rate.
