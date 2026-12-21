"""Choose shared C sizes from a completed B panel, never from C scores."""

import json
from statistics import mean, median, pstdev

from scripts.report import combine
from scripts.study import CONFIG, ROOT, read_log


def select(config, records):
    scores = {
        (r["requested"], r["effort"], r["rows"], r["cols"], r["seed"]): r["score"]
        for r in records
        if r["stage"] == "frequency" and r.get("status") in ("ok", "invalid")
    }
    expected = (
        len(config["models"])
        * len(config["efforts"])
        * len(config["seeds"])
        * len(config["frequency"])
    )
    if len(scores) != expected:
        raise ValueError(f"B requires {expected} scored cases; have {len(scores)}")
    stats = []
    for r, c in config["frequency"]:
        if r * c < 72:
            continue
        values = [
            mean(scores[m, e, r, c, s] for s in config["seeds"])
            for m in config["models"]
            for e in config["efforts"]
        ]
        stats.append(
            {"grid": [r, c], "median": median(values), "spread": pstdev(values)}
        )
    # Leave at least two larger grids. Require the easy range to be contiguous.
    easy = 0
    for i, row in enumerate(stats[:-2]):
        if row["median"] < 0.9:
            break
        easy = i
    hard = next(
        (i for i in range(easy + 2, len(stats)) if stats[i]["median"] <= 0.5),
        len(stats) - 1,
    )
    middle = max(range(easy + 1, hard), key=lambda i: stats[i]["spread"])
    return {
        "words": [stats[i]["grid"] for i in (easy, middle, hard)],
        "candidates": stats,
    }


if __name__ == "__main__":
    config = json.loads(CONFIG.read_text())
    decision = select(config, combine(read_log()))
    print(json.dumps(decision, indent=2))
    (ROOT / "selection.json").write_text(json.dumps(decision, indent=2) + "\n")
