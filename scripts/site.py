"""Refresh the dependency-free Pages leaderboard from published trials only."""

import json
from pathlib import Path
from statistics import mean, median

from scripts.charts import NAMES, PALETTE
from word_search_bench.corpus import (
    CORPUS,
    estimate,
    hallucination_rate,
    merge,
    samples,
)


def billing_gap(panels):
    """Price one unreported attempt per affected trial using same-grid peers."""

    def comparable(r):
        return (
            not r.get("unknown_cost")
            and (r["usd"] or 0) > 0
            and r.get("attempt", 1) == 1
        )

    total = 0.0
    for group in panels.values():
        missing = sum(r["usd"] is None or bool(r.get("unknown_cost")) for r in group)
        if not missing:
            continue
        peers = [r["usd"] for r in group if comparable(r)]
        if not peers:
            peers = [
                r["usd"] for panel in panels.values() for r in panel if comparable(r)
            ]
        if not peers:
            return None
        total += missing * median(peers)
    return total


def board(models, grids, search):
    items = []
    for key, panels in sorted(models.items()):
        model, effort, width, _detail = key
        rows = [r for g in grids for r in panels.get(g, [])]
        if not rows:
            continue
        score, ci = estimate(panels, grids)
        cells = []
        usable = []
        for grid in grids:
            group = panels.get(grid, [])
            answered = samples([r for r in group if r["status"] == "ok"])
            if answered:
                usable.append(mean(map(mean, answered.values())))
            values = samples(group)
            cells.append(
                mean(map(mean, values.values()))
                if values and all(r["points"] is not None for r in group)
                else None
            )
        times = [r["seconds"] for r in rows if r.get("seconds") is not None]
        name = model.split("/")[-1]
        item = {
            "key": key,
            "name": NAMES.get(name, name),
            "effort": effort,
            "width": width,
            "score": score,
            "ci": ci,
            "cells": cells,
            "n": len(rows),
            "bad": sum(r["status"] != "ok" for r in rows),
            "unresolved": sum(r["points"] is None for r in rows),
            "reportedCost": sum(r["usd"] or 0 for r in rows),
            "unknownBills": sum(
                r["usd"] is None or bool(r.get("unknown_cost")) for r in rows
            ),
            "filtered": sum(r.get("finish_reason") == "content_filter" for r in rows),
            "truncated": sum(
                r["status"] != "ok" and r.get("finish_reason") == "length" for r in rows
            ),
            "answeredScore": mean(usable)
            if len(usable) == len(grids) and score is not None
            else None,
            "cost": sum(r["usd"] for r in rows)
            if all(r["usd"] is not None and not r.get("unknown_cost") for r in rows)
            else None,
            "seconds": median(times) if len(times) == len(rows) else None,
            "tokens": sum(r["tokens"] for r in rows)
            if all(r.get("tokens") is not None for r in rows)
            else None,
        }
        if item["unknownBills"]:
            item["estimatedGap"] = billing_gap(panels)
        if search:
            item["hallRate"] = hallucination_rate(panels, grids)
            item["hall"], item["hallCI"] = estimate(panels, grids, "hallucinated")
        items.append(item)
    return {
        "grids": [f"{h}×{w}" for h, w in grids],
        "rows": items,
        "palette": PALETTE["search" if search else "count"],
    }


def build(roots):
    languages = {}
    for signature, models in merge(roots).items():
        task = json.loads(signature)
        if task["protocol"] != 1:
            continue
        search = task["type"] == "word_search"
        kind = "search" if search else "count"
        boards = languages.setdefault(task["language"], {})
        if kind in boards:
            raise ValueError(f"Incompatible {kind} protocols: {signature}")
        grids = sorted(set().union(*models.values()), key=lambda g: g[0] * g[1])
        boards[kind] = board(models, grids, search)
    return languages


def write_data(data, path):
    path.write_text(
        "const boards = "
        + json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
        + ";\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    write_data(
        build(sorted(p.parent for p in CORPUS.glob("*/manifest.json"))),
        Path("docs/data.js"),
    )
