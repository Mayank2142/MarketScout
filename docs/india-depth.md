# India searches with Adzuna

## Start a search

Follow the [installation steps](../README.md#quick-start). Set `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` privately and include `in` in `ADZUNA_COUNTRIES`. Restart the server. Every search uses real Adzuna data. There is no second provider, CSV import, or automatic switch to generated postings when a request fails.

With `SCOUT_ADZUNA_MODEL_TRANSFER=0`, the local analyzer recognizes catalog titles and aliases. Its US examples cover Data Analyst in Austin or Denver and Mechanical Engineer in Austin. It can miss relevant titles outside the vocabulary. It checks explicit pay and records skill mentions without assuming that every mention is a requirement. For broader Gemini-assisted searches, first verify permission to send evidence to Gemini, configure the server key and enable transfer. Start a new run after changing the analysis configuration.

## Scope and language

The catalog has 147 roles, 38 cities and one explicit metro. Search titles, aliases or skills. The catalog fingerprint travels with search configuration. Bangalore resolves to Bengaluru and Gurgaon to Gurugram. Delhi NCR deliberately includes Delhi, New Delhi, Gurugram, Noida, Greater Noida, Faridabad and Ghaziabad. This is a search boundary. A city request stays within that city. A remote role advertised in one city is insufficient evidence of eligibility throughout India.

Use **Hindi / Hinglish** to preview a single role and place. Try `पुणे में डेटा विश्लेषक की नौकरी दिखाओ` or `Gurgaon mein finance analyst ki jobs dikhao`. The local glossary covers a limited vocabulary. The optional Gemini button sends the typed request for translation and may consume credits. It does not send postings. Check the proposed English request, confirm, then review the search plan before fetching jobs. If a phrase is ambiguous, simplify it or use the picker. The original postings stay in their source language.

The language tests cover ten draft examples, six refusals and mocked translation drift. They do not measure live Gemini accuracy or general Hindi comprehension.

## Read the evidence

- Check Run Notes for source, review coverage, failures and stopping reason. Sparse or failed retrieval cannot establish the absence of demand.
- Pay parsing recognizes Indian digit grouping and explicit lakh, crore and LPA expressions. Period, currency and pay basis still matter. A CTC figure or an amount without an established period cannot stand in for annual base pay. Fewer than five comparable observations cannot support a benchmark.
- Repeated Adzuna IDs and safe canonical URLs are deduplicated. Changes in pay and conflicting records can be inspected under duplicate review. For distinct records with matching employer, title, location and UTC posting date, at least 12 distinct description tokens on each side and Jaccard similarity of at least 0.90 trigger a review hint. These records stay separate. This is a heuristic with seven offline labeled pairs, not a measured field precision rate.
- Keep sample exports and evidence indexes private. The two published assessment samples retain their historical Adzuna data and model metadata. Do not overwrite those records with fresh private data.

## Measure coverage

Run only with authorized Adzuna access. Choose a fresh output path. The command makes up to five real page requests and no language model calls.

```sh
uv run --locked python scripts/india_coverage.py --live --output output/india-coverage.json
```

Each row samples the first page over 30 days. The matrix covers software development in Bengaluru, mechanical engineering in Pune, finance in Mumbai, nursing in Hyderabad and product management in Gurugram. Compare returned rows, invalid rows, unique ads, locality matches, ads reviewed, title matches, distinct known employers and usable annual INR pay. Location matching measures consistency with provider fields. Independent labels would be needed to estimate geographic precision. An error row is unavailable coverage. An empty page is a provider result for that query.

## Verify offline

```sh
uv run --locked pytest -q tests/test_india_depth.py tests/test_adzuna_only.py
```

Only offline pytest enables synthetic job sources. The browser suite starts a credential-free pytest server with a temporary database. Standard servers deny fixture routes. Live watchlist observations require manual searches. Historical fixture deployment and scheduling instructions no longer apply.
