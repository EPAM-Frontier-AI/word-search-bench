"""Sequential study stages sharing one append-only budget ledger."""

import argparse
import fcntl
import json
import os
import secrets
import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

import httpx
from dotenv import dotenv_values
from PIL import Image

from word_search_bench.evaluation import Job, cases
from word_search_bench.photo import BASELINE, render
from word_search_bench.runner import now, request

ROOT = Path("runs/ensemble")
CONFIG = Path("jobs/ensemble.json")


def plans(config, stage):
    pilot = stage == "pilot"
    task = "frequency" if pilot else stage
    grids = [[11, 12]] if pilot else config[task]
    seeds = [100] if pilot else config["seeds"]
    models = config["models"]
    base = Job(
        model=next(iter(models)),
        tasks=[task],
        grids=list(map(tuple, grids)),
        seeds=seeds,
        widths=[4096],
        cells_per_word=config.get("cells_per_word", 24),
    )
    for case in cases(
        base, word_salt=config.get("word_salt", ""), legacy_frequency=True
    ):
        for effort in config["efforts"]:
            for model, (width, *prices) in models.items():
                job = base.model_copy(
                    update={"model": model, "reasoning": effort, "widths": [width]}
                )
                key = f"{stage}-{case['rows']}x{case['cols']}-{case['seed']}-{effort}-{model}"
                yield key, job, case | {"width": width}, prices


def reservations(config):
    # Accounting only: reserve the cost of the provider's entire advertised
    # output allowance plus room for one photo. Never sent to the API.
    response = httpx.get("https://openrouter.ai/api/v1/models", timeout=30)
    response.raise_for_status()
    catalog = {entry["id"]: entry for entry in response.json()["data"]}
    amounts = {}
    for model, (_, prompt, completion) in config["models"].items():
        spec = catalog[model]
        capacity = (
            spec["top_provider"].get("max_completion_tokens") or spec["context_length"]
        )
        amounts[model] = (64000 * prompt + capacity * completion) * 1.25 / 1e6
    return amounts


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
                # Keep the reservation for any ambiguous previous attempt.
                spent[("prior", len(spent))] = spent[e["key"]]
            spent[e["key"]] = e["reserve"]
        elif e.get("http_status") == 429 and not e.get("cost"):
            spent[e["key"]] = 0
        elif e.get("cost") is not None:
            spent[e["key"]] = e["cost"]
    return spent


def send(client, job, case, path, prices):
    for attempt in range(4):
        result = request(client, job, case, path, prices=prices)
        if result.get("http_status") != 429 or result.get("cost") or attempt == 3:
            return result | {"rate_limit_retries": attempt}
        time.sleep(8 * 2**attempt)


def run(config, stage, token):
    reserves = reservations(config)
    budget = min(30, config["budget"]) - config["prior_spend"]
    ROOT.mkdir(exist_ok=True, parents=True)
    with (ROOT / "ledger.jsonl").open("a", encoding="utf8") as log:
        fcntl.flock(log, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if log.tell():
            with (ROOT / "ledger.jsonl").open("rb") as stream:
                stream.seek(-1, 2)
                if stream.read() != b"\n":
                    raise ValueError("Incomplete ledger entry; inspect before resuming")
        events = read_log()
        spent = balances(events)
        snapshot = ROOT / f"{stage}.json"
        if snapshot.exists():
            saved = json.loads(snapshot.read_text())
            if stage != "pilot" and any(
                saved[k] != config[k]
                for k in ["seeds", "models", "efforts", "prior_spend", stage]
                + (["cells_per_word"] if stage == "words" else [])
            ):
                raise ValueError("Configuration changed since launch")
            if stage == "words":
                config = config | {"word_salt": saved["word_salt"]}
        elif stage == "words":
            config = config | {"word_salt": secrets.token_hex(12)}
        tasks = list(plans(config, stage))
        if not snapshot.exists():
            snapshot.write_text(json.dumps(config, indent=2))

        def record(**data):
            log.write(json.dumps(dict(data, time=now()), ensure_ascii=False) + "\n")
            log.flush()
            os.fsync(log.fileno())

        latest = {e["key"]: e for e in events}
        limited = {
            k
            for k, e in latest.items()
            if e.get("status") == "error"
            and e.get("http_status") in (429, 500, 502, 503, 504)
        }
        queue = deque(t for t in tasks if t[0] not in spent or t[0] in limited)
        pending = {}
        page = Image.open(BASELINE).convert("RGB")
        workers = config["workers"]
        stop = False
        failures = 0
        with (
            httpx.Client(
                headers={"Authorization": "Bearer " + token},
                timeout=httpx.Timeout(120, read=None),
            ) as client,
            ThreadPoolExecutor(workers) as pool,
        ):
            while True:
                while queue and not stop and len(pending) < workers:
                    key, job, case, prices = queue[0]
                    reserve = reserves[job.model]
                    if sum(spent.values()) + reserve > budget:
                        if not pending:
                            raise SystemExit(
                                "Insufficient remaining dollars to reserve another full response"
                            )
                        break
                    queue.popleft()
                    image = f"{stage}-{case['rows']}x{case['cols']}-{case['seed']}-{case['width']}.jpg"
                    path = ROOT / image
                    if not path.exists():
                        tmp = path.with_suffix(".tmp")
                        render(
                            page, case["grid"], case["width"], "LiberationSans-Bold.ttf"
                        ).save(tmp, "JPEG", quality=93)
                        tmp.replace(path)
                    record(
                        kind="start",
                        stage=stage,
                        key=key,
                        reserve=reserve,
                        requested=job.model,
                        effort=job.reasoning,
                        image=image,
                        **case,
                    )
                    if key in spent:
                        spent[("prior", len(spent))] = spent[key]
                    spent[key] = reserve
                    pending[pool.submit(send, client, job, case, path, prices)] = key
                if not pending:
                    break
                for future in wait(pending, return_when=FIRST_COMPLETED)[0]:
                    key = pending.pop(future)
                    result = future.result()
                    record(kind="finish", stage=stage, key=key, **result)
                    if result.get("cost") is not None:
                        if result["cost"] > spent[key]:
                            stop = True
                        spent[key] = result["cost"]
                    if result["status"] == "error":
                        failures += 1
                        if failures >= 12 or result.get("http_status") in (401, 402):
                            stop = True
                    print(
                        key,
                        result["status"],
                        result.get("score"),
                        result.get("message", ""),
                        round(sum(spent.values()), 5),
                        flush=True,
                    )
        if stop:
            raise SystemExit("Stopped; inspect ledger before resuming")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["pilot", "frequency", "words"])
    p.add_argument("--env", type=Path, required=True)
    args = p.parse_args()
    settings = (
        ROOT / "pilot.json"
        if args.stage == "pilot" and (ROOT / "pilot.json").exists()
        else CONFIG
    )
    run(
        json.loads(settings.read_text()),
        args.stage,
        dotenv_values(args.env, interpolate=False)["OR_KEY"],
    )
