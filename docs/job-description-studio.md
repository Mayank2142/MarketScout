# Job description studio and what-if lab

On the research desk, choose **Load example project**. On its board, open **Job description studio** and choose **Use example description**. An empty project also supports review and working drafts. Comparing requires an attached market.

## Review a role

1. Paste up to 12,000 characters of plain text. **Review description** runs in the browser. The studio flags likely phone numbers, email addresses and web links. Remove personal information yourself. Detection is incomplete.
2. Inspect the highlighted source. The parser suggests a title, seniority, location, work arrangement, pay wording and skills using English cues, the shared skill vocabulary, Indian city aliases and explicit location lines. It can miss unfamiliar roles, languages, qualifications and complex wording. Uncertain phrases need a decision. Add missing skills and remove false matches.
3. Try rejecting, then accepting the repeated Power BI line. An editorial change shows the affected wording, replacement and reason. Undo rolls back the most recent accepted change and asks before reverting subsequent manual edits. The editor retains up to 20 undo steps while mounted. Editing the source starts a fresh review. Corrected fields and classifications feed working drafts without overwriting the source.
4. Confirm each required, preferred, optional or negated skill and check the role details. Select an attached brief by its market and capture date. **Compare requirements** shows requested, incidental and insufficient evidence groups. A single request shows that an employer asked for the skill. It cannot establish market prevalence or business necessity.
5. Choose **Create working drafts** for an editable role brief, recruiter intake questions and hiring manager memo. These are rule-based templates using the confirmed inputs. A later review leaves earlier drafts intact until you explicitly regenerate them. Nothing is published, sent to a candidate or used to make an automated hiring decision.

## Interpret a scenario

The lab uses the selected brief's observed posting IDs and verified clauses. It checks the complete accepted cohort against the saved finding and rejects mismatches. The server checks ownership, project revision, policy and attached run both before and after computation. It returns structured observations without sending job text or draft contents to a model. Follow **View an example** for a supporting posting.

- **Make Tableau preferred** removes Tableau as a mandatory filter. The remaining required skills must be explicitly required in a posting. Preferred or negated wording is a known non-match for a mandatory requirement. Missing, incidental or conflicting evidence makes that row unknown for the filter. If no mandatory filters remain, every observed row is eligible.
- **Test remote, hybrid or onsite** narrows a market without an arrangement restriction using verified posting-level cues. A missing or ambiguous arrangement is unknown. Switching from one restricted arrangement to another or testing a new city requires a matching attached brief or a new search. The link checks plan review by default. No search starts automatically.
- **Before and after** each show matches over postings with verified filter values, with total coverage and unknowns alongside. The two denominators may differ. Zero eligible rows displays **Unavailable**. Counts describe the stored cohort. They cannot estimate hiring probability, candidate supply, market expansion or the effect of changing a job description.
- The draft's title, pay, experience and geography do not silently change the chosen market. “Four years of Kubernetes” can be reviewed for skill wording only. Duration remains unassessed.

## Data and access

The editor uses session memory. Reloading the app or signing out clears unsaved work. Only **Save private copy** or **Replace private copy** sends the source and three editable drafts to the application's server. No document text is sent to Gemini or Adzuna. Only the selected market identifier goes into the evidence request. Corrections, per-term confirmations, comparison results and undo history are excluded from private storage. Restored descriptions need a fresh review.

One copy per account and project is held in the separate `studio_drafts` table in `projects.db`. Each output is limited to 6,000 characters. Replacements and deletions check the current version to prevent stale writes. Expiry is seven or thirty days from the most recent save. Expired rows are inaccessible on a new read and removed on studio storage access or startup. Deleting a copy leaves the current working text in memory. Use **Clear session draft** as well to remove it. The private copy is ordinary SQLite data. Restrict filesystem access and apply the same retention rules to backups. Anyone sharing a reviewer account shares access to its saved drafts. Use synthetic content there.

### API under `/api/v1`

| Route | Behavior |
| --- | --- |
| `GET /studio/vocabulary` | Skill aliases and city names for browser review |
| `GET /projects/{id}/studio/markets/{run}` | Authorized observations from one attached market |
| `GET /projects/{id}/studio` | Current private copy and expiry or null |
| `POST /projects/{id}/studio` | Save `document`, `days` and `version`. Use null for the first version. |
| `DELETE /projects/{id}/studio/{version}` | Delete the exact version with an empty JSON object |

Run `uv run --locked pytest tests/test_studio.py tests/test_shared_workspace.py`, `npm --prefix frontend test -- review.test.ts`, then build the frontend and run `npm --prefix frontend run test:e2e -- studio.spec.ts`. The browser test exercises a 320-pixel viewport, accessibility, suggested edits, undo, evidence coverage, draft privacy, restore and deletion.
