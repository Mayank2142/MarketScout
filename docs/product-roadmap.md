# Market Scout product roadmap

## Current scope

Market Scout takes a hiring request through AI-assisted intake, checkpointed clarification, bounded job search, evidence review, and an exportable brief. The React workspace shows findings and supporting postings, searches saved briefs, and compares two stored market samples. The optional shared workspace adds account-scoped run ownership and durable admissions. [Architecture and API](frontend-migration.md) · [Shared workspace](shared-workspace.md)

The workspace includes an opt-in 3D instrument and a progress display driven by run events. Reports add interactive coverage tiles for real observations and **Ask this brief**. The brief assistant links its answers to evidence, and the pay dashboard and assistant enforce the minimum comparable sample. [Quality validation](quality-validation.md)

Public app hosting, trend analytics and production operating checks are future scope. The assessment release includes the original samples, technical write-up and fixture walkthrough. [Assessment release](https://github.com/Mayank2142/MarketScout/releases/tag/v0.1.0)

## Recommended build order

| Order | Feature | Implementation and acceptance criteria |
| --- | --- | --- |
| Complete locally | **Evidence-backed brief assistant** | Accept questions about one saved brief. Display findings, their caveats, and a clear response when evidence is insufficient. Every cited finding must belong to the requested run. |
| Complete locally | **Saved-brief library** | Search and page through reports or runs awaiting clarification. Filter by data source and reopen paused runs directly. |
| Complete locally | **Compare markets** | Inspect the sample, pay coverage, search stop reasons and skills side by side. Gate numeric differences on comparable search execution and sufficient evidence. |
| 4 | **Pay and evidence explorer** | Add disclosure coverage, a pay-distribution chart, classifications such as required and preferred skills, and a compact source drawer. Keep sample sizes, qualifications, and a table available alongside every chart. Only disclose figures that meet the corresponding evidence thresholds. |
| 5 | **Editable search plan** | Let the user review the resolved title, region, timeframe, seniority, and constraints before running or widening a search. Allow tracked edits and preserve the original and approved scopes in the run. |
| 6 | **Trend snapshots and watchlists** | Compare repeated searches with the same approved scope. Label the source, capture date, and observed sample coverage. Leave gaps when a snapshot failed or is missing. Refreshes count against the provider budget, and alerts require explicit opt-in. |
| 7 | **AI-generated hiring brief draft** | Produce an editable job brief or stakeholder memo using saved titles, verified skills, and stated limitations. Show the source for each factual block and keep the draft separate from the measured brief. Add CSV and printable PDF exports when users need them. |
| Pilot implemented | **Shared workspace** | Sign in with a provisioned access key. Scope routes and library results by owner. Persist accepted actions and both account and workspace allowances. Validate the deployment proxy, backups, retention and expected load before onboarding. |

## Brief assistant contract

- `POST /api/v1/{source}/runs/{id}/questions` accepts a trimmed question of up to 700 characters and an optional `use_ai` boolean. The response contains up to three finding IDs from that brief, its selection mode, and a fallback reason when applicable. The app supplies every displayed number and source link from the saved brief.
- Built-in English question patterns work with fixture data or without credentials. For a live brief, the opt-in AI path sends the question and a bounded catalogue of saved findings to Google Gemini. The model selects findings within the specified scope or signals insufficient evidence. It cannot start a search or make an Adzuna call.
- One AI question runs at a time. The process allows 10 attempts in a rolling hour, and shared accounts have a separate durable daily allowance. The assistant uses an 8-second provider timeout setting and a 300-token output cap. Saved-data questions remain available during outages or when the model allowance is spent.
- The assistant uses finding IDs so the application can render the measured statements, windows and caveats from the saved brief. Questions and responses stay out of the run history and exports.

## Local verification

The [quality validation report](quality-validation.md) records the fixture checks, live question evaluation and additional market coverage.

## Frontend and motion

- Make the 3D instrument a way into the report. Future controls can select the relevant report finding and show the same exact values and evidence links in accessible HTML.
- Add small transitions when switching comparison columns, opening an evidence drawer, or restoring a filter. A completed chart should use the saved values and stable axes. Charts and controls stay fully usable when animations are suppressed.
- Use two-dimensional views for time series, pay distributions, and exact comparisons. Keep the optional 3D view for exploration. Loading the workspace or a report should never require WebGL.
- Measure initial load, scroll responsiveness and rendering on a physical phone and a low-powered desktop. Cap the 3D pixel ratio, stop rendering out of view, and retain the poster after a graphics failure. Verify the interface with keyboard, reduced motion, touch, high zoom, and a screen reader.

## Release checks for each feature

- Carry forward saved-run and export compatibility. Test the new route or component from its normal entry point using synthetic data.
- Include sparse or zero evidence, mixed currencies and windows, cancelled or interrupted runs, and partial or stale coverage where the feature uses those states.
- Run the Python suite, frontend lint and tests, production build, and browser workflows before promoting a change.
- Gate shared deployment on user isolation, recovery checks, provider limits, and a defined retention policy. Local fixture checks are sufficient for the frontend improvements in this update.
