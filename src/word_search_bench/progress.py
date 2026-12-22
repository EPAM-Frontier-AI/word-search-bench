"""Read-only progress across run directories and the original study ledger."""

import fcntl
import json
import time
from dataclasses import dataclass
from statistics import mean

from rich.console import Console, Group
from rich.live import Live
from rich.table import Table
from rich.text import Text

from .browser import load_result
from .corpus import CORPUS, merge, samples
from .retries import accounting
from .workspace import read, trials


@dataclass
class Progress:
    total: int
    ok: int = 0
    invalid: int = 0
    errors: int = 0
    pending: int = 0
    cost: float = 0
    unknown: int = 0

    @property
    def finished(self):
        return self.ok + self.invalid + self.errors

    def add(self, row, *, count_cost=True):
        status = row.get("status", "pending")
        if status in ("pending", "retrying"):
            self.pending += 1
        elif status == "ok":
            self.ok += 1
        elif status == "invalid":
            self.invalid += 1
        else:
            self.errors += 1
        if row.get("unknown_cost"):
            self.unknown += 1
        if row.get("cost") is not None:
            if count_cost:
                self.cost += row["cost"]
        elif status != "pending" and row.get("http_status") != 429:
            self.unknown += 1


def locked(path):
    if not path.exists():
        return False
    with path.open("rb") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def library(root):
    manifest = read(root / "run.json")
    jobs = {}
    for name in manifest["jobs"]:
        folder = root / name
        task = read(folder / "job.json")["task"]
        p = Progress(len(task["grids"]) * task["trials"] * task["repetitions"])
        for path, out in trials(folder):
            if out.is_file():
                p.add(
                    load_result(out)
                    if (path / "input.json").is_file()
                    else accounting(read(out))
                )
        jobs[name] = p
    return jobs, locked(root / "lock")


def study(root):
    ledger = root / "ledger.jsonl"
    jobs = {}
    for stage in ("pilot", "frequency", "words"):
        path = root / f"{stage}.json"
        if not path.exists():
            continue
        config = read(path)
        total = 1 if stage == "pilot" else len(config["seeds"]) * len(config[stage])
        for model in config["models"]:
            for effort in config["efforts"]:
                jobs[f"{model.split('/')[-1]}.{effort}.{stage}"] = Progress(total)
    latest = {}
    with ledger.open("rb") as f:
        for line in f:
            if not line.endswith(b"\n"):
                continue
            event = json.loads(line)
            key = event["key"]
            if event["kind"] == "start":
                name = f"{event['requested'].split('/')[-1]}.{event['effort']}.{event['stage']}"
                latest[key] = (name, event)
            else:
                name = latest[key][0]
                latest[key] = (name, event)
                # Bill all attempts, but count each logical trial only once.
                jobs[name].cost += event.get("cost") or 0
    for name, row in latest.values():
        jobs[name].add(row, count_cost=False)
    return jobs, locked(ledger)


def display(root, names, detail):
    entries = {}
    old = root.parent / "ensemble"
    if (old / "ledger.jsonl").exists():
        entries["ensemble"] = (study, old)
    for p in sorted(root.glob("*/run.json")):
        if not read(p).get("imported"):
            entries[p.parent.name] = (library, p.parent)
    missing = set(names) - entries.keys()
    if missing:
        raise ValueError(f"Unknown run: {sorted(missing)}")
    table = Table(
        "Run / job",
        "State",
        "Finished",
        "%",
        "Pending",
        "Invalid",
        "Errors",
        "USD",
        padding=0,
    )

    def line(name, p, active, job=False):
        state = "done" if p.finished == p.total else "running" if active else "idle"
        if state == "done" and p.errors:
            state = "errors"
        table.add_row(
            Text(name),
            state,
            f"{p.finished}/{p.total}",
            f"{p.finished / p.total:.1%}",
            str(p.pending),
            str(p.invalid),
            str(p.errors),
            f"{p.cost:.4f}" + (" + ?" if p.unknown else ""),
            style="dim" if job else "bold",
        )

    for name in names or entries:
        loader, path = entries[name]
        jobs, active = loader(path)
        summary = Progress(
            **{
                key: sum(getattr(p, key) for p in jobs.values())
                for key in vars(Progress(0))
            }
        )
        line(name, summary, active)
        if detail:
            for key, p in jobs.items():
                line("  " + key, p, active and bool(p.pending), True)
    return Group(
        table,
        Text(
            "Finished includes invalid answers and errors. USD = reported charges for these runs."
        ),
    )


def heat_cell(puzzles, expected):
    if not puzzles:
        return Text("·", style="dim")
    score = mean(mean(repeats) for repeats in puzzles.values())
    partial = sum(map(len, puzzles.values())) < expected
    color = (
        "bright_green"
        if score >= 0.9
        else "green"
        if score >= 0.75
        else "yellow"
        if score >= 0.5
        else "dark_orange"
        if score >= 0.25
        else "red"
    )
    return Text(f"{score * 100:.0f}" + ("*" if partial else ""), style=color)


def results_frame(roots, effort=None, width=120):
    groups = merge(roots, effort)
    if not groups:
        raise ValueError("No matching jobs")
    recent = []
    overall = Progress(0)
    blocks = []
    from .catalog import Catalog

    aliases = {m.id: k for k, m in Catalog.load().models.items()}
    for signature, models in groups.items():
        task = json.loads(signature)
        grids = sorted(set().union(*models.values()), key=lambda g: g[0] * g[1])
        search = task["type"] == "word_search"
        compact = sum(len(f"{r}×{c}") + 1 for r, c in grids) + 16 > width
        headers = [f"{r}\n{c}" if compact else f"{r}×{c}" for r, c in grids]
        table = Table(
            "Found %" if search else "Exact %",
            "N",
            *headers,
            padding=0,
            show_edge=False,
            title=f"{task['type']} · {task['language']} · v{task['protocol']}"
            + (" · rows above columns" if compact else ""),
        )
        hall = (
            Table(
                "Hall./reply",
                *headers,
                padding=0,
                show_edge=False,
            )
            if search
            else None
        )
        for column in table.columns[1:]:
            column.justify = "right"
        for (model, e, image_width, detail), panels in models.items():
            label = aliases.get(model, model.split("/")[-1]) + "/" + e[0].upper()
            if sum(k[:2] == (model, e) for k in models) > 1:
                label += f"@{image_width}/{detail}"
            cells = []
            extras = []
            scored = 0
            for g in grids:
                rows = panels.get(g, [])
                cells.append(heat_cell(samples(rows), len(rows)))
                if search:
                    values = samples(rows, "hallucinated")
                    extras.append(
                        f"{mean(map(mean, values.values())):.1f}" if values else "–"
                    )
                for row in rows:
                    overall.total += 1
                    if row["status"] == "queued":
                        continue
                    overall.add(
                        {
                            "status": row["status"],
                            "cost": row["usd"],
                            "unknown_cost": row["unknown_cost"],
                        }
                    )
                    value = row["points"]
                    scored += value is not None
                    if row["finished"]:
                        msg = (
                            f"{value:.1%}"
                            if row["status"] == "ok"
                            else row.get("outcome", row["status"])
                        )
                        recent.append((row["finished"], f"{label} {g[0]}×{g[1]} {msg}"))
            table.add_row(Text(label), str(scored), *cells)
            if hall is not None:
                hall.add_row(Text(label), *extras)
        blocks.append(table)
        if hall is not None:
            blocks.append(hall)
    state = (
        "done"
        if overall.finished == overall.total
        else "running"
        if any(locked(p / "lock") for p in roots)
        else "idle"
    )
    blocks.insert(
        0,
        Text(
            f"{'+'.join(p.name for p in roots)} · {state} · {overall.finished}/{overall.total} · {overall.invalid} invalid · {overall.errors} errors · ${overall.cost:.3f}"
            + (" + ?" if overall.unknown else ""),
            style="bold",
        ),
    )
    blocks.append(
        Text(
            "* partial mean   · no score   invalid or retries exhausted = 0",
            style="dim",
        )
    )
    if recent:
        blocks.append(
            Text(
                "Latest: "
                + "  |  ".join(msg for _, msg in sorted(recent, reverse=True)[:2])
            )
        )
    return Group(*blocks)


def watch(root, names, detail, once, *, results=False, effort=None):
    console = Console()
    if results:
        if not names:
            candidates = sorted(
                root.glob("*/run.json"), key=lambda p: read(p)["created"], reverse=True
            )
            names = [
                p.parent.name for p in candidates if locked(p.parent / "lock")
            ] or [p.parent.name for p in candidates[:1]]
        if not names:
            raise ValueError("No prepared runs")
        folders = {p.parent.name: p.parent for p in CORPUS.glob("*/manifest.json")}
        folders.update({p.parent.name: p.parent for p in root.glob("*/run.json")})
        for name in names:
            if name not in folders:
                raise ValueError(f"Unknown run: {name}")

    def frame():
        if results:
            return results_frame(
                [folders[name] for name in dict.fromkeys(names)], effort, console.width
            )
        return display(root, names, detail)

    if once or not console.is_terminal:
        console.print(frame())
        return
    with Live(frame(), console=console, auto_refresh=False) as live:
        try:
            while True:
                time.sleep(3)
                live.update(frame(), refresh=True)
        except KeyboardInterrupt:
            pass
