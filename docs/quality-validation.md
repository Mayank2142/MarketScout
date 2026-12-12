# Market Scout quality validation

## Compensation and comparison

The same server-side policy governs the dashboard, Findings, assistant and Markdown and JSON exports. Median and quartile findings show **Insufficient sample** below five comparable annual base-pay observations in one currency. Individual posting amounts remain available through evidence details. The dashboard shows the comparable share beside the median. A visible estimate is directional when the report is partial, confidence is low, fewer than 15 postings support it, or coverage is below 50%.

The two comparison cards show why each search stopped, how many postings were reviewed, and how much pay was comparable. Numeric differences require complete reviews, matching providers, role and work filters, capture dates and executed title/window variants, plus exhaustion of both approved scopes. Median differences additionally require the same currency and calculation version, at least 15 comparable observations and 50% coverage in each brief, and medium or high confidence. Disclosure differences require the same calculation version and at least 15 eligible postings per brief. These are product thresholds for comparing observed samples.

## Live market checks

| Scope | Relevant postings | Verified pay disclosures | Comparable annual pay | Result |
| --- | ---: | ---: | ---: | --- |
| Data Analyst in Bengaluru | 50 | 7 | 1 | No pay benchmark |
| Mechanical Engineer in Austin | 54 | 20 | 1 | No pay benchmark |
| Data Analyst in London | 37 | 21 | 5 | Directional pay estimate with partial review coverage |
| Registered Nurse in Chicago | 20 | 11 | 4 | Complete brief with no pay benchmark |

The London and Chicago briefs reconciled 20 findings each against saved evidence. The first Chicago attempt drifted to Illinois statewide after clarification. A scope guard now preserves an explicitly supplied city and state when the model drops part of the location. A city-scoped retry exhausted its initial analysis allowance. The final Chicago check used one 20-posting page, batches of 10, and completed after five model calls. These are point-in-time Adzuna samples. [Original assessment samples](../samples/)

The separate three-wave study measures the rate of usable pay benchmarks and same-wave market comparisons. Its results remain local. [Study protocol](market-study.md)

## Question evaluation

Run `uv run --locked python -m scout.evaluate_questions` to check the deterministic answers against the saved samples. Add `--live` to evaluate paraphrases and abstentions with the configured model.

The deterministic benchmark passed **10 of 10** cases. The first live evaluation passed **7 of 8** cases, returning posting count for a hiring-duration question. The assistant now abstains on time-to-fill questions before contacting the model. The recheck passed **8 of 8** cases, including seven real model selections or abstentions and one local guard. The cases cover disclosure, posting dates, skill mentions, sparse pay, out-of-market questions, applicant data, and hiring duration.

The holdout contains 11 questions on three synthetic saved briefs covering same-name cities, sparse pay, conflicting scopes and evidence, and unsupported hiring outcomes. It uses exact finding IDs and scores incorrect answers, incorrect refusals, and unavailable responses separately. [Frozen holdout](../benchmarks/brief-questions.json)

```sh
uv run --locked python -m scout.evaluate_questions --suite holdout --live
```

On 13 December 2026, `gpt-4.1-mini` passed **7 of 11** cases. Ten cases attempted model calls and one ran a local guard. Four answers and three refusals were correct. Two selections were incorrect, two cases fell back as unavailable, and there were zero incorrect refusals among the cases with an answer or deliberate abstention. The model returned an Illinois count for a question about Springfield, Massachusetts. For a supported median question it returned the median plus two unrequested quartiles. The non-AI baseline passed six refusals and missed all five paraphrased answerable questions. [First live result](../benchmarks/first-live-result.json)

The Springfield case is now a regression test. The geography guard checks explicit location qualifiers before model admission and verifies location quotes returned with answer candidates. The first new suite recorded 9 of 13 passes and four false refusals because the model echoed saved locations as question quotes. With that case handled, the fresh final suite passed 10 of 12 cases, including four local guards. Eight cases attempted the model. It had zero wrong answers, zero false refusals and two unavailable responses. The unavailable cases involved sparse pay and a joint time-window and skills statistic. [Intermediate result](../benchmarks/holdout-v2-first-live.json) · [Final held-out result](../benchmarks/holdout-v3-first-live.json)

## Shared workspace checks

HTTPS API tests cover sign-in, denied anonymous and cross-account requests, account revocation, key rotation, quotas across restarts, concurrent admission, and separation from the local data directory. Restart tests cover accepted starts with no checkpoint and recovery of a previously consumed resume without repeating the search. The shared test checks that quota, ownership and the pending action survive together. Workspace-wide provider allowances are exercised across two accounts and both workflow and assistant paths, using local reservations. [Shared workspace setup](shared-workspace.md)

The Caddy pilot verified the HTTPS and backup-restore paths on loopback. Fifteen of 20 synchronized submissions received busy responses. Live-provider latency under team load and the target-host proxy still need measurement. [Pilot measurements](shared-pilot-results.md)

## Local regression checks

GitHub Actions runs Ruff, the Python suite, ESLint, Vitest, the production build and Chromium workflows from the lockfiles without provider credentials. Browser checks cover opening paused runs, recovery before the first checkpoint, comparison, sparse pay, evidence links and responsive layouts. The shared pilot uses a separate manual HTTPS and restore check. [Repository checks](https://github.com/Mayank2142/MarketScout/actions/workflows/checks.yml)
