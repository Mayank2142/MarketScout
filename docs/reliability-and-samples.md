# Reliability and sample runs

The Python lock check, Ruff, and all 78 offline Python tests passed. Frontend lint, six Vitest tests, the production build, and 11 Chrome end-to-end tests also passed.

## Offline checks

| Case | Observed behavior |
| --- | --- |
| Search pages overlap or the provider revises its estimate | Pagination uses distinct source postings and keeps searching within the approved variant and caps. |
| An empty page reports unseen results | The run marks retrieval coverage incomplete. A search with no usable evidence returns a typed failure. |
| The provider sends an oversized retry delay | The run returns a rate-limit error after one attempt. The error and call count remain available in the run record. |
| A saved brief is invalid or belongs to a different run | CLI and HTTP reads return `invalid_saved_brief` with no brief content in the response. |
| A brief contains a plausible figure that differs from the stored evidence | The sample command recomputes the findings and rejects the bundle if the figures, evidence references or receipts differ. |
| A sample destination already contains different files | The command reports a conflict and preserves the earlier files. Repeating an identical export is safe. |

The wider test suite covers the 201-posting review, bounded calls, incomplete reviews, genuine zero results, restart recovery, stale clarification and safe evidence links.

## Audited fixture bundles

The local rehearsal generated `output/phase6-fixtures/clear/` for **Data Analyst, Bangalore** and `output/phase6-fixtures/ambiguous/` for **Engineer, Texas**. Each directory holds `brief.json`, `brief.md`, and `conversation.md`. Each run accepted six synthetic postings and passed the audit for 13 findings. The ambiguous run paused with zero jobs calls, reopened at the same interrupt, and resumed on the original run ID.

The packaging command reads the evidence database. It checks the original request against the saved fingerprint, verifies the clarification path and source mode, and recomputes market metrics using the committed postings. The verification compares figures, evidence references, recommendations, outlook, page receipts and usage with the saved brief.

```powershell
uv run --locked python -m scout.cli --fixture-search sample RUN_ID --request "Data Analyst, Bangalore" --journey clear --output-dir output/example-clear
```

## Live assessment samples

Add `OPENAI_API_KEY`, `ADZUNA_APP_ID`, and `ADZUNA_APP_KEY` to the local `.env`. Run the capability probe in the intended markets and verify the account quota. The current workspace probe reached the configuration check and made zero external requests.

Use a data directory dedicated to the assessment samples. Before starting each run, choose and retain its UUID so the run can be inspected or recovered if the terminal session ends. Use the exact original request again when packaging that run.

```powershell
uv run --locked python -m scout.probe --live --country in --title "Data Analyst" --location "Bengaluru"
uv run --locked python -m scout.probe --live --country us --title "Mechanical Engineer" --location "Austin, Texas"

$scoutData = 'data/assessment'
$clearId = [guid]::NewGuid().ToString()
uv run --locked python -m scout.cli --live --data-dir $scoutData run --run-id $clearId --request "Data Analyst, Bangalore"
uv run --locked python -m scout.cli --live --data-dir $scoutData sample $clearId --request "Data Analyst, Bangalore" --journey clear --output-dir output/live-samples/clear

$ambiguousId = [guid]::NewGuid().ToString()
uv run --locked python -m scout.cli --live --data-dir $scoutData run --run-id $ambiguousId --request "Engineer, Texas"
uv run --locked python -m scout.cli --live --data-dir $scoutData inspect $ambiguousId
```

Confirm the second run is at `waiting_input` with zero jobs calls. Answer each saved question using its displayed ID and the current interrupt ID. If the agent asks a second round, use the new IDs. Confirm the final brief uses the same run ID as the pause.

```powershell
uv run --locked python -m scout.cli --live --data-dir $scoutData resume $ambiguousId --interrupt INTERRUPT_ID --answer "ROLE_QUESTION_ID=Mechanical engineer" --answer "LOCATION_QUESTION_ID=Austin, Texas"
uv run --locked python -m scout.cli --live --data-dir $scoutData sample $ambiguousId --request "Engineer, Texas" --journey ambiguous --output-dir output/live-samples/ambiguous
```

Inspect the saved scope, support counts, coverage notes and a representative finding's evidence for each run. Review the transcript for shareable content and check provider permissions before copying the live bundles to the submission's `samples/` directory. The local SQLite files and credentials stay outside the submission.
