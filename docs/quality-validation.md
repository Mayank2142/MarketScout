# Market Scout quality validation

## Compensation and comparison

The dashboard and brief assistant show a pay benchmark when at least five comparable annual base-pay observations support it in one currency. A thin sample can still show how often pay was disclosed and let a reviewer inspect individual postings. The saved findings and evidence remain available for audit and export.

The comparison uses two saved briefs. It presents the source, date, requested scope, actual search windows and denominators alongside the values. It withholds differences when the scope, source, dates or coverage differ, and withholds pay differences for mismatched currencies, insufficient support or differing calculation versions. Posting counts remain described as observed samples.

## Live market checks

| Scope | Relevant postings | Verified pay disclosures | Comparable annual pay | Result |
| --- | ---: | ---: | ---: | --- |
| Data Analyst in Bengaluru | 50 | 7 | 1 | No pay benchmark |
| Mechanical Engineer in Austin | 54 | 20 | 1 | No pay benchmark |
| Data Analyst in London | 37 | 21 | 5 | Pay benchmark supported with partial review coverage |
| Registered Nurse in Chicago | 20 | 11 | 4 | Complete brief with no pay benchmark |

The London and Chicago briefs reconciled 20 findings each against saved evidence. The first Chicago attempt drifted to Illinois statewide after clarification. A scope guard now preserves an explicitly supplied city and state when the model drops part of the location. A city-scoped retry exhausted its initial analysis allowance. The final Chicago check used one 20-posting page, batches of 10, and completed after five model calls. These are point-in-time Adzuna samples. [Original assessment samples](../samples/)

## Question evaluation

Run `uv run --locked python -m scout.evaluate_questions` to check the deterministic answers against the saved samples. Add `--live` to evaluate paraphrases and abstentions with the configured model.

The deterministic benchmark passed **10 of 10** cases. The first live evaluation passed **7 of 8** cases, returning posting count for a hiring-duration question. The assistant now abstains on time-to-fill questions before contacting the model. The recheck passed **8 of 8** cases, including seven real model selections or abstentions and one local guard. The cases cover disclosure, posting dates, skill mentions, sparse pay, out-of-market questions, applicant data, and hiring duration.

The evaluation exercises a small set of questions on two previously audited briefs. Continue measuring accuracy on new roles, locations, sources and phrasing as the evidence base grows.

## Shared workspace checks

HTTPS API tests cover sign-in, denied anonymous and cross-account requests, account revocation, key rotation, quotas across restarts, concurrent admission, and separation from the local data directory. The shared operating model is one process and one host. [Shared workspace setup](shared-workspace.md)

## Local regression checks

Ruff, ESLint, the production build, 92 Python tests, nine frontend tests, and 12 Chrome workflow and visual tests passed. Browser checks include saved-brief search, selecting two briefs, suppressing a sparse median, opening the coverage evidence, and the responsive layouts. Shared mode still needs verification with the intended deployment proxy and expected workloads.
