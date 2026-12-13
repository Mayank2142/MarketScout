# Supported-pay fixture

Synthetic job data is restricted to offline pytest. Run the following from the repository root without provider credentials.

```sh
uv run --locked python -m pytest -q tests/test_samples.py -k supported_pay_fixture
```

The test packages a Denver Data Analyst brief in a temporary directory, checks title and requested skills, and verifies the supporting posting IDs. The live app accepts Adzuna searches only.

The expected figures below come from the synthetic annual base-pay amounts of USD 60,000 to 98,000 in USD 2,000 increments.

| Measure | Expected result |
| --- | --- |
| Comparable annual pay | 20 of 20 relevant postings |
| Median | USD 79,000 |
| Middle 50% | USD 69,500 to 88,500 |
| Pay benchmark and confidence | Supported · Medium confidence |
| Search result | 20 of 50 targeted postings. The approved search scope was exhausted after two expansion rounds. |
| Suggested title | Data Analyst II. Twelve postings support the recommendation. |
| Requested skills | Python, SQL and Tableau. Each is explicitly required in all 20 accepted postings. |
| Hiring outlook | Competitive · Provisional · Low confidence. The original 30-day cohort is below the outlook assessment threshold. |

The evidence query returns the posting IDs and annual midpoints supporting the median. In the browser, the recommendations also link to the title and requested-skill evidence. The audit uses synthetic pay and title data. [Fixture provider](../src/scout/fixtures.py) · [Pay and confidence rules](quality-validation.md)
