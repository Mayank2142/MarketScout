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

A compact `30 h/wk` schedule once triggered the 40-hour fallback. A vague answer also became a city, and SQL required for another team appeared in recommendations. Current checks validate the approved query again before dispatch, handle compact schedules and check adjacent role denials. Unrecognized phrasing and truncated snippets can still hide exclusions. Unclear location or work-mode constraints require clarification. A malformed intake gets one repair. [Regression tests](../tests/test_scope_and_evidence.py)

Historical public samples have one comparable annual pay observation each, below the five needed for a band. Reverification appends a revision and preserves the original. A wrong market needs a new search. [Archived samples](../samples/) · [Pay fixture](pay-evidence-fixture.md)

## What comes next

The [local HTTPS queue test](release-audit.md) completed 20 submissions, including 16 queued, with simulated provider latency. The hosted workspace supports review only. Next, measure false skill requests and missed requirements on independently labeled snippets across more occupations. Posting volume alone cannot measure candidate supply.
