"""Read-only progress across run directories and the original study ledger."""

import fcntl
import json
import time
from dataclasses import dataclass

from rich.console import Console, Group
from rich.live import Live
from rich.table import Table
from rich.text import Text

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
        if status == "pending":
            self.pending += 1
        elif status == "ok":
            self.ok += 1
        elif status == "invalid":
            self.invalid += 1
        else:
            self.errors += 1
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
        for _, out in trials(folder):
            if out.is_file():
                p.add(read(out))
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


def watch(root, names, detail, once):
    console = Console()

    def frame():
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
