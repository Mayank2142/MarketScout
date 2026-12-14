# Graph state reference

`ScoutState` is the serializable state of one `StateGraph` thread. LangGraph checkpoints the fields that nodes need to resume. The evidence store holds the postings, reviews, frozen run manifest, provider receipts and final brief. The HTTP action journal persists acceptance before the worker starts the graph.

## Request and clarification

| Field | Writer and purpose |
| --- | --- |
| `run_id` | The service sets the stable UUID at start and uses it as the checkpoint thread and evidence key. |
| `raw_request` | The service records the submitted hiring request. A scope revision replaces the current text and starts intake again. |
| `scope` | Intake verifies the proposed role, market and explicit filters against the request and answers before planning. Unresolved scope routes to clarification on the same thread. A city answer can complete a saved region. Vague replies do not authorize a city or statewide search. The dispatcher checks each page against the resolved scope, the selected round and any approved plan. |
| `clarification_round` | The service initializes the counter. The merge node increments it after applying a clarification, up to two rounds. |
| `market_boundary` | Intake freezes the resolved country, state where applicable, and locality. A confirmed statewide US search omits the city. Each dispatch checks the boundary alongside the approved arguments and window. A revised scope creates a new boundary. |
| `constraint_status` | Intake assigns absent, resolved, ambiguous, conflicting or unsupported to each field. A pending scope remains unapproved. Market validation reads the latest correction separately from superseded wording, leaving the durable exchange intact. A final brief records the resolved and absent fields. |
| `filter_adjustments` | The final intake records corrections to unsupported model suggestions by field. Typed plan edits carry these explanations forward. Replacing the request starts a fresh interpretation. |
| `filter_sources` | Intake maps normalized filters to the request, answer ID, approved plan or saved preference. Run Notes expose this mapping. |
| `filter_evidence` | Intake records the original short phrases for supported filters. Work schedules and hiring timelines are separated from posting age. Editing the role or market preserves the phrases. A replacement request starts fresh. Model guesses and stored preferences have no user quote. Older reports may omit this field. |
| `question_fields` | The question node records the purpose of each local clarification by question ID. Resume orders submitted answers by those IDs. A calendar question replaces only an unsupported calendar expression with the confirmed rolling window. Role alternatives require a single answer matching the proposed role. Explicit market exclusions and alternatives are checked before plan review. Older checkpoints retain wording-based compatibility. |
| `question_candidates` | Intake stores the unresolved questions for the next pause or the final unresolved response. |
| `questions` | The question node assigns IDs to the current questions. The pause exposes them to the browser and CLI. |
| `resume_payload` | The interrupt node receives validated clarification answers, a plan decision or cancellation through `Command(resume=...)`. The next node consumes it. |
| `exchanges` | The merge node preserves answered questions by interrupt ID. Its reducer keeps retries from duplicating an exchange. |
| `scope_exchange_start` | Scope revision starts a new slice of clarification answers while preserving the earlier exchanges for audit. |
| `pending_scope_revision` | A plan edit records the previous scope and requested change while intake resolves it. Typed changes carry the other filters and currency provenance into the new plan. |
| `scope_revisions` | Intake records the before and after scopes of resolved changes and associates them with the clarification history. Run Notes and the sample transcript use these records. |
| `preferred_currency`, `currency_source` | The start action captures the saved preference. Intake applies it when no currency was requested and records the source. |
| `review_search_plan` | The service pins whether the run requires plan review before fetching jobs. |
| `proposed_plan`, `approved_plan` | The review nodes save the two plans. Retrieval uses the approved query sets and relevant-posting target. |

## Search and page review

| Field | Writer and purpose |
| --- | --- |
| `as_of_utc` | Search planning freezes the reporting cutoff in the run store and graph. |
| `search_round` | Search preparation marks the current round. Round zero is the original query and rounds one and two are bounded expansions. |
| `search_rounds_attempted` | A fetch records a round after a committed page or a jobs-call reservation. It counts distinct rounds, including a provider error on an attempted round. Budget stops before admission add no round. |
| `search_approved` | Search preparation writes the server-approved tool arguments for the current round. |
| `pending_tool_calls` | The selector stores the model's validated subset of the approved queries. |
| `searched_query_keys` | These keys prevent repeat selection. The selector can choose a subset, so the next pass offers the remaining approved queries in that round. Only saved page receipts can establish exhaustion. |
| `search_variant_index` | Selection and page advancement track the active query in `pending_tool_calls`. |
| `search_page` | Page advancement tracks the current page within that query. |
| `tool_repair_count` | The selector limits the number of repairs for invalid tool proposals in the current round. |
| `tool_repair_feedback` | The selector supplies the validation feedback for the bounded repair. |
| `review_page_ids` | Fetch sends just the committed posting IDs from the current page to the review node. |
| `review_workers` | The service pins the maximum number of review tasks that can run concurrently. |
| `review_groups`, `review_has_more` | The review planner stores the batch posting IDs for the current wave and whether another wave is needed. |
| `review_accepted_before`, `review_results` | The baseline count and validated batch results let the merge commit dispositions in a fixed order and replay the same update after interruption. |
| `fetched_rows` | The search stop records the raw number of provider rows seen. Reviewed and relevant counts come from the evidence store. |

## Routing and final result

| Field | Writer and purpose |
| --- | --- |
| `status` | The workflow records the lifecycle state, including waiting for input, complete, partial and failed. |
| `stage` | Each node records its progress label for the CLI and web API. |
| `search_route` | Search nodes choose the next conditional branch, such as fetching, reviewing, broadening or composing. |
| `search_stop_reason` | The stop node records an early target, budget or provider stop, incomplete coverage, or verified exhaustion. Run Notes compare distinct approved queries with the retrieved and exhausted counts from saved pages. |
| `search_incomplete` | Fetch, page advancement and search stop preserve incomplete coverage. Composition also checks remaining candidates and invalid reviews before saving a result. |
| `provider_fatal` | Fetch or search stop records provider failure for routing and recovery decisions. |
| `error_code` | Intake and search failure branches record a safe code for the API and CLI. |

The run manifest pins provider and model identity, versions and limits. Run Notes show the saved target, relevant count, recorded expansion rounds, observed windows and the stop outcome. Older checkpoints can lack recorded rounds, so the report leaves them unspecified unless the saved receipts establish an original-query-only search. The browser's event list holds recent live progress, while the journal and checkpoints support recovery. [State contract](../src/scout/state.py) · [Graph](../src/scout/graph.py) · [Search](../src/scout/search.py) · [Run service](../src/scout/service.py)
