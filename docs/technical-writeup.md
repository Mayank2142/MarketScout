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

In [assessment mode](assessment-run.md), Gemini proposes scope, selects approved LangChain tool arguments and reviews Adzuna snippets. The default local mode uses catalog and text rules without sending ads to a model. Python verifies scope and evidence. LangGraph `Send` runs up to two batches concurrently. The merge commits validated records in stable posting order before deciding whether to fetch again. Python computes the figures and links them to saved posting references. [Method and thresholds](quality-validation.md)

## Human-in-the-loop

Ambiguous requests pause for clarification. Reviewers can also opt into pre-fetch plan approval. A role or location edit keeps the other filters and creates a fresh approval. Both pauses resume on the same thread. The SQLite-backed LangGraph Store supplies an optional account currency, fixed for that run after applying any explicit request. The action journal lets the browser recover a submission after restart.

## Failure modes

A malformed intake gets one repair. Unsupported role and location choices trigger clarification. Country conflicts pause retrieval. A city answer keeps the state. Ranged or conflicting weekly hours cannot create an annual benchmark. Both review paths check the full clause for negation and requirements belonging to another role. An offline recheck appends an audited revision without replacing the original. Short snippets can omit qualifications or the salary period. Run Notes count approved, retrieved and exhausted queries. Both historical public briefs withheld pay benchmarks because each had one comparable annual observation. [Live samples](../samples/) · [Pay fixture](pay-evidence-fixture.md)

## What comes next

The [local HTTPS queue test](release-audit.md) completed 20 submissions, including 16 queued, with simulated provider latency. The hosted workspace supports review only. Next, measure false skill requests and missed requirements on independently labeled snippets across more occupations. Posting volume alone cannot measure candidate supply.
