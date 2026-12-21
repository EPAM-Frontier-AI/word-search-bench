import json
import time
from collections import defaultdict
from statistics import mean

from rich.console import Console, Group
from rich.live import Live
from rich.table import Table
from rich.text import Text


def snapshot(path):
    state = json.loads((path / "progress.json").read_text())
    log = path / "results.jsonl"
    rows = []
    if log.exists():
        with log.open(encoding="utf8") as stream:
            for line in stream:
                if line.endswith("\n"):
                    rows.append(json.loads(line))
    return state, rows


def report(job, state, rows):
    cost = f"${state['cost']:.6f}"
    if state["unknown_costs"]:
        cost += f" + {state['unknown_costs']} unknown"
    headline = Text(
        f"{job['model']}  {state['status']}  {state['completed']}/{state['total']}  {state['elapsed']:.1f}s  {cost}  errors: {state['errors']}"
    )
    groups = defaultdict(list)
    for row in rows:
        groups[row["task"], row["rows"], row["cols"], row["width"]].append(row)
    table = Table(
        "Task",
        "Grid",
        "Width",
        "N",
        "Score",
        "Prec.",
        "Avg s",
        "USD",
        "Flag",
        padding=(0, 1),
    )
    first_low = {}
    for (task, r, c, width), items in sorted(
        groups.items(), key=lambda x: (x[0][0], x[0][3], x[0][1] * x[0][2])
    ):
        scored = [v["score"] for v in items if "score" in v]
        precision = [
            v.get("precision", 0) for v in items if "score" in v and task == "words"
        ]
        value = mean(scored) if scored else None
        flag = ""
        if len(scored) != len(items):
            flag = "ERROR"
        elif any(v["status"] == "invalid" for v in items):
            flag = (
                "LIMIT"
                if any(v.get("finish_reason") == "length" for v in items)
                else "INVALID"
            )
        elif len(scored) < len(job["seeds"]):
            flag = "partial"
        elif value < job["threshold"]:
            flag = "LOW"
            first_low.setdefault((task, width), f"{r}×{c}")
        price = sum(v["cost"] or 0 for v in items)
        table.add_row(
            task,
            f"{r}×{c}",
            str(width),
            str(len(scored)),
            f"{value:.1%}" if scored else "-",
            f"{mean(precision):.1%}" if precision else "-",
            f"{mean(v['seconds'] for v in items):.1f}",
            f"{price:.6f}" if all(v["cost"] is not None for v in items) else "?",
            flag,
            style="red" if flag and flag != "partial" else None,
        )
    legend = Text(
        f"LOW < {job['threshold']:.0%}. Count: exact. Frequency: fraction exact. Words: recall and precision."
    )
    if first_low:
        legend.append(
            "\nFirst LOW by cell count: "
            + ", ".join(
                f"{task}@{width}: {grid}" for (task, width), grid in first_low.items()
            )
        )
    return Group(headline, table, legend)


def show(path, watch, index):
    job = json.loads((path / "job.json").read_text())
    console = Console()
    state, rows = snapshot(path)
    if index is not None:
        if not 1 <= index <= len(rows):
            raise ValueError("No completed case with that index")
        console.print_json(data=rows[index - 1])
    elif watch:
        with Live(
            report(job, state, rows), console=console, auto_refresh=False
        ) as live:
            while state["status"] == "running":
                time.sleep(1)
                state, rows = snapshot(path)
                live.update(report(job, state, rows), refresh=True)
    else:
        console.print(report(job, state, rows))
