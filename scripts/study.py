"""Read-only compatibility helpers for the original study's frozen ledger."""

import json
from pathlib import Path

ROOT = Path("runs/ensemble")
CONFIG = ROOT / "frequency.json"


def read_log():
    log = ROOT / "ledger.jsonl"
    if not log.exists():
        return []
    with log.open("rb") as stream:
        return [json.loads(line) for line in stream if line.endswith(b"\n")]


def balances(events):
    spent = {}
    for e in events:
        if e["kind"] == "start":
            if e["key"] in spent:
                spent[("prior", len(spent))] = spent[e["key"]]
            spent[e["key"]] = e["reserve"]
        elif e.get("http_status") == 429 and not e.get("cost"):
            spent[e["key"]] = 0
        elif e.get("cost") is not None:
            spent[e["key"]] = e["cost"]
    return spent
