# Evidence explorer and decision board

## Inspect a saved figure

Open a saved brief and select **Evidence**. In a project, select the city on a market card. The first finding covers all relevant postings. **All postings · pay, employers and skills** returns to that view from a narrower finding.

- **Why this figure?** shows the definition, relevant and eligible counts, support, exclusions, calculation version, date and duplicate handling. Use the source selector to inspect individual contributors. Quotations are available only for grounded text where the server policy allows them. Synthetic fixtures permit quotations. Live Adzuna reports retain authorized links and structured evidence without displaying source quotations.
- **Filter evidence** combines employer, verified skill, requirement level, inclusive UTC dates, pay disclosure, comparability and exclusion reason. Skill and requirement must match the same mention. Unknown dates drop out when either date boundary is active. The counter refers to the original posting set behind the selected finding. The list changes, while the published sample, statistics, comparison and memo remain fixed.
- **Compensation explorer** uses the original median cohort. It shows the reporting currency, comparable share and exclusions. Individual annual midpoints remain visible in posting detail. INR values show exact amounts and rounded lakh notation together. No exchange rate is applied. Monthly figures use 12 months and hourly figures require full-time evidence. A full-time listing with no schedule uses a labeled 2,080-hour assumption. Exact compact schedules such as `30 h/wk` use the stated hours times 52. Variable schedules, bounds, alternatives, conflicting or invalid schedules are excluded from the annual comparison.
- **Employer distribution** includes unknowns in the overall shares. A concentration warning means one employer represents more than half of known-employer postings. Fewer than 15 known postings is flagged as thin.
- **Skill overlap matrix** displays up to ten leading skills at the selected level. Required, preferred and mention-only evidence can be inspected separately. A posting contributes at most one count per canonical skill and per pair. Cells below five are labeled thin. Postings can describe overlapping vacancies and do not measure candidates or time to hire.

## Decide across two or three markets

Select **Saved briefs**, check two or three reports in the desired order, then choose **Compare briefs**. Project boards also link to adjacent pairs and triples. Each pair is evaluated independently by `compare_briefs`. Differences use **later selection minus earlier selection**. Shared restrictions and metric-specific reasons appear before the results. No market ranking is inferred.

Pay distributions need at least five comparable observations and internally consistent evidence. Below that floor, the public median and quartiles are withheld. Directional samples can describe one market but cannot support a median difference. A supported pay comparison needs complete, matched, exhausted searches, compatible formulas and currency, medium or high confidence, at least 15 comparable observations and at least 50% coverage in each market. Disclosure has a separate floor of 15 eligible postings per market. The newer `base-pay-v3` calculation conservatively excludes ambiguous structured amounts when separate compensation components are mentioned without verified base pay. It does not turn CTC, stock, bonus or total compensation mentions into salary estimates. Older saved findings retain their calculation version.

Enter a decision question and optional human notes. They provide context for the memo. Conclusions come from published evidence. **Memo Markdown**, **Memo JSON** and **Print memo** each request a fresh authorized snapshot. Human notes stay separate and should be reviewed before sharing. The editor retains drafts for this signed-in tab. Exported files persist independently. Evidence links are relative to the originating workspace and require access there.

To resume after a reload, keep the private **Memo JSON** file. Select the same briefs in the same order and choose **Reopen saved memo**. The browser checks the file against a new authorized preview, including the comparison rules and evidence digests. Only the question and notes are restored. A stale, reordered, inaccessible or altered evidence set leaves the draft unchanged. A matching file does not authenticate the author of its human notes. Earlier exports without digest links remain readable as documents and must be regenerated for import.

## Reproduce the comparison

For a credential-free review, build the frontend and run `npm --prefix frontend run test:e2e -- decision.spec.ts --headed` with Chrome installed. Playwright opens a temporary offline pytest workspace, creates three synthetic searches, then compares the saved briefs and reopens the private memo. The amounts below are test data. The ordinary app only searches Adzuna and the hosted reviewer profile cannot run searches.

1. Data Analyst, Pune, India, INR
2. Data Analyst, Indore, India, INR
3. Senior Data Analyst, Mumbai, India, INR, remote only

The Indore fixture varies one salary schedule and omits one disclosure. Compared with Pune, its annual median is INR 62,500 higher and disclosure is about 5.56 percentage points lower. Both pairs involving the third search are blocked. Swap the first two selections to reverse the signs. For a memo with no publishable medians, use the third search above with Junior Data Analyst in Delhi onsite and Senior Data Analyst in Austin, Texas remote only.

## API and regression coverage

POST same-origin JSON to `/api/v1/decision/{kind}` with `X-Scout-Request: 1`. Supply `markets` as two or three distinct objects with `source` and `id` in comparison order. Optional `question` and `notes` accept up to 500 and 4,000 characters. The server resolves every ID for the current account, checks source permissions, and recomputes pairs from saved evidence. The request cannot supply statistics. The endpoint makes no model or jobs-provider calls.

| Kind | Response |
| --- | --- |
| preview | Private JSON board |
| json | Downloadable memo with raw numeric differences, display labels and evidence digests |
| md | Escaped Markdown with signed results and workspace links |
| print | Export-authorized JSON for the print stylesheet |

Run the [standard checks](../README.md#verification). The three-market test in `tests/test_web_api.py` verifies pair parity, reversed signs, sparse evidence and revocation. The Chrome test in `frontend/e2e/decision.spec.ts` follows a memo citation into the explorer and compares the UI and both downloads to the API.
