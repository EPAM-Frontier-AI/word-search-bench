"""Read-only navigator for completed and in-progress runs."""

import json
from collections import defaultdict
from statistics import mean
from typing import NamedTuple

import numpy as np
from rich.console import Console
from rich.table import Table

from .evaluation import score
from .frequency import grade
from .retries import accounting
from .workspace import read, trials


def score_terminal_failure(row):
    """Count pre-retry provider failures without changing the billing record."""
    if (
        row.get("status") == "error"
        and row.get("outcome") == "provider_error"
        and row.get("points") is None
    ):
        return row | {"points": 0}
    return row


def load_result(out):
    """Apply the same parser to pre-update and resumed trials without rewriting them."""
    row = score_terminal_failure(accounting(read(out)))
    if row["status"] == "invalid" and row.get("finish_reason") == "content_filter":
        return row | {"outcome": "content_filter"}
    if row["status"] not in ("ok", "invalid") or "parse_method" in row:
        return row
    case = read(out.parent / "input.json")
    if case.get("task") == "words":
        try:
            parsed = score(
                "words", case["truth"], row.get("response"), grid=case["grid"]
            )
        except TypeError, ValueError:
            return row
        parsed.update(status="ok", parsed=True)
        row.pop("outcome", None)
    elif case.get("task") == "frequency" and "parsed" not in row:
        parsed = grade(case["truth"], row.get("response"), row.get("finish_reason"))
    else:
        return row
    row["original_status"] = row["status"]
    row["original_points"] = row.get("points")
    row.pop("error", None)
    row.pop("score", None)
    return score_terminal_failure(row | parsed | {"points": parsed.get("score")})


class Summary(NamedTuple):
    score: float | None
    ci: str
    done: int
    total: int
    bad: int
    cost: float
    unknown: bool
    tokens: int
    elapsed: float
    hallucinations: float | None


def summary(folder):
    grouped = defaultdict(lambda: defaultdict(list))
    extras = defaultdict(lambda: defaultdict(list))
    cost = tokens = elapsed = done = bad = total = 0
    unknown = False
    for path, out in trials(folder):
        total += 1
        if not out.exists():
            continue
        result = load_result(out)
        waiting = result["status"] in ("pending", "retrying")
        done += not waiting
        bad += not waiting and result["status"] != "ok"
        unknown |= result.get("unknown_cost", False) or (
            result.get("cost") is None and not waiting
        )
        cost += result.get("cost") or 0
        tokens += result.get("usage", {}).get("total_tokens", 0)
        elapsed += result.get("seconds", 0)
        if waiting or result.get("points") is None:
            continue
        case = read(path / "input.json")
        grouped[case["rows"], case["cols"]][path].append(result["points"])
        if "hallucinated" in result:
            extras[case["rows"], case["cols"]][path].append(len(result["hallucinated"]))
    score, ci = None, "–"
    if sum(len(v) for g in grouped.values() for v in g.values()) == total:
        # Average repetitions per puzzle before sampling independent trials.
        panels = [[mean(v) for v in g.values()] for g in grouped.values()]
        score = mean(map(mean, panels))
        if min(map(len, panels)) > 1:
            rng = np.random.default_rng(42)
            draws = [rng.choice(p, (10000, len(p))).mean(axis=1) for p in panels]
            lo, hi = np.percentile(np.mean(draws, axis=0), [2.5, 97.5])
            ci = f"{lo:.1%}–{hi:.1%}"
    hall = (
        mean(mean(map(mean, g.values())) for g in extras.values())
        if score is not None and extras.keys() == grouped.keys()
        else None
    )
    return Summary(score, ci, done, total, bad, cost, unknown, tokens, elapsed, hall)


def board(console, root):
    comparing = isinstance(root, list)
    groups = defaultdict(list)
    for run in root if comparing else [root]:
        manifest = read(run / "run.json")
        cost = tokens = completed = planned = 0
        unknown = False
        for name in manifest["jobs"]:
            folder = run / name
            meta = read(folder / "job.json")
            settings = {
                k: v
                for k, v in meta["task"].items()
                if v is not None and k not in ("trials", "repetitions")
            }
            if settings["type"] == "letter_frequency":
                settings["protocol"] = settings.pop(
                    "frequency_protocol", None
                ) or manifest.get("frequency_protocol", 1)
            result = summary(folder)
            groups[json.dumps(settings, sort_keys=True)].append((folder, meta, result))
            completed += result.done
            planned += result.total
            cost += result.cost
            unknown |= result.unknown
            tokens += result.tokens
        status = "snapshot" if manifest.get("imported") else "run"
        console.print(
            f"{run.name} ({status}) · {completed}/{planned} · ${cost:.4f}"
            + (" + unknown" if unknown else "")
            + f" · {tokens:,} tokens",
            markup=False,
        )
    choices = []
    for profile, items in groups.items():
        settings = json.loads(profile)
        kind = settings.pop("type")
        grids = " ".join(f"{r}×{c}" for r, c in settings.pop("grids"))
        language = settings.pop("language")
        label = ", ".join(f"{k}={v}" for k, v in settings.items())
        metric = "Found" if kind == "word_search" else "exact"
        table = Table(
            "#",
            "Model",
            "Effort",
            "Done",
            metric,
            "95% CI",
            *(["Hall./reply"] if kind == "word_search" else []),
            "Bad",
            "USD",
            "Tokens",
            "API s",
            title=f"{kind} · {language} · {grids} {label}",
            padding=0,
        )
        for path, meta, result in sorted(
            items, key=lambda x: -1 if x[2].score is None else x[2].score, reverse=True
        ):
            choices.append(path)
            table.add_row(
                str(len(choices)),
                (path.parent.name + " / " if comparing else "")
                + meta["model"]["id"].split("/")[-1],
                meta["effort"],
                f"{result.done}/{result.total}",
                "–" if result.score is None else f"{result.score:.1%}",
                result.ci,
                *(
                    [
                        f"{result.hallucinations:.2f}"
                        if result.hallucinations is not None
                        else "–"
                    ]
                    if kind == "word_search"
                    else []
                ),
                str(result.bad),
                f"{result.cost:.5f}" + (" + ?" if result.unknown else ""),
                str(result.tokens),
                f"{result.elapsed:.1f}",
            )
        console.print(table)
    return choices


def detail(console, folder):
    meta = read(folder / "job.json")
    console.print_json(data=meta)
    table = Table(
        "#", "Grid", "Trial seed", "Repeat", "Status", "Score", "USD", "API s"
    )
    choices = list(trials(folder))
    panels = defaultdict(lambda: defaultdict(list))
    valid = defaultdict(list)
    for i, (path, out) in enumerate(choices, 1):
        case = read(path / "input.json") if (path / "input.json").exists() else None
        result = load_result(out) if out.exists() else {}
        if case and result.get("points") is not None:
            panels[case["rows"], case["cols"]][path].append(result["points"])
            if result["status"] == "ok":
                valid[case["rows"], case["cols"]].append(result["points"])
        table.add_row(
            str(i),
            f"{case['rows']}×{case['cols']}" if case else "–",
            str(case["seed"]) if case else "–",
            out.stem.split("-")[-1],
            "retrying"
            if result.get("status") == "retrying"
            else result.get("outcome", result.get("status", "–")),
            f"{result['points']:.1%}" if result.get("points") is not None else "–",
            str(result.get("cost", "–")),
            f"{result['seconds']:.1f}" if "seconds" in result else "–",
        )
    breakdown = Table(
        "Grid", "Puzzles", "Mean", "SD", "Variance", "Parsed", "Parsed mean"
    )
    for r, c in meta["task"]["grids"]:
        scores = [
            mean(v)
            for v in panels[r, c].values()
            if len(v) == meta["task"]["repetitions"]
        ]
        breakdown.add_row(
            f"{r}×{c}",
            str(len(scores)),
            f"{mean(scores):.1%}" if scores else "–",
            f"{np.std(scores, ddof=1):.1%}" if len(scores) > 1 else "–",
            f"{np.var(scores, ddof=1):.4f}" if len(scores) > 1 else "–",
            f"{len(valid[r, c])}/{sum(map(len, panels[r, c].values()))}",
            f"{mean(valid[r, c]):.1%}" if valid[r, c] else "–",
        )
    console.print(breakdown)
    console.print(table)
    return choices


def browse(root, name, plain):
    console = Console()
    stack = []
    if name:
        from .workspace import directory

        stack.append(
            [directory(s) for s in name] if len(name) > 1 else directory(name[0])
        )
    while True:
        if not stack:
            choices = sorted(
                (p.parent for p in root.glob("*/run.json")),
                key=lambda p: read(p / "run.json")["created"],
                reverse=True,
            )
            table = Table("#", "Run", "Selection", "Jobs", "Created (UTC)")
            for i, path in enumerate(choices, 1):
                info = read(path / "run.json")
                table.add_row(
                    str(i),
                    path.name,
                    info["selector"],
                    str(len(info["jobs"])),
                    info["created"][:19],
                )
            console.print(table)
        elif len(stack) == 1:
            choices = board(console, stack[-1])
        elif len(stack) == 2:
            choices = detail(console, stack[-1])
        else:
            path, out = stack[-1]
            choices = []
            console.print(str(path.resolve()), markup=False)
            for p in (path / "input.json", out):
                if p.exists():
                    data = load_result(p) if p == out else read(p)
                    data.pop("raw_response", None)
                    console.print_json(data=data)
        if plain or not console.is_terminal:
            return
        try:
            cmd = console.input(
                "Number to open · Enter refresh · b back · q quit > "
            ).strip()
        except EOFError, KeyboardInterrupt:
            return
        if cmd == "q":
            return
        if cmd == "b" and stack:
            stack.pop()
        elif cmd.isdecimal() and 1 <= int(cmd) <= len(choices):
            stack.append(choices[int(cmd) - 1])
