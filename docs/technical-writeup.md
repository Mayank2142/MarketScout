# Talent Market Scout · Technical write-up

## Architecture

React and the CLI share one typed LangGraph workflow. SQLite checkpoints retain scope, pauses, and cursors. A separate evidence database holds postings, receipts, and the Pydantic brief. The split keeps checkpoints small and lets a reviewer audit a saved run offline. [State reference](graph-state.md)

```mermaid
flowchart LR
    A[Interpret hiring request] --> B{Scope resolved?}
    B -->|Ambiguous| C[Clarification pause]
    C -->|Resume on same run| A
    B -->|Resolved| D{Review enabled?}
    D -->|Yes| E[Plan approval pause]
    E -->|Edit scope| A
    D -->|Direct search| F[Select query and fetch]
    E -->|Approve| F
    F --> G[Filter postings and merge reviews]
    G --> H{Enough verified evidence?}
    H -->|Remaining query or eligible expansion| F
    H -->|Finish| I[Calculate and save brief]
```

The model proposes scope, selects approved tool arguments, and reviews postings. Python verifies scope and evidence. LangGraph `Send` runs up to two batches concurrently. The merge commits validated records in stable posting order before deciding whether to fetch again. Python computes the figures and links them to saved posting references. [Method and thresholds](quality-validation.md)

## Human-in-the-loop

Ambiguous requests pause for clarification. Reviewers can also opt into pre-fetch plan approval. A role or location edit keeps the other filters and creates a fresh approval. Both pauses resume on the same thread. The SQLite-backed LangGraph Store supplies an optional account currency, fixed for that run after applying any explicit request. The action journal lets the browser recover a submission after restart.

## Failure modes

A malformed intake gets one repair. Unsupported role and location choices trigger clarification. The agent checks locality and work schedules before counting jobs, ties each skill to its own requirement, and separates base pay from benefits. Run Notes count approved, retrieved and exhausted queries. Both live briefs withheld pay benchmarks because each had one comparable annual observation. [Live samples](../samples/) · [Pay fixture](pay-evidence-fixture.md)

## What comes next

The shared pilot verified HTTPS and restore. Fifteen of 20 synchronized synthetic submissions received busy responses. Verify capacity on an external reviewer host and add bounded queuing if expected traffic warrants it. [Pilot measurements](shared-pilot-results.md)
