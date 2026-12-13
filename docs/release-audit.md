# MarketScout release audit

**13 December 2026 · single-host release.** Use the app for private research. The HTTPS pilot used local TLS and offline pytest. Public hosting, authorization to redistribute live postings and independent reviewer labels remain outside this verification.

## Checks by phase

| Area | Release evidence and guardrails |
| --- | --- |
| Foundation | [Source permissions](evidence-and-permissions.md) govern the browser, CLI and exports. Report access is checked again after rendering. Regression tests revoke a run while constructing evidence, export, comparison and memo responses. |
| 1 · Workspace | [Projects](projects.md), library, pending work, keyboard navigation, reduced motion and compact layouts have browser tests. Original clarification and plan approval retain the run ID. |
| 2 · Decision board | The [three-city browser test](../frontend/e2e/decision.spec.ts) verifies a synthetic INR 62,500 difference and two blocked pairs. Reopening JSON requires a matching authorized preview. A modified median is rejected. Salary IDs must belong to the observed sample. Disclosure ratios must match supporting IDs. |
| 3 · Questions | [Offline evaluation](ask-my-markets.md) produced 120/120 correct project outcomes and 148/148 supported citations. Raw lexical example retrieval found 22/32 within five, so example discovery remains weaker than final answer routing. The single-brief selector improved from 24/52 to 52/52 on the known direct subset after adding Hindi, mixed-language and English count and pay phrasing. These are regression results on reused cases. |
| 4 · Studio | [Private drafts](job-description-studio.md) have ownership, expiry, stale-write and deletion tests. Check the original, edited document and evidence separately. No edited text changes a saved brief. |
| 5 · Queue | [Dispatch tests](../tests/test_dispatch.py) cover acceptance, cancellation, budget rollback and recovery. A five-account local HTTPS run accepted 20 submissions, queued 16 behind other work, completed 20, rejected zero and lost zero. No duplicate jobs calls occurred. Median queue time was 2.02 s and p95 was 5.90 s. End-to-end p95 was 9.91 s with simulated provider latency. |
| 6 · Watchlists | [History tests](../tests/test_watches.py) cover missing weeks, repeated postings, failed searches, changed filters and scheduling idempotency. Automatic live Adzuna refresh stays disabled. |
| 7 · India and Adzuna | Adzuna is the sole live feed. Two private saved reports were checked without new searches. A separate local check across three real saved markets blocked all three mismatched pairs. No private postings were uploaded. |
| 8 · Signals | [Signal tests](../tests/test_signals.py) cover sparse cohorts, citation support, reversible judgments and weekly continuity. Shadow classifiers and forecasts remain outside production ranking. |
| 9 · Collaboration | The [HTTPS rehearsal](../scripts/check_shared_pilot.py) verified certificate trust, account isolation, expired links, quota exhaustion and six restored databases. Old sessions failed after restore. Memos stayed private. Exports, currency preferences and paused workflows survived. |

## Reproduce offline

Follow the [setup instructions](../README.md#quick-start) using the locked dependencies. Leave credentials out of the test environment. Install Chrome or use the bundled browser as in [CI](../.github/workflows/checks.yml).

```sh
uv run --locked ruff check src tests scripts
uv run --locked pytest -q -m "not live"
uv run --locked python -m scout.evaluate_questions
uv run --locked python scripts/evaluate_markets.py --split holdout --output scores.json --review-pack review.json
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run test:e2e
```

Keep the generated files outside version control. The [review protocol](ask-my-markets.md) separates the blank question sheet from scores. The 120 cases contain 89 distinct question texts across markets. Independent labels and a fresh prospective set are needed before making a general accuracy claim.

## Stop and rollback

1. Set `SCOUT_DISABLE_LIVE=1` before launch or create `STOP_LIVE` in the active data directory. In shared mode also check the parent workspace. Keep the marker in place until the operator clears the incident. A request already sent to a provider cannot be recalled.
2. Drain work, stop the single worker, and use the [backup and restore process](team-review.md). Use a separate directory for rollback. Keep removals, invalidated sessions and revoked access in force. Never point two workers at one database set.
3. Start the previous compatible build against the isolated copy with outbound work disabled. Check readiness, owner mappings, authorized exports and finding IDs before switching traffic. Stop if any check differs. Rehearse re-upgrade on that copy too.
4. The local rehearsal ran the candidate, commit `2bee894`, then the candidate again. All three matched for 24 ownership rows from the disposable team pilot and JSON and Markdown exports from two separate private Adzuna reports. All 38 finding endpoints returned the expected references and 211 contributing posting links, including repeats across findings. This verifies local upgrade compatibility only. It cannot establish external availability or a recovery SLA.

## Public release conditions

The [reviewer profile](reviewer-deployment.md) serves explicitly shared decision memos without provider credentials. A public service still needs an approved HTTPS host with persistent storage, an enforceable zero-overage limit and a restore on a separate host. Do not publish a private research database or enable live team searches without the appropriate provider permissions.
