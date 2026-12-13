# Market decision study

This private personal research study measures how often the existing workflow can support an advertised-pay estimate or a comparison. It tracks three fixed US role and location requests over three waves. Recorded waves are at least seven UTC calendar days apart.

| Role | Market |
| --- | --- |
| Data Analyst | Austin, Texas |
| Data Analyst | Chicago, Illinois |
| Registered Nurse | Chicago, Illinois |

Each request starts with the default 30-day window and no seniority or work-mode constraint. If intake pauses, the runner supplies the prespecified title, city, currency and filters for one clarification round. It reuses run IDs after interruption and records another pause or failure as an attempted search. The approved workflow may broaden the time window within its existing rules. A changed role, geography or requested filter is counted as a scope mismatch.

## Measures

- **Any pay estimate** counts directional and supported benchmarks out of all attempted searches. **Supported pay estimate** counts complete, medium- or high-confidence samples with at least 15 comparable postings and 50% coverage.
- **Numeric comparison** counts same-wave Austin–Chicago Data Analyst pairs that pass the application's exact compare rules. The results record median and pay-disclosure qualification individually and together. An incomplete wave or mismatched brief can prevent a pair from qualifying.
- The result lists outcomes, coverage, stop reasons and attempted provider calls alongside rates. The three scopes are selected cases, so the rates describe these samples.

## Capture and read results locally

New captures use Adzuna. Without [model transfer permission](evidence-and-permissions.md), local catalog intake and title review run under `local-title-v1`. Authorized Gemini review requires a key and explicit transfer clearance. The runner checks the analysis method against the previous wave before searching. Preserve the original baseline and use separate directories for each method.

The original OpenAI baseline cannot be continued with Gemini. Preserve it. For a new series, supply `--data-dir data/market-study-gemini` on every command, starting with the baseline. Never relabel previous results.

The runner caps each wave at 24 Adzuna attempts and 42 Google Gemini attempts. It pins the configured model after the baseline and leaves existing weekly data intact when re-run. Keep the data directory and aggregate results on the local workstation. Provider credentials and raw observations are stored outside the public repository.

```sh
uv run --locked python -m scout.market_study --capture baseline
uv run --locked python -m scout.market_study --capture week-2
uv run --locked python -m scout.market_study --capture week-3
uv run --locked python -m scout.market_study
```

The results file is `data/market-study-v1/results.json`. The last command refreshes it from saved receipts and briefs without using providers. The provider's account limits and permitted-use terms apply. [The Adzuna API](https://www.adzuna.com/) · [Adzuna API terms](https://developer.adzuna.com/docs/terms_of_service)
