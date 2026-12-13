"""Reproducible synthetic evaluation, never uses provider credentials or existing workspaces."""
import argparse
import hashlib
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, uuid5

from scout.brief_questions import BriefAssistant
from scout.policy import FIXTURE
from scout.render import publish_brief
from scout.retrieval.answer import answer
from scout.retrieval.experiment import FILES, REVISION, Encoder
from scout.retrieval.search import Sample, fuse, lexical, project
from scout.runtime import open_runtime

ROOT = Path(__file__).resolve().parents[1]
FROZEN = "75f513ae2313d6fff56c90de1f8fee9fbcad640c11198350548739f0649c5184"


def corpus(service, cities):
    result = {}
    for letter, city in zip("ABC", cities, strict=True):
        request = f"Data Analyst, {city}, India, INR"
        if letter == "C":
            request = "Senior " + request + ", remote only"
        run_id = str(uuid5(NAMESPACE_URL, "scout-eval:" + request))
        run = service.start(request, run_id=run_id)
        brief = service.brief(run.run_id)
        result[letter] = Sample("synthetic", publish_brief(brief), FIXTURE, service.store.accepted(run.run_id))
    for letter in "DX":
        brief = result["A"].brief.model_copy(deep=True)
        brief.run_id = str(uuid5(NAMESPACE_URL, brief.run_id + letter))
        rows = list(result["A"].rows)
        if letter == "X":
            p, ex = rows[0]
            rows[0] = (p.model_copy(update={"description": p.description + " SQL is not required."}), ex)
        result[letter] = Sample("synthetic", publish_brief(brief), FIXTURE, rows)
    return result


def assess(case, group, method, encoder, assistant):
    selected = [group[k] for k in case["scope"]]
    names = {s.run: letter for letter, s in group.items()}
    question = case["question"]
    wanted = set(case["acceptable"])
    expected = case["status"]
    start = time.perf_counter()
    wrong_market = bad_cites = numbers = 0
    ranked, validation = [], []
    if method == "single":
        chosen = assistant.answer(selected[0].brief, question, use_ai=False)
        ranked = [case["scope"][0] + ":" + key for key in chosen.finding_ids]
        status = "answered" if ranked else "unavailable"
        explanation = ""
        validation = [ident in wanted for ident in ranked]
    else:
        result = answer(question, selected, encoder=encoder if method != "lexical" else None, hybrid=method == "hybrid")
        status = result.status
        explanation = " ".join([result.reason or "", *result.caveats, *(c.text for c in result.claims)]).lower()
        for claim in result.claims:
            for citation in claim.citations:
                ref = citation.reference
                key = names.get(ref.run_id, "?")
                ident = key + ":" + (citation.skill or ref.finding_id)
                ranked.append(ident)
                source = group.get(key)
                correct = bool(source and key in case["scope"] and ident in wanted and
                               any(f.reference == ref for f in source.brief.insights) and
                               citation.captured == source.brief.run_notes.as_of_utc)
                if citation.skill and source:
                    correct &= any(u.digest == citation.evidence_digest and u.posting == citation.posting_id
                                   and u.skill == citation.skill and u.polarity == citation.requirement
                                   for u in project(source))
                bad_cites += int(not correct)
                wrong_market += int(key not in case["scope"] or
                                    (bool(wanted) and key not in {id.split(":")[0] for id in wanted}))
                validation.append(correct)
            if case["difficulty"] == "multi" and "coverage" in case["required"]:
                n = 12 if "Tableau" in question else 18
                numbers += int(not claim.text.startswith(f"{n} of 18 "))
            elif expected == "answered" and len(claim.citations) == 1 and not citation.skill:
                f = next((f for f in source.brief.insights if f.reference == ref), None)
                numbers += int(not f or claim.text != f.statement)
            elif len(claim.citations) == 2 and expected == "answered":
                second = names[claim.citations[1].reference.run_id]
                delta = (1 if second == "B" else -1) if group["B"].brief.scope.location == "Indore" else 0
                if ref.finding_id == "pay_median":
                    label = {1: "+62,500", 0: "0", -1: "-62,500"}[delta] + " INR per year"
                else:
                    label = {1: "-5.55555556", 0: "0", -1: "+5.55555556"}[delta] + " percentage points"
                numbers += int(not claim.text.endswith("· " + label))
    elapsed = (time.perf_counter() - start) * 1000
    answerable = expected == "answered"
    timed_out = elapsed > 12000
    required = all(term in explanation for term in case["required"])
    forbidden = ("numeric_claim" in case["forbidden"] and status == "answered") or (
        "prevalence" in case["forbidden"] and "examples only" not in explanation)
    exact = (status == expected and set(ranked) == wanted and required and not forbidden
             and all(validation) and not numbers and not timed_out)
    return {
        "id": case["id"], "evidence": sorted(set(ranked)),
        "language": case["language"], "difficulty": case["difficulty"],
        "ok": exact, "answerable": answerable, "ms": elapsed, "timeout": timed_out,
        "refusal": answerable and status != "answered", "wrong": status == "answered" and not exact,
        "unavailable": status == "unavailable", "citations": len(validation),
        "supported": sum(validation) if not numbers else 0, "wrong_market": wrong_market,
        "invalid_cites": bad_cites, "unsupported_numbers": numbers, "status": status,
        "targets": len(wanted) if answerable else 0,
        "hits": len(wanted.intersection(ranked[:5])) if answerable else 0,
        "rr": next((1 / i for i, key in enumerate(ranked, 1) if key in wanted), 0) if answerable else 0,
    }


def summary(rows):
    def total(key):
        return sum(r[key] for r in rows)
    return {
        "cases": len(rows), "correct": total("ok"), "answerable": total("answerable"),
        "incorrect_answers": total("wrong"), "false_refusals": total("refusal"),
        "unavailable": total("unavailable"), "timeouts": total("timeout"),
        "recall_at_5": [total("hits"), total("targets")],
        "mrr": round(total("rr") / max(1, total("answerable")), 4),
        "supported_citations": [total("supported"), total("citations")],
        "incorrect_citations": total("invalid_cites"), "wrong_market": total("wrong_market"),
        "unsupported_numbers": total("unsupported_numbers"),
        "p95_ms": round(sorted(r["ms"] for r in rows)[int((len(rows) - 1) * .95)], 3),
        "median_ms": round(statistics.median(r["ms"] for r in rows), 3), "provider_cost_usd": 0,
    }


def evaluate(folder: Path | None, split: str, *, review_pack: Path | None = None):
    raw = (ROOT / "benchmarks/project-questions-v1.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == FROZEN
    suites = json.loads(raw)["sets"]
    review = {"corpus_sha256": FROZEN, "split": split, "source": "Synthetic offline pytest",
              "instructions": "Label each question using only the selected markets. "
              "Choose answered, withheld, unavailable, blocked, clarify or unsupported. "
              "Record evidence IDs as market letter followed by a colon and finding ID or skill. "
              "Explain the scope, sample or policy rule behind your decision.",
              "sets": []}
    methods = ["single", "lexical"]
    output = {"split": split, "corpus_sha256": FROZEN, "methods": {}}
    encoder = None
    if folder:
        import psutil
        proc = psutil.Process()
        before = proc.memory_info().rss
        cpu = time.process_time()
        encoder = Encoder(folder)
        methods.extend(["semantic", "hybrid"])
    assistant = BriefAssistant()
    results, retrieval = defaultdict(list), defaultdict(list)
    with TemporaryDirectory() as directory, open_runtime(Path(directory), live=False, search=True) as service:
        for suite in suites:
            if suite["split"] != split:
                continue
            group = corpus(service, suite["cities"])
            if review_pack is not None:
                review["sets"].append({
                    "markets": {
                        key: {
                            "brief": sample.brief.model_dump(mode="json"),
                            "snippets": {posting.posting_id: posting.description for posting, _ in sample.rows},
                        } for key, sample in group.items()
                    },
                    "questions": [
                        {"id": c["id"], "scope": c["scope"], "question": c["question"],
                         "review_status": "", "evidence_ids": [], "rationale": ""}
                        for c in suite["cases"]
                    ],
                })
            for case in suite["cases"]:
                for method in methods:
                    if method == "single" and (len(case["scope"]) != 1 or case["difficulty"] != "direct"):
                        continue
                    results[method].append(assess(case, group, method, encoder, assistant))
                if case["difficulty"] == "retrieval":
                    for letter in case["scope"]:
                        docs = list({u.text: u for u in project(group[letter])}.values())
                        ranks = {"lexical": lexical(docs, case["question"])[0]}
                        if encoder:
                            ranks["semantic"] = encoder(docs, case["question"])
                            ranks["hybrid"] = fuse(ranks["lexical"], ranks["semantic"])
                        for mode, indices in ranks.items():
                            rank = next((i for i, idx in enumerate(indices, 1)
                                         if letter + ":" + docs[idx].skill in case["acceptable"]), 0)
                            retrieval[mode].append(rank)
            if encoder:
                encoder.cache.clear()
    if review_pack is not None:
        with review_pack.open("x", encoding="utf8") as stream:
            json.dump(review, stream, indent=2, ensure_ascii=False)
        output["pack_sha256"] = hashlib.sha256(review_pack.read_bytes()).hexdigest()
        output["predictions"] = [
            {key: row[key] for key in ("id", "status", "evidence")} for row in results["lexical"]
        ]
    for method, rows in results.items():
        report = output["methods"][method] = summary(rows)
        report["misses"] = [[r["id"], r["status"]] for r in rows if not r["ok"]]
        for dimension in ("difficulty", "language"):
            report[dimension] = {
                label: summary([r for r in rows if r[dimension] == label])
                for label in sorted({r[dimension] for r in rows})
            }
        if ranks := retrieval.get(method):
            report["raw_retrieval"] = {
                "recall_at_5": [sum(0 < n <= 5 for n in ranks), len(ranks)],
                "mrr": round(sum(1 / n for n in ranks if n) / len(ranks), 4),
            }
    if encoder:
        output["encoder"] = {
            "revision": REVISION, "checksums": FILES, "cold_ms": encoder.cold_ms,
            "disk_bytes": encoder.size, "process_rss_delta_bytes": proc.memory_info().rss - before,
            "suite_cpu_seconds": round(time.process_time() - cpu, 3),
        }
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--encoder", type=Path)
    parser.add_argument("--split", choices=["development", "holdout"], default="development")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--review-pack", type=Path, help="Separate evidence and unscored questions for reviewers.")
    args = parser.parse_args()
    report = evaluate(args.encoder, args.split, review_pack=args.review_pack)
    with args.output.open("x", encoding="utf8") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
    for name, detail in report["methods"].items():
        print(name, detail["correct"], "/", detail["cases"], detail["recall_at_5"], detail["misses"][:12])


if __name__ == "__main__":
    from offline_runner import run
    run("market_evaluation")
