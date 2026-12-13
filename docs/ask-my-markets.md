# Ask my markets

Open **Projects → Load example project** or resume your own project. In **Ask my markets**, check one to three saved briefs. The labels include role, location, work mode, search period and capture date. Press **Ask markets** or Ctrl/⌘ + Enter. Editing a question or changing the selection clears the previous result.

| Try this | What the answer means |
| --- | --- |
| What is the median salary? | Published annual pay per selected brief. Fewer than five comparable postings withholds the median. Directional and partial coverage caveats travel with the figure. |
| Compare median pay | Select two markets. The answer names the subtraction order. A coverage or scope blocker suppresses the difference. “Which is higher?” asks for a metric. |
| How many ads require both SQL and Python? | Intersects verified required skills over the complete saved set with text. Shows text coverage separately. Incomplete data or conflicting evidence can prevent a count. |
| Show Python requirements | Returns examples with posting links and requirement context where permitted. Examples cannot estimate frequency. |
| How many postings appeared in the last seven days? | Uses the saved capture's activity measure, independent of today's date. |
| What changed since the previous capture? | Requires two matched, non-overlapping search periods for the same scope. Only the observed posting counts are compared. |

Follow a citation to a specific finding or posting. **Pin source finding** saves the underlying finding reference to the project. The question, generated answer and personal notes are excluded from the search index and the pin. The original **Ask this brief** remains available for one report.

## Optional Gemini translation

For a live project, **Translate to English with Gemini** sends only the typed question to the server for translation. Review the English draft, then discard it or copy it into the editor with **Use translation**. Asking is a separate action. Verify locations, date ranges and negation, since a translation can change meaning. If the key is missing, the quota is exhausted or a numeric token changes, the original remains editable.

The separate `POST /api/v1/projects/{id}/translate` endpoint accepts only a `question` string up to 700 characters. It checks project access, shares the brief assistant's hourly limit and shared-account allowances, and checks the project revision again before returning. No saved evidence, project metadata or jobs credentials go to Gemini for this operation. The fixture reviewer cannot translate externally.

## API and trust boundaries

`POST /api/v1/projects/{id}/questions` takes this JSON shape. Replace the example UUID with a run already attached to the project.

```json
{"run_ids":["239dd4df-4ebc-49c4-b34f-84e65b55a5cd"],"question":"What is the median salary?","use_ai":false}
```

- A question is 1–700 trimmed characters. Select 1–3 distinct run UUIDs. The project determines the data source. The server checks the account, project revision, membership of every run, run owner and source policy. It rechecks access and compares snapshots before delivery. A changed version requires a refresh. The client also checks citation digests before showing results.
- An answer contains a status, mode, claims with citations, caveats and an optional reason or fallback. States are `answered`, `withheld`, `blocked`, `clarify`, `unsupported` and `unavailable`. Questions cannot start searches, modify projects, run model-written SQL or invoke paid tools. Even `use_ai:true` returns an explicit local fallback.
- [Routing](../src/scout/retrieval/answer.py) resolves selected scopes and delegates to typed calculations. Unsupported time-to-hire, candidate availability and forecasts receive an explanation. Unrecognized qualifiers prompt clarification. English and a small set of Hindi and mixed-language phrases are supported. This is a limited vocabulary.
- [Retrieval](../src/scout/retrieval/search.py) constructs temporary account-, policy- and run-scoped finding and grounded skill records. It suppresses instruction-like content and limits quotes to policy-permitted contexts. SQLite FTS5 uses bound expressions and normalized tokens. A bounded in-memory scorer works without FTS5. The search keeps up to 20 candidates per method and market, interleaving up to eight distinct examples within 4,096 characters. No persistent search database or question history is created. No private memo text is indexed.
- The reviewer uses deterministic templates and lexical search. External generation of project answers and embedding live postings are disabled. The [optional CPU experiment](../src/scout/retrieval/experiment.py) only accepts synthetic fixture records. It caches vectors in process by partition, policy, projection version, evidence digest and encoder revision. Hybrid retrieval adds reciprocal ranks with a constant of 60.

## Evaluation and release decision

Use the [independent labeling form](https://marketscout-review.arket--cout--gent.workers.dev/labels/) with the blank pack only. Keep the matching scores file with the organizer. After receiving a completed file, run the following from the project root.

```sh
uv run --locked python scripts/score_review.py --pack review.json --scores recheck.json --ballot market-labels.json --output agreement.json
```

The scorer checks the pack hash, exact case coverage, selected markets, evidence IDs and reviewer attestation. It compares actual saved predictions with the returned labels. It cannot authenticate the reviewer or establish independence by itself. Inspect every disagreement and document the human adjudication before reporting results. No independent labels have been received.

[Cases](../benchmarks/project-questions-v1.json) include 12 development cases and 120 held-out cases with separate cities and run IDs. Labels follow the synthetic fixture rules. Some questions are repeated across cities. There was no independent human labeling pass. The results measure regression coverage and cannot establish accuracy on real recruiter questions.

[First results](../benchmarks/project-questions-result.json) before reviewing misses

| Method | Correct outcomes | Final evidence Recall@5 | Raw example search Recall@5 | Answer p95 |
| --- | ---: | ---: | ---: | ---: |
| Existing offline single-brief selector, direct subset | 24/52 | 24/52 | — | 3.95 ms |
| Structured + lexical | 116/120 | 118/122 | 22/32 | 35.47 ms |
| Structured + semantic | 116/120 | 118/122 | 32/32 | 53.17 ms |
| Structured + hybrid | 116/120 | 118/122 | 28/32 | 41.43 ms |

Final recall counts expected evidence IDs in the first five returned citations. Raw recall scores the first acceptable skill in each retrieval query and market before routing and subject filtering. The report gives reciprocal ranks and per-language and difficulty breakdowns. For each multi-market method, 144/144 checked citations matched, 4/94 answerable cases were refused, two unavailable outcomes were expected and no timeouts, wrong-market outputs or unsupported numbers were detected. The 12-second scoring threshold includes slow cases as misses. Timings include answer construction and checks on loaded fixtures, excluding HTTP and database loading. Provider cost was zero.

“Median salary क्या है?” and “Show job volume” each triggered clarification in two cities. The parser now recognizes both. The [recheck](../benchmarks/project-questions-recheck.json) passed 120/120 on that same set. It is a regression result. A new independently reviewed set is still needed before enabling model-generated answers. Require zero unauthorized evidence, wrong-market numbers or invented numbers, at least 95% supported-claim precision, at least 90% recall and at most 10% false refusals. Test account isolation separately.

Semantic ranking helped raw retrieval but yielded no additional correct final answers. The first CPU run loaded 135.4 MB of files, took 1.59 seconds to warm up and showed about 467 MB of process RSS growth across the entire suite. Suite CPU time was 12.39 seconds. Keep embeddings experimental until they improve final recall by five percentage points or reliably close an unmet language gap without weakening safety.

## Reproduce locally

From the repository root with the locked Python environment installed, run

```sh
uv run --locked python scripts/evaluate_markets.py --output development.json
uv run --locked python scripts/evaluate_markets.py --split holdout --output recheck.json --review-pack review.json
uv run --locked pytest tests/test_project_questions.py tests/test_web_api.py tests/test_shared_workspace.py
```

The scripts invoke offline pytest and require the development dependencies. Use fresh file names. Give independent reviewers only `review.json`, which contains the synthetic briefs, snippets, selected market letters and empty label fields. Keep `recheck.json` and the original benchmark private until reviewers finish. Reconcile disagreements and freeze the reviewed labels before scoring. These questions have already informed development. Use fresh markets and unseen questions for a prospective accuracy estimate.

To compare all four methods, use an isolated Python 3.11 environment with the application, pytest and `numpy==2.2.6`, `onnxruntime==1.22.1`, `tokenizers==0.21.4` and `psutil==7.0.0`. Obtain the [pinned multilingual-e5-small files](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3) under the model's MIT terms. Place `tokenizer.json` and `onnx/model_qint8_avx512_vnni.onnx` (renamed `model.onnx`) together in a local folder. Run `python scripts/evaluate_markets.py --encoder /path/to/folder --split holdout --output cpu.json` there from the repository root. Both SHA-256 digests are verified before loading. No weights are bundled or downloaded at request time.
