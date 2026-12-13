# Signal lab

Open a saved brief and choose **Signal lab** next to **Run notes**. This is an experimental inspection tool. It uses the current catalog and authorized evidence on the server without making a jobs or Gemini call. Brief totals, benchmark decisions, saved evidence and exports stay unchanged.

## What to look for

1. **Related roles** shows up to five other India catalog titles with a shared skill. Select a role to see the shared and additional skills. For sets A and B, the score is the weight of the intersection divided by the weight of the union. Each skill weighs `1 + ln((1 + role_count) / (1 + roles_with_skill))`. Aliases resolve to a single anchor. Ties break by title. These are catalog suggestions even for a US search. A high score cannot establish market demand, candidate suitability or title equivalence. A recruiter review of the top five remains outstanding.
2. **Skill connections** starts with verified requirements when available. **All mentions** includes preferred and incidental references. The server rechecks each saved quote against its posting, canonicalizes aliases, and counts each skill once per posting. Selecting a skill changes the denominator. For example, if three of five ads requiring A also require B, the share is 60%. The reverse share depends on how often B is required. Open a pair to see its posting IDs and available source links. Source descriptions stay on the server.
3. A connection requires at least 15 snippets and three unique postings supporting the pair. These are exploratory sample floors, not statistical significance tests. At most 24 pairs are displayed, ranked by support then name. The individual skill index remains available with sparse evidence. Incomplete runs retain their coverage warning. The local title analyzer generally supplies mentions only.
4. **Review queue** presents up to 12 possible reposts and 12 borderline role decisions. Reposts use the [existing similarity rule](india-depth.md). A changed salary under the same ID is a conflict for inspection in the brief. Role checks consider only accepted ads and explicit role exclusions after eligibility screening. Rank by title-token Jaccard overlap nearest 0.5. Skip clear title matches (at least 0.6 for included ads), zero-overlap exclusions, and exclusions below 0.33 without a shared catalog skill. These thresholds prioritize inspection only.
5. Choose a label, replace it or **Clear label**. Labels are private annotations. They cannot merge postings, override a finding or train a model. A new run is needed to change the report. Decisions store owner, source, run ID, case digest and choice in `web.db`. Include this file in account erasure and backup procedures. Revocation prevents subsequent access to the run. It does not physically erase the journal. Cases are bound to their evidence and review version.
6. **Watchlists** adds quality checks on the sixth consecutive weekly qualifying capture under the same signature. The trailing baseline uses the preceding five to eight observations spaced seven UTC dates apart. Missing and ineligible periods reset the series. A same-day duplicate does not add an observation. A flag requires an absolute deviation above 3.5 times scaled MAD (1.4826 times median absolute deviation) and a material change. Volume needs both five postings and 25% of the baseline median. Comparable coverage needs 20 percentage points. Supported pay needs 25% and a supported median in every baseline period. A flat baseline still requires a material change. Gaps and incomplete captures remain visible. Flags never remove observations or imply a provider outage or hiring growth.

## Contracts and checks

`GET /api/v1/live/runs/{run_id}/signals` returns catalog matches, distinct skill indexes, pair supports, linked posting metadata, coverage warnings and review items. `POST /api/v1/live/runs/{run_id}/signals/review` accepts the supplied case `key` and a `choice` of `same` or `distinct` for a pair, `relevant` or `unrelated` for a role, or `clear`. Both require current evidence access. The POST uses the same session, origin and request header protections as the rest of the app. Unrecognized or stale cases fail closed.

```sh
uv run --locked pytest -q tests/test_signals.py tests/test_shadow.py tests/test_shared_workspace.py
npm --prefix frontend run test:e2e -- signals.spec.ts
```

The tests exercise support and denominator rules, missing weeks, flat histories, isolation, revocation, label persistence, corrections and unchanged exports. Browser workflows run under offline pytest. These checks do not estimate recruiter accuracy or alert false-positive rates.

## Optional offline classifier study

`scout.shadow` fits a fixed regularized logistic baseline in memory. It has no runtime integration. Only use a separately approved, independently adjudicated feature study derived from Adzuna. Do not supply postings, candidate data, personal identifiers, model guesses as truth, or unreviewed application labels. The command requires an operator attestation. It cannot verify contractual permission.

```sh
uv run --locked python -m scout.shadow --authorized private-study.json
```

Keep studies outside version control. The JSON object is limited to 5 MB and 10,000 rows. Supply `task` (duplicate or relevance), `source` (Adzuna), opaque `authorization` and `reviewer` references, `expires` (UTC date), `adjudicated` (true) and `examples`. Each example includes the following fields.

| Fields | Meaning |
| --- | --- |
| `key`, `employer`, `city`, `cluster` | Stable pseudonymous row and grouping tokens. Cluster connected reposts before splitting. |
| `language`, `sector`, `day` | Slice tokens and observation date in YYYY-MM-DD. |
| `split`, `label`, `baseline` | train or holdout, adjudicated Boolean outcome, frozen current Boolean decision. |
| `title_overlap`, `text_overlap`, `skill_overlap` | Numbers from zero to one. Use token and canonical skill set Jaccard overlap, zero for an empty union. Compare the two ads for a duplicate task. For relevance, compare the role profile to the ad title, snippet and skills respectively. Freeze preprocessing in the study record. |

Holdout dates must follow training. Employers, cities and duplicate clusters must be disjoint. Require at least 30 training and 15 holdout observations per class. These minimums screen small studies and do not authorize deployment. The script reports precision, recall, false decisions, Brier score, uncertain scores, timing, study digest and slices of at least ten rows. Scores between 0.25 and 0.75 are counted as uncertain. Comparative metrics use a fixed 0.5 threshold on all examples. No weights are saved.

**Release decision** Keep the existing deterministic decisions. No approved labeled study, domain sign-off or measured improvement in field precision is available. Before any promotion, record authorization, adjudication, data and code versions, calibration, false positives by slice, reviewer sign-off, expiry and rollback. Disable the experiment if results regress. Forecasts remain off until multiple consistent seasonal cycles and rolling-origin tests beat last-value and seasonal baselines with adequate interval coverage.
