"""Live ensemble viewer. Reads the ledger without taking the runner's lock."""

import argparse
import json
import time
from collections import Counter, defaultdict
from statistics import mean

import numpy as np
from rich.console import Console, Group
from rich.live import Live
from rich.table import Table
from rich.text import Text

from scripts.study import CONFIG, balances, read_log


def metric(row):
    if row["status"] != "ok":
        return 0.0, 0.0
    if row["task"] == "frequency":
        truth = Counter(row["truth"])
        pred = Counter(row["predicted"])
        overlap = (truth & pred).total()
        return row["score"], 2 * overlap / (truth.total() + pred.total())
    hits = len(row["found"])
    return 2 * hits / (len(row["truth"]) + hits + len(row["extra"])), row["score"]


def combine(events):
    data = {}
    for event in events:
        key = event["key"]
        if event["kind"] == "start":
            data[key] = event
        else:
            data[key] = data[key] | event
    return list(data.values())


def interval(samples):
    lo, hi = np.percentile(samples, [2.5, 97.5]) * 100
    return f"{lo:.1f}–{hi:.1f}"


def bootstrap(values, task):
    # Same indices for every model and effort. Resample trials within grids.
    rng = np.random.default_rng(42 if task == "frequency" else 43)
    a = np.asarray(values)
    indices = rng.integers(a.shape[1], size=(len(a), 10000, a.shape[1]))
    return np.take_along_axis(a[:, None, :], indices, axis=2).mean(axis=(0, 2))


def show_cell(values, n):
    if not values:
        return "·"
    x = mean(values) * 100
    color = (
        "green"
        if x >= 90
        else "bright_green"
        if x >= 75
        else "yellow"
        if x >= 50
        else "dark_orange"
        if x >= 25
        else "red"
    )
    return Text(f"{x:.0f}" + ("*" if len(values) < n else ""), style=color)


def view(config, events, efforts, detail):
    records = combine(events)
    billed = sum(e.get("cost") or 0 for e in events)
    held = sum(balances(events).values()) - billed
    prior = config["prior_spend"]
    blocks = [
        Text(
            f"OpenRouter  ${prior:.4f} prior + ${billed:.4f} reported + ${held:.4f} reserved/unknown / ${config['budget']} cap"
        )
    ]
    by_model = defaultdict(list)
    points = defaultdict(dict)
    n = len(config["seeds"])
    tasks = ["frequency", "words"] if config["words"] else ["frequency"]
    for row in records:
        if row["stage"] == "pilot" or row["kind"] != "finish":
            continue
        model, effort = row["requested"], row["effort"]
        by_model[model, effort].append(row)
        if row["status"] != "error":
            points[model, effort, row["task"], row["rows"], row["cols"]][
                row["seed"]
            ] = metric(row)
    for stage in ["pilot", *tasks]:
        group = [r for r in records if r["stage"] == stage]
        stats = Counter(r.get("status", "pending") for r in group)
        total = (
            len(config["models"])
            * len(config["efforts"])
            * (1 if stage == "pilot" else n * len(config[stage]))
        )
        blocks.append(
            Text(
                f"{stage}: {len(group) - stats['pending']}/{total} finished  {stats['pending']} outstanding  {stats['invalid']} invalid  {stats['error']} failed"
            )
        )
    estimates = {}
    for effort in efforts:
        for task in tasks:
            grids = config[task]
            table = Table(
                "Model",
                *(f"{r}×{c}" for r, c in grids),
                "G90",
                "G75",
                "G50",
                title=f"{effort} · {task} · "
                + ("exact %" if task == "frequency" else "F1 %"),
                padding=0,
            )
            for model in config["models"]:
                groups = [points[model, effort, task, r, c] for r, c in grids]
                scores = [[g[s][0] for s in config["seeds"] if s in g] for g in groups]
                limits = []
                for cutoff in (0.9, 0.75, 0.5):
                    limit = "–"
                    for (r, c), values in zip(grids, scores):
                        if len(values) != n or mean(values) < cutoff:
                            break
                        limit = f"{r}×{c}"
                    limits.append(limit)
                table.add_row(
                    model.split("/")[1], *[show_cell(v, n) for v in scores], *limits
                )
                if all(len(v) == n for v in scores):
                    estimates[model, effort, task] = (
                        float(np.mean(scores)),
                        bootstrap(scores, task),
                    )
            blocks.append(table)
        board = Table(
            "Model",
            "Score",
            "95% CI",
            "USD",
            "Input",
            "Output",
            "Reason",
            "P95 s",
            "Bad",
            title=f"{effort} · "
            + ("B + C" if len(tasks) == 2 else "B only")
            + " · completed panels only",
            padding=0,
        )
        ranks = []
        incomplete = []
        expected = n * sum(len(config[t]) for t in tasks)
        for model in config["models"]:
            rows = by_model[model, effort]
            if not rows:
                continue
            valid = all((model, effort, t) in estimates for t in tasks)
            value = -1
            ci = "–"
            if valid:
                value = mean(estimates[model, effort, t][0] for t in tasks)
                boot = np.mean([estimates[model, effort, t][1] for t in tasks], axis=0)
                estimates[model, effort, "all"] = (value, boot)
                ci = interval(boot)
            else:
                failed = sum(r["status"] == "error" for r in rows)
                incomplete.append(
                    Text(
                        f"– {model.split('/')[-1]}: {len(rows) - failed}/{expected} scored, {expected - len(rows)} outstanding, {failed} provider errors"
                    )
                )
            usage = [r.get("usage", {}) for r in rows]
            reasoning = [
                (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
                for u in usage
            ]
            ranks.append(
                (
                    value,
                    model.split("/")[1],
                    ci,
                    f"{sum(r['cost'] or 0 for r in rows):.4f}",
                    str(sum(u.get("prompt_tokens", 0) for u in usage)),
                    str(sum(u.get("completion_tokens", 0) for u in usage)),
                    str(sum(reasoning))
                    if all(v is not None for v in reasoning)
                    else "?",
                    f"{np.percentile([r['seconds'] for r in rows], 95):.1f}",
                    str(sum(r["status"] != "ok" for r in rows)),
                )
            )
        for value, name, *rest in sorted(ranks, reverse=True):
            board.add_row(name, f"{100 * value:.1f}" if value >= 0 else "–", *rest)
        blocks.append(board)
        blocks.extend(incomplete)
    if len(efforts) == 2:
        delta = Table(
            "Model", "High − medium (pp)", "Paired 95% CI", title="Reasoning gain"
        )
        for model in config["models"]:
            if all((model, e, "all") in estimates for e in efforts):
                (m, bm), (h, bh) = [
                    estimates[model, e, "all"] for e in ["medium", "high"]
                ]
                delta.add_row(
                    model.split("/")[1], f"{100 * (h - m):+.1f}", interval(bh - bm)
                )
        if delta.row_count:
            blocks.append(delta)
    if detail:
        if len(efforts) == 2:
            for task in tasks:
                gains = Table(
                    "Model",
                    *(f"{r}×{c}" for r, c in config[task]),
                    title=f"{task} · high − medium (pp)",
                    padding=0,
                )
                for model in config["models"]:
                    cells = []
                    for r, c in config[task]:
                        m, h = [
                            points[model, effort, task, r, c]
                            for effort in ["medium", "high"]
                        ]
                        cells.append(
                            f"{100 * mean(h[s][0] - m[s][0] for s in config['seeds']):+.1f}"
                            if len(h) == len(m) == n
                            else "–"
                        )
                    gains.add_row(model.split("/")[1], *cells)
                blocks.append(gains)
        tokens = Table(
            "Model",
            "Effort",
            "N",
            "Total tok",
            "Cached",
            "Tok/req",
            "$/req",
            "Avg s",
            "Limit",
            "Invalid",
            "Error",
            title="Usage excluding pilot",
            padding=0,
        )
        for (model, e), group in sorted(by_model.items()):
            if e not in efforts:
                continue
            usage = [r.get("usage", {}) for r in group]
            total = sum(u.get("total_tokens", 0) for u in usage)
            cached = sum(
                (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
                for u in usage
            )
            limits = sum(r.get("finish_reason") == "length" for r in group)
            tokens.add_row(
                model.split("/")[1],
                e,
                str(len(group)),
                str(total),
                str(cached),
                f"{total / len(group):.0f}",
                f"{mean(r['cost'] or 0 for r in group):.5f}",
                f"{mean(r['seconds'] for r in group):.1f}",
                str(limits),
                str(sum(r["status"] == "invalid" for r in group)),
                str(sum(r["status"] == "error" for r in group)),
            )
        blocks.append(tokens)
        stats = Table(
            "Model",
            "Effort",
            "Task",
            "Grid",
            "N",
            "Mean",
            "SD",
            "Variance",
            "95% CI",
            "Soft/Recall",
            "Valid mean",
            "Limit",
            "Mean s",
            padding=0,
        )
        for (model, e, task, r, c), g in sorted(points.items()):
            if not g or e not in efforts:
                continue
            scores, aux = zip(*g.values())
            subset = [
                x
                for x in by_model[model, e]
                if (x["task"], x["rows"], x["cols"]) == (task, r, c)
            ]
            seconds = [x["seconds"] for x in subset]
            valid_scores = [metric(x)[0] for x in subset if x["status"] == "ok"]
            stats.add_row(
                model.split("/")[1],
                e,
                task,
                f"{r}x{c}",
                str(len(g)),
                f"{mean(scores):.1%}",
                f"{np.std(scores, ddof=1):.1%}" if len(g) > 1 else "–",
                f"{np.var(scores, ddof=1):.4f}" if len(g) > 1 else "–",
                interval(bootstrap([scores], task)) if len(g) == n else "–",
                f"{mean(aux):.1%}",
                f"{mean(valid_scores):.1%}" if valid_scores else "–",
                str(sum(x.get("finish_reason") == "length" for x in subset)),
                f"{mean(seconds):.1f}",
            )
        blocks.append(stats)
    blocks.append(
        Text(
            "* partial; · untested. Invalid outputs score 0. Errors block ranking. G = last consecutive grid at threshold."
        )
    )
    return Group(*blocks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--effort", choices=["medium", "high"])
    parser.add_argument("--detail", action="store_true")
    args = parser.parse_args()
    config = json.loads(CONFIG.read_text())

    def display():
        return view(
            config,
            read_log(),
            [args.effort] if args.effort else config["efforts"],
            args.detail,
        )

    console = Console()
    if args.watch:
        with Live(display(), console=console, auto_refresh=False) as live:
            try:
                while True:
                    time.sleep(3)
                    live.update(display(), refresh=True)
            except KeyboardInterrupt:
                pass
    else:
        console.print(display())
