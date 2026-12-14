# Market Scout quality validation

> **Adzuna-only update.** The current app uses real Adzuna searches. Any fixture commands, example projects, synthetic schedules, model runs on synthetic data or fixture deployments below are historical. Synthetic job data is restricted to offline pytest. See [current setup and verification](india-depth.md).

## Confidence and recommendations

| Label | Evidence gate |
| --- | --- |
| High | At least 50 supporting postings and at least 80% coverage, where the metric permits High. |
| Medium | At least 15 supporting postings and at least 50% coverage, where the metric permits Medium. |
| Low | Support or coverage falls below those gates, or the metric is limited to Low. |

The support count traces to posting IDs. Coverage reflects the metric's usable data, such as dated ads, known employers, available snippets, or comparable pay. Count and coverage serve different purposes. A small complete sample can still be thin, while a larger sample can have too many missing inputs. Caps for partial results, employer concentration and snippet-only findings keep the confidence level aligned with the evidence. These rules are reporting heuristics.

Hiring outlook uses posting activity and employer participation in the original 30-day cohort. It requires at least 30 dated postings and at least 80% date and employer coverage. Partial or thin samples show **Competitive · Provisional · Low confidence**, with a one-line reason. This measures observed demand pressure.

Requested skills require exact, verified positive context. Counts use one canonical skill per posting, rank by total explicit requests, and break ties by required counts and then by name. Contextual skill mentions are still visible as separate findings. The title recommendation needs at least two postings and at least one-quarter of the relevant sample for an in-scope title variant. The approved role is the fallback. [Metrics](../src/scout/metrics.py) · [Skill grounding](../src/scout/grounding.py)

## Interpretation checks

The shared [intake rules](../src/scout/intent.py) resolve supported filters independently of a proposed model scope. A rolling 14-day limit survives edits, pagination and expansion. The checkpoint stores both a source ID and the matched wording. Calendar days, ambiguous currency and unsupported experience constraints require clarification. City shorthand uses a limited set of state and city pairs. Supplying a city and state explicitly supports other localities. The system checks agreement with the request and returned posting hierarchy. It has no global city registry.

The [language challenge](../tests/test_language_challenge.py) uses eight negative skill cases, eight positive cases, eight pay decisions and four scope variants. On the first run, one negative example promoted SQL from “a different role.” All eight positive requests were found. The ownership check now covers that construction. These examples are developer-authored and part of the regression suite. Independent review of a separate sample remains necessary to estimate field accuracy.

## Compensation and comparison

A verified disclosure can have no usable annual amount. The verifier separates two-sided base pay from bounds and conflicting claims, including alternatives within the same sentence. A named bonus stays outside base pay. Hourly conversion requires full-time evidence. Multiply verified hours per week by stated paid weeks, using 52 only without evidence of a limited year. An explicit seasonal schedule needs a verified duration. With no schedule evidence a labeled 2,080-hour assumption is allowed. Parenthesized floors and ceilings remain bounds. Packages including bonuses or tips cannot establish base pay by subtraction. Unresolved schedule text, such as “Hours: 40.00” without a period, blocks annualization. A provider estimate cannot turn an explicit minimum into an exact salary. The [mixed sample test](../tests/test_intent_variations.py) reconciles seven disclosures to five comparable postings and blocks a numeric comparison between the two thin samples.

The base-pay verifier checks the full snippet before counting an amount. In the controlled 15-posting regression a USD 6,000 annual training budget contributes zero disclosures. Adding an explicit USD 90,000 base salary to each ad produces a USD 90,000 median. Required and preferred skill labels also need a matching cue within the skill's own clause. A compound quote that requires SQL and explicitly denies using Python contributes only SQL to the requested skills. [Report regressions](../tests/test_reports.py) · [Skill regressions](../tests/test_metrics.py)

Run Notes show how many distinct approved queries returned a page and how many exhausted their results. An empty page with unseen provider results, a repeated page, or a truncated query cannot prove exhaustion. The selector gets the remaining queries from the same round before widening. Historical briefs lacking these counts remain readable and have numeric comparisons withheld. New runs record formula version `v2`. A previous clarification or plan pause can upgrade before the search cutoff is frozen. The configuration guard blocks mixing versions in an interrupted search with an existing cutoff. [Search logic](../src/scout/search.py) · [Comparison rules](../src/scout/compare.py)

The same server-side policy governs the dashboard, Findings, assistant and Markdown and JSON exports. Median and quartile findings show **Insufficient sample** below five comparable annual base-pay observations in one currency. Individual posting amounts remain available through evidence details. The dashboard shows the comparable share beside the median. A visible estimate is directional when the report is partial, confidence is low, fewer than 15 postings support it, or coverage is below 50%.

The Denver fixture exercises a supported pay estimate with 20 comparable annual postings. It also shows a complete, below-target search with 20 of 50 relevant postings and two attempted expansions. [Reproduce the supported-pay fixture](pay-evidence-fixture.md)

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

## Assessment regression checks

The [assessment regressions](../tests/test_release_quality.py) cover geographic suffixes, remote eligibility, combined answers after reopening a checkpoint, explicit rolling windows, structured proposals, search limits, pay evidence and export parity. The [separate decision cases](../tests/test_decision_checks.py) include ten skill contexts, five without a current request and five with one. Check false promotions on the former and missed requests on the latter. Both the local result and a controlled model proposal must pass. These are engineering checks with known answers.

On 14 December 2026, two private Adzuna runs used Gemini with `intake-v3`, `select-v1` and `extract-v3`. The verification target was eight, with a page size of 15. Bengaluru Data Analyst went directly to retrieval and accepted 15 of 15 reviewed postings, with zero comparable salaries. Engineer in Texas paused before retrieval, asked two questions, reopened on the same thread and resolved to Mechanical Engineer in Austin, Texas. Nine postings were reviewed and accepted, with one comparable salary. Together the runs used two Adzuna calls and seven Gemini calls. Neither supports a salary band.

The verifier downgraded ten model skill classifications without enough contextual support. No skill qualified as a current request in this sample. An independent reviewer has yet to label the 24 snippets. This sample can reveal missed requests. With no positive predictions, precision is undefined. A separate positive sample is necessary to estimate false promotions. Private postings, forms and predictions are excluded from Git.

Nine distinct earlier runs were rechecked offline on copies. The two earlier assessment reports also received append-only revisions with their original evidence retained. Historical reverification preserves the cohort and the saved plan. A wrong original market or an unsearched variant requires fresh retrieval.

## Market decision verification

The [decision checks](../tests/test_market_decisions.py) use controlled model responses and job pages. The latest audit challenged 200 cases, including 15 publication scenarios. Further variations caught a summer contract treated as a full year, a written duration with an abbreviated unit and a restriction applying only to managers. Reproductions now cover those variants. These cases overlap with earlier checks and cannot estimate production accuracy.

- **Scope.** Reopen a paused request, correct the city, and verify every dispatched query. Compare the accepted city with a deliberately stale proposal. Test residency denials alongside positive controls in the same state.
- **Time.** Distinguish a four-day work week from postings in the last four days. Unsupported calendar periods require clarification before retrieval. Preserve the original filter evidence across plan edits.
- **Compensation.** Require exact supported amounts, a disclosed exclusion reason for ambiguous rates, and agreement across report surfaces. At USD 40/hour for 35 hours per week, both “40 paid weeks” and “forty paid weeks” give USD 56,000. A city-specific rate must apply to the confirmed market. Unresolved rate tables are withheld. A calendar span alone cannot establish paid months.
- **Skills.** Verify role ownership before promoting a requirement. Test an explicit request and a following exception together. Count unsupported promotions separately from missed requests and required/preferred disagreements.

### Reverification of saved Gemini results

These aggregates describe saved Adzuna retrievals with Gemini review. The updated rules re-evaluate the original evidence locally. No new model or jobs requests are implied.

| Journey | Accepted / reviewed | Comparable pay | Findings |
|---|---:|---:|---:|
| Latest clear | 15 / 15 | 0 | 21 |
| Latest clarified | 9 / 9 | 1 | 17 |
| Earlier clear | 52 / 91 | 0 | 26 |
| Earlier clarified, partial | 54 / 123 | 1 | 22 |

Across eleven distinct saved searches, all samples were below the five-observation benchmark floor. None of the previously accepted postings failed the revised eligibility checks. A replay cannot recover missing jobs. A wrong market requires fresh retrieval.

The 24-posting packet and a separate 12-posting supplement await independent labels. The supplement mixes one posting with three positive predictions and eleven controls from older Gemini runs. Keep scores separate. One positive posting cannot establish general precision. The public samples preserve their original model provenance.

## Parallel posting review

The 201-posting regression test runs the same evidence with one and two review workers and checks identical findings, evidence IDs and call usage. Separate tests cover a failed parallel task after its sibling saved a receipt and concurrent reservations at the workspace call cap.

Ten paired Denver fixture runs used four five-posting batches and simulated 150 ms per review call. Median time to brief fell from **2.37 s** to **1.70 s** and p95 fell from **2.98 s** to **2.10 s**. Both paths used four fixture review calls per run and produced identical findings. This measures the path with multiple ready batches on a local machine. [Benchmark results](../benchmarks/parallel-review-fixture.json) · [Reproduction script](../scripts/benchmark_batch_review.py)

## Reading the recommendations

A job's location and the place covered by its salary may differ. An Austin, Texas posting can quote a Dallas rate or a rate for Austin, Minnesota. Those figures stay outside the Austin, Texas benchmark. An amount marked CTC or including a bonus cannot establish base pay. An independently stated base salary can still qualify.

For monthly pay, an explicit paid half-year at USD 4,000 per month contributes USD 24,000. An hourly school-term job with unknown paid weeks cannot support a full-year estimate. The evidence detail shows the exclusion reason. Below five comparable postings, the recommendation gives the shortfall and, when possible, the next detail to verify. Directional ranges need a local rate check before use.

Remote eligibility is checked against residency restrictions as well as the advertised location. A required office visit conflicts with a fully remote request. A preference can guide outreach, while a junior exemption or a choice between two skills does not establish an individual screening requirement. Snippets can omit qualifiers. Check the full posting before rejecting an applicant.

A provisional outlook explains which evidence was missing, including short windows, gaps in review and missing dates or employers. Demand pressure is inferred from posting activity. The product does not measure the number of available candidates.

### Reproduce the decision checks

Run the [offline tests](../tests/test_output_decisions.py) with the locked environment.

~~~sh
uv run --locked pytest -q tests/test_output_decisions.py
~~~

The mixed cases use five eligible base salaries and a sixth rate that may or may not qualify. When the sixth rate is a Dallas-only salary the Austin median stays USD 80,000. When it is an Indian CTC package the Bengaluru median stays INR 800,000. The same values with ordinary local base-pay wording change the respective medians to USD 85,000 and INR 850,000. These are controlled examples. They do not describe current market pay or measure live model accuracy.

## Qualifiers and evidence checks

- A clarification can correct an earlier city. The latest market must support the proposed search after reopening a run. Conflicting answers trigger clarification. The search window follows posting recency, independently of application deadlines, benefits, probation and office attendance.
- Explicit exclusions take priority over the advertised location. The remote filter checks residency, temporary arrangements and required visits. The report builder reruns eligibility against the saved scope and search cutoff before aggregation. A mismatch blocks publication to keep findings and evidence aligned.
- The amount and the qualifying text must agree. USD 6,000 per month paid for the first quarter contributes USD 18,000. A monthly rate for an unspecified school term lacks a verifiable duration. Adjacent text can identify an inclusive package or a rate for another city. Excluded amounts can count as disclosures. A cohort with assumed 2,080-hour conversions can be directional at most, even above the ordinary size and coverage thresholds.
- “Python and either SQL or Tableau” creates one mandatory skill and one choice. A waiver naming only Python leaves unrelated requirements intact. Check individual postings before making screening decisions. Truncated text and unfamiliar phrasing can still obscure who must meet a requirement.

The [claim context suite](../tests/test_claim_context.py) exercises controlled model responses, same-run approval, retrieval, evidence IDs, API and exported briefs. Run it with `uv run --locked pytest -q tests/test_claim_context.py`. The release review also reran 227 audit cases and 27 additional wording checks offline. These sets overlap with regression coverage. In 40 manually specified skill examples the recommender returned all 40 expected skill labels across the examples, with zero extra labels and zero omissions. This measures membership, not ranking or human agreement. A separate blind human evaluation remains open.

The current pay and requested-skill calculations are versioned as `base-pay-v11` and `requested-skill-v10`. Reverify saved evidence before comparing versions. Reverification keeps the original retrieved cohort. Start a new search if the original location, dates or eligibility criteria were wrong.
