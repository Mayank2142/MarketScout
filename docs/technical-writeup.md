# Talent Market Scout · Technical write-up

## Architecture

The React workspace and Python CLI use the same run service. The service executes a typed LangGraph state machine and records intake, approved queries, pagination cursors, stop reasons and clarification state. One SQLite store persists checkpoints. Another persists posting evidence, reviewed records, request receipts and the final Pydantic brief. The split keeps the checkpoint small and lets a reviewer reopen evidence or download the report without provider access.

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

The model proposes a hiring scope, chooses from approved jobs-tool arguments and reviews bounded posting batches. The application validates those arguments before dispatch, checks quotes against source snippets, and uses Python to compute counts, compensation quartiles and confidence. Every measured finding carries supporting posting IDs. Both export formats come from the same saved brief.

## Human-in-the-loop

Unresolved role or geography routes to a LangGraph interrupt before jobs retrieval. The graph saves the questions and the interrupt ID on the same run as the request. Resuming requires answers for the current question IDs. The service checks the pause before it consumes a reply, which prevents an old form from advancing an already-resumed run.

## Failure modes

Public job ads represent the provider's observed sample. Missing snippets, dates and employers make skill and demand conclusions less reliable. Salary comparisons require a verifiable currency, period and advertised amount. The outlook uses observed posting activity as a proxy and stays unassessed when coverage is thin. A provider outage can produce a partial brief when there is verified evidence. Without verified evidence, incomplete retrieval yields an explicit failure. The offline suite and two fixture rehearsals exercised these paths. Live provider behavior remains unverified in this workspace.

## What comes next

Validate the full agent against the configured providers and produce two audited live examples. Use those runs to assess scope interpretation, pay disclosure coverage and the gap between the observed sample and the market questions customers actually ask. Shared access would require authenticated run ownership and measured concurrency limits.
