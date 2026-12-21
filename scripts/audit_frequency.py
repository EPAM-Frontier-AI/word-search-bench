"""Read-only replay of saved frequency responses. No network calls or rescoring in place."""

import argparse
import json
from collections import Counter
from pathlib import Path

from scripts.report import combine
from scripts.study import read_log
from word_search_bench.frequency import grade


def records(run):
    if run == "ensemble":
        for r in combine(read_log()):
            if r["stage"] == "frequency":
                yield r["key"], r
    else:
        root = Path("runs/library") / run
        if not (root / "run.json").exists():
            raise ValueError(f"Unknown run: {run}")
        for out in sorted(root.glob("*/*/output-*.json")):
            case = json.loads((out.parent / "input.json").read_text())
            if case["task"] == "frequency":
                yield str(out.relative_to(root)), case | json.loads(out.read_text())


def audit(run):
    for key, r in records(run):
        truth = Counter("".join(r["grid"]))
        if truth != r["truth"]:
            raise ValueError(f"Ground truth mismatch: {key}")
        old = r.get("status", "pending")
        if old in ("pending", "retrying"):
            new = {"outcome": "pending"}
        elif r.get("outcome") == "retry_exhausted":
            new = {"outcome": "retry_exhausted", "parsed": False, "score": 0}
        elif old == "error":
            new = {"outcome": r.get("outcome", "transport_error")}
        else:
            new = grade(truth, r.get("response"), r.get("finish_reason"))
        if new.get("parsed"):
            counts = new["predicted"]
            mismatches = sum(
                counts.get(k, 0) != truth[k] for k in set(counts) | set(truth)
            )
            check = 1 - mismatches / len(set(counts) | set(truth))
            if abs(check - new["score"]) > 1e-12:
                raise ValueError(f"Score mismatch: {key}")
        yield {"case": key, "original": old, "old_score": r.get("score"), **new}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+")
    parser.add_argument("--jsonl", action="store_true")
    args = parser.parse_args()
    for run in args.runs:
        rows = list(audit(run))
        if args.jsonl:
            for row in rows:
                print(json.dumps({"run": run, **row}, ensure_ascii=False))
            continue
        print(run, len(rows), Counter(r["outcome"] for r in rows))
        attempts = [
            r
            for r in rows
            if r["outcome"] not in ("pending", "provider_error", "transport_error")
        ]
        parsed = [r["score"] for r in attempts if r.get("parsed")]
        if attempts:
            print(
                f"Answer rate: {len(parsed) / len(attempts):.2%} ({len(parsed)}/{len(attempts)}) · end-to-end: {sum(parsed) / len(attempts):.2%}"
            )
        if parsed:
            print(f"Accuracy on parsed answers: {sum(parsed) / len(parsed):.2%}")
        print("Formats:", Counter(r["parse_method"] for r in rows if r.get("parsed")))
        print(
            "Changed accepted answers:",
            sum(
                r["original"] == "ok" and r["old_score"] != r.get("score") for r in rows
            ),
        )
        for r in rows:
            if r["original"] == "invalid" and r.get("parsed"):
                print("Recovered:", r["case"], f"{r['score']:.2%}")
