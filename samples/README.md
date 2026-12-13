# Live assessment samples

The two runs below used OpenAI to select approved jobs queries and [The Adzuna API](https://www.adzuna.co.uk/) as the source of vacancies and salary evidence. They are point-in-time samples from 12 December 2026 for an individual technical assessment.

| Journey | Resolved market | Relevant postings | Files |
| --- | --- | ---: | --- |
| Clear | Data Analyst in Bengaluru, India | 50 | [Brief](clear/brief.md) · [JSON](clear/brief.json) · [Conversation](clear/conversation.md) · [Evidence index](clear/evidence-index.json) |
| Ambiguous | Mechanical Engineer in Austin, Texas | 54 | [Brief](ambiguous/brief.md) · [JSON](ambiguous/brief.json) · [Conversation](ambiguous/conversation.md) · [Evidence index](ambiguous/evidence-index.json) |

The clear request went straight to search. The ambiguous request paused with zero jobs calls. Reopening restored the questions on the original run, which resumed after the answers. Each audit reconciled all 22 findings with the stored postings and recorded a successful model tool selection and saved jobs page receipts.

To trace a finding, look up its ID in the evidence index's `findings` map, then follow its posting IDs in `postings`. The index gives the support count, denominator, formula version, and observation time. It includes saved listing URLs for all 50 Bengaluru postings and 43 of the 54 Austin postings. The other 11 Austin references retain their posting IDs and observation times with a null URL. Listings can expire or block automated access. [Bengaluru listing example](https://www.adzuna.in/details/5963084588) · [Austin listing example](https://www.adzuna.com/details/5964299231)

All published URLs match the original saved evidence. Automated availability checks for both example links returned HTTP 403. Current listing availability remains unverified.

Bengaluru had seven verified pay disclosures. Austin had 20. Each sample had one comparable annual observation in its local currency. Both exports preserve its evidence reference and use **Insufficient sample** for the median, quartiles and suggested range.

The regenerated exports keep the original run IDs, findings, clarification, counts and provider usage. Both reached the saved target of 50 relevant postings without an expansion. Skill findings in these historical exports describe verified mentions. Use the Denver fixture to reproduce an evidence-backed salary band and explicit skill recommendations with no account keys. [Supported-pay fixture](../docs/pay-evidence-fixture.md)
