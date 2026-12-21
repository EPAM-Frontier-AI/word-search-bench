"""Wait for a running stage, then fill transient gaps and save a report."""

import argparse
import fcntl
import json
import time

from dotenv import dotenv_values
from rich.console import Console

from scripts.report import combine, view
from scripts.select_grids import select
from scripts.study import CONFIG, ROOT, read_log, run


def finish(stage, env):
    config = json.loads(CONFIG.read_text())
    if stage == "words" and not config["words"]:
        raise ValueError("Approve the selection in jobs/ensemble.json first")
    # This command can be started while study.py still holds the ledger.
    with (ROOT / "ledger.jsonl").open("rb") as ledger:
        fcntl.flock(ledger, fcntl.LOCK_SH)
    total = (
        len(config["models"])
        * len(config["efforts"])
        * len(config["seeds"])
        * len(config[stage])
    )
    for attempt in range(4):
        events = read_log()
        rows = [r for r in combine(events) if r["stage"] == stage]
        done = sum(r.get("status") in ("ok", "invalid") for r in rows)
        print(f"{stage}: {done}/{total} scored", flush=True)
        if done == total:
            break
        if attempt == 3 or any(
            r["kind"] == "start"
            or (
                r.get("status") == "error"
                and r.get("http_status") not in (429, 500, 502, 503, 504)
            )
            for r in rows
        ):
            raise SystemExit(
                "Review unresolved requests manually; no further requests sent"
            )
        time.sleep(30 * (attempt + 1))
        run(config, stage, dotenv_values(env, interpolate=False)["OR_KEY"])
    with (ROOT / f"{stage}-report.txt").open("w", encoding="utf8") as stream:
        Console(file=stream, width=130).print(
            view(config, events, config["efforts"], True)
        )
    if stage == "frequency":
        decision = select(config, rows)
        (ROOT / "selection.json").write_text(json.dumps(decision, indent=2) + "\n")
        print("Recommended C grids:", decision["words"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["frequency", "words"])
    parser.add_argument("--env", required=True)
    args = parser.parse_args()
    finish(args.stage, args.env)
