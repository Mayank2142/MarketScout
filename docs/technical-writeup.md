# MarketScout | From a hiring request to a market brief

MarketScout turns job postings into hiring advice. Recruiters can trace each finding about demand, skills, and pay back to its supporting listings.

## Architecture

The React app uses FastAPI to run the same [LangGraph workflow](../src/scout/graph.py) as the CLI. Its [typed state](graph-state.md) tracks the hiring criteria, search progress, and pending decisions. SQLite stores checkpoints separately from postings and review records. This keeps checkpoints small and lets reviewers audit a saved brief offline.

In assessment mode, Gemini chooses the search terms for a LangChain tool that queries Adzuna. Python checks each query against the approved scope and removes duplicate listings. Gemini reviews the remaining snippets in [parallel batches](../src/scout/analysis.py). Python validates the results, calculates the figures, and produces Markdown and JSON from one Pydantic report.

## Human-in-the-loop

The agent [paused on “Engineer, Texas”](../samples/ambiguous/conversation.md) until the recruiter specified a mechanical engineer in Austin. Clear requests skip clarification. Before fetching jobs, the recruiter can also review the titles, location, date window, and posting target. Changing the role or market triggers a fresh approval.

The graph saves the questions before calling `interrupt()`. The [resume handler](../src/scout/service.py) sends the answer to the same run using `Command(resume=...)`. If the market remains unclear after two rounds, the agent stops without searching.

## Failure modes

- **Thin pay evidence.** In the [Austin brief](../samples/ambiguous/brief.md), 20 of 54 relevant postings disclosed pay. Only one supported an annual comparison. The agent withheld the range because it requires [five comparable postings](quality-validation.md) in one currency.
- **Missing context.** A shortened listing can omit a skill exemption. Check the full description before using that skill to screen applicants.
- **Interrupted retrieval.** The agent flags incomplete coverage. A failed search cannot establish zero demand.

## What’s next

Ask independent reviewers to label unseen postings. Score false requirements and missed requirements separately. Repeat searches across markets to measure how often recruiters get a usable pay range.
