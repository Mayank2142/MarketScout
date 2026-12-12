# Talent Market Scout · Technical write-up

## Architecture

The React workspace and CLI share a typed LangGraph run service. SQLite checkpoints retain the scope, pauses and search cursors. A separate evidence database stores postings, reviews, receipts and the final Pydantic brief. This keeps checkpoints small and lets reviewers reopen evidence and exports offline. [State reference](graph-state.md)

```mermaid
flowchart LR
    A[Interpret hiring request] --> B{Scope resolved?}
    B -->|Ask questions| C[Save clarification pause]
    C -->|Resume on same run| A
    B -->|Proceed| D[Select approved jobs query]
    D --> E[Fetch and verify postings]
    E --> F{Enough verified evidence?}
    F -->|Approved expansion remains| D
    F -->|Finish| G[Calculate and save brief]
```

The model proposes scope, selects approved job-search arguments and reviews bounded batches. Python checks the arguments and quotes, computes findings and records supporting posting IDs. One presentation rule serves the browser, Markdown and JSON. [Method and thresholds](quality-validation.md)

## Human-in-the-loop

Unresolved role or geography triggers an interrupt before jobs retrieval. The same thread resumes with answers for the active question IDs. The service rejects stale answers. A durable HTTP journal lets the browser recover an accepted action after restart, even before the first checkpoint.

## Failure modes

Public ads describe an observed sample. Missing dates or snippets reduce what can be inferred, so thin outlooks are provisional. Both live samples had just one comparable annual pay observation, so both withhold a salary benchmark. The supported-pay fixture makes the positive path reproducible. [Live samples](../samples/) · [Pay fixture](pay-evidence-fixture.md)

## What comes next

The shared pilot implements account ownership, quotas, HTTPS and database restore. Its synchronized test returned 15 busy responses across 20 requests. Measure expected team traffic before rollout and add bounded queuing if the bursts are representative. [Pilot measurements](shared-pilot-results.md)
