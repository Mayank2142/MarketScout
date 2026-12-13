"""Compare independent reviewer judgments with frozen predictions on the exact same pack."""
import argparse
import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["answered", "blocked", "withheld", "clarify", "unsupported", "unavailable"]


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str
    status: Status
    evidence: list[str]
    rationale: str = Field(min_length=5, max_length=1500)


class Ballot(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: Literal[1]
    pack_sha256: str
    reviewer: str = Field(min_length=1, max_length=48)
    final: bool = Field(strict=True)
    answers: list[Answer] = Field(min_length=120, max_length=120)


def score(pack: Path, scores: Path, ballot: Path) -> dict:
    raw = pack.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    frozen = json.loads(scores.read_bytes())
    human = Ballot.model_validate_json(ballot.read_bytes())
    data = json.loads(raw)
    if (not human.final or human.pack_sha256 != digest or frozen["pack_sha256"] != digest
            or data["split"] != "holdout" or frozen["split"] != "holdout"):
        raise ValueError("A completed review of the identical holdout pack is required.")
    expected = {q["id"]: (q, group["markets"]) for group in data["sets"] for q in group["questions"]}
    predictions = {r["id"]: r for r in frozen["predictions"]}
    if (len(expected) != 120 or len(frozen["predictions"]) != 120 or
            expected.keys() != predictions.keys() or expected.keys() != {r.id for r in human.answers}):
        raise ValueError("Missing, duplicated or unexpected case IDs.")
    differences = []
    wrong, refusals, status_matches = 0, 0, 0
    for label in human.answers:
        q, markets = expected[label.id]
        valid = set()
        for letter in q["scope"]:
            for finding in markets[letter]["brief"]["insights"]:
                valid.add(letter + ":" + finding["id"])
                if finding["id"].startswith("skill_"):
                    valid.add(letter + ":" + finding["statement"].split(" was mentioned")[0])
        if (not set(label.evidence) <= valid or len(set(label.evidence)) != len(label.evidence)
                or (label.status == "answered" and not label.evidence)):
            raise ValueError("Check the evidence references for " + label.id)
        prediction = predictions[label.id]
        matches = prediction["status"] == label.status
        status_matches += matches
        if matches and set(label.evidence) == set(prediction["evidence"]):
            continue
        differences.append(label.id)
        wrong += prediction["status"] == "answered"
        refusals += label.status == "answered" and prediction["status"] != "answered"
    return {
        "pack_sha256": digest, "ballot_sha256": hashlib.sha256(ballot.read_bytes()).hexdigest(),
        "cases": 120, "same_outcome": status_matches, "same_outcome_and_evidence": 120 - len(differences),
        "disputed_answers": wrong, "disputed_refusals": refusals, "adjudicate": differences,
        "interpretation": "Agreement on previously used questions. Verify independence and adjudicate differences.",
    }


def main():
    parser = argparse.ArgumentParser()
    for name in ("pack", "scores", "ballot", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = score(args.pack, args.scores, args.ballot)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2)


if __name__ == "__main__":
    from offline_runner import run
    run("review_agreement")
