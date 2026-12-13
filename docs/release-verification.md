# Release verification

For the expansion phases, see the [current release audit](release-audit.md). The assessment results below describe earlier builds.

## Assessment follow-up

- Re-exported the two original live samples from their stored evidence and unchanged run IDs. The audit reconciled 22 findings per run, preserved the original questions and answers, and confirmed both stopped after reaching the frozen target of 50 with zero expansions.
- Both listing examples matched their saved provider URLs and evidence IDs. Automated public requests returned HTTP 403, so current listing access could not be confirmed. The audited sample briefs and evidence IDs are available in the repository. [Live samples](../samples/README.md)
- The Denver fixture demonstrates the supported salary band and traces it to 20 comparable postings. It also exercises both expansion rounds and the below-target explanation with no provider credentials. [Supported-pay fixture](pay-evidence-fixture.md)

## Clean-clone results

The release candidate was staged locally and cloned into an empty directory on Windows. The clone began without Python or Node.js environments, database files, a frontend build, or the downloaded heading font. The commands followed the [README](../README.md).

| Check | Result |
| --- | --- |
| Python setup | Python 3.11.7 and uv 0.13.14. A fresh virtual environment installed from the lockfile using cached wheels. |
| Python validation | Ruff and all 78 offline tests passed. |
| Frontend setup | Node.js 22.16.0 and npm 11.6.0. The npm lockfile installed successfully, and the font setup fetched Satoshi. |
| Frontend validation | ESLint, six Vitest tests, strict TypeScript and the production build passed. |
| Browser verification | Seven Chrome workflow tests passed against the clean clone's built app. They covered fixture reports, reopening, clarification, cancellation, exports, network errors and evidence pagination. |
| Tracked files | Installation, build, tests and terminal smoke checks left the checkout's tracked files clean. |

Vite emitted its size warning for the optional 3D bundle. The app loads that scene when a desktop user chooses to explore it. [Frontend verification and measured performance](frontend-verification.md)

## Independent evidence check

A fresh terminal run accepted six synthetic postings. The middle two annual pay observations were USD 60,000 and USD 70,000, which average to the saved USD 65,000 median. The sample audit verified 13 findings and packaged the two brief formats and conversation record. Reading the evidence, auditing the sample and reopening the run kept the jobs-call count at five.

## Local handoff artifacts

The source ZIP contains the audited Git candidate, both dependency locks, the database schema, the app and tests, and the [one-page technical write-up](technical-writeup.md). The Git ignore rules and artifact audit exclude credentials, the confidential assessment PDF, private planning files, local databases, generated builds and downloaded fonts. The accompanying SHA-256 file verifies the ZIP contents during transfer.

The captioned fixture demo shows the graph decisions, the jobs-tool validation boundary, the saved clarification pause, resuming on the same run and tracing the median to supporting postings. The recording uses synthetic data.

## Live release verification

Both live capability probes returned valid jobs in their test markets and an approved OpenAI tool proposal. The Bengaluru run completed directly after one jobs call and saved a brief from 50 relevant postings. The Texas run paused with zero jobs calls, reopened on the same run and resumed for Austin. It completed after three jobs calls and accepted 54 relevant postings. Both runs recorded successful model tool selections and saved Adzuna page receipts. Audits reconciled 22 findings per brief. [Live samples](../samples/) · [Provider and sample checks](reliability-and-samples.md)

The live clear-path check revealed an optional-question routing issue. A regression now covers proceeding when the request already confirms the role and location, while genuine clarification remains a pause. Ruff and all 81 offline tests passed on the release code.

The assessment includes a captioned walkthrough recorded with fixture data. The repository provides the separate provider-backed sample evidence. [Public repository](https://github.com/Mayank2142/MarketScout) · [Hosted walkthrough](https://github.com/Mayank2142/MarketScout/releases/download/v0.1.0/Talent-Market-Scout-fixture-demo.mp4)
