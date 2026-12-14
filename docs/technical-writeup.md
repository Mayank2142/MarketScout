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

Five test ads at USD 50/hour with “Hours: 30 per week” once produced USD 104,000 instead of USD 78,000. The verifier now distinguishes a missing schedule from an unclear one. At 40 paid weeks that same schedule yields USD 60,000. An ad can omit a seasonal limit entirely. At USD 40/hour for 35 hours/week, assuming 52 weeks instead of 40 overstates pay by USD 16,800. We exclude recognized ambiguous limits. Confirm the schedule before quoting pay. [Regression tests](../tests/test_intent_variations.py)

The graph asks again for an uncertain market and checks every query against the confirmed city or state. Skill checks use the enclosing clause and job level. A multi-city rate list can leave the brief without a benchmark. Ask the employer for one local base rate. Truncation can hide an exception to a skill requirement, so confirm it before screening. Each [historical sample](../samples/) has one comparable salary. Reverification preserves the original, while a wrong market requires a new search. [Supported-pay test](pay-evidence-fixture.md)

## What comes next

The [local HTTPS queue test](release-audit.md) completed 20 submissions, including 16 queued, with simulated provider latency. The hosted workspace supports review only. Two private review packets await independent labels. Measure missed requirements and false promotions separately. Posting volume alone cannot measure candidate supply.
