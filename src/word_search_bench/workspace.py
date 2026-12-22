"""Durable run directories. Only execute() performs inference."""

import fcntl
import json
import math
import os
import secrets
import shutil
import socket
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

import httpx
from dotenv import dotenv_values
from PIL import Image

from .catalog import KINDS, Catalog, Definition
from .evaluation import cases
from .photo import BASELINE, render
from .retries import (
    MAX_RETRIES,
    apply_policy,
    attempt_number,
    attempts,
    charge,
    transient,
)
from .runner import make_payload, now, request

ROOT = Path("runs/library")


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    temp.replace(path)


def directory(name):
    if not name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Expected a run name, not a path")
    return ROOT / name


def prepare(jobs, root, selector, seed=None):
    root.mkdir(parents=True, exist_ok=False)
    seed = seed if seed is not None else secrets.token_hex(12)
    page = Image.open(BASELINE).convert("RGB")
    for key, definition in jobs.items():
        folder = root / key.replace(":", ".")
        save(folder / "job.json", definition.model_dump())
        job = definition.adapter()
        for i, case in enumerate(cases(job, word_salt=f"{seed}:{key}"), 1):
            path = folder / f"{i:06}"
            path.mkdir()
            image = render(page, case["grid"], case["width"], "LiberationSans-Bold.ttf")
            image.save(path / "input.jpg", quality=93)
            save(path / "input.json", case | {"height": image.height})
            save(
                path / "request.json",
                make_payload(
                    job,
                    case,
                    "input.jpg",
                    prices=definition.model.prices,
                    detail=definition.model.detail,
                ),
            )
    # Publish only once every puzzle has been successfully generated.
    save(
        root / "run.json",
        {
            "selector": selector,
            "frequency_protocol": 2,
            "created": now(),
            "seed": seed,
            "jobs": [k.replace(":", ".") for k in jobs],
        },
    )


def trials(folder):
    definition = read(folder / "job.json")
    task = definition["task"]
    for i in range(1, len(task["grids"]) * task["trials"] + 1):
        trial = folder / f"{i:06}"
        for rep in range(1, task["repetitions"] + 1):
            yield trial, trial / f"output-{rep}.json"


def points(case, result):
    if result["status"] == "error":
        return None
    if result["status"] != "ok":
        return 0
    return result["score"]


def reservation(spec, prices, observed_input=0):
    """Reserve dollars only; never change the model's generation settings.

    A job uses one image size and prompt. Allow twice its peak measured input
    plus the provider's full output capacity. With no history, price the
    whole context, accounting for the maximum share that can be output.
    """
    context = spec["context_length"]
    output = min(
        context,
        (spec.get("top_provider") or {}).get("max_completion_tokens") or context,
    )
    input_rate, output_rate = prices
    prompt = min(context, 2 * observed_input) if observed_input else context
    # Maximize spend under both the total-context and individual limits.
    if output_rate >= input_rate:
        prompt = min(prompt, context - output)
    else:
        output = min(output, context - prompt)
    return (prompt * input_rate + output * output_rate) * 1.25 / 1e6


def keepalive_options():
    """Probe idle TCP connections, without setting a generation deadline."""
    options = [(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)]
    for name, value in [
        ("TCP_KEEPIDLE", 60),
        ("TCP_KEEPINTVL", 20),
        ("TCP_KEEPCNT", 5),
    ]:
        if hasattr(socket, name):
            options.append((socket.IPPROTO_TCP, getattr(socket, name), value))
    return options


def execute(root, token, budget, workers, only_model=None, only_task=None):
    if not math.isfinite(budget) or budget <= 0 or workers < 1:
        raise ValueError("Positive budget and worker count required")
    manifest = read(root / "run.json")
    if manifest.get("imported"):
        raise ValueError("Imported study snapshots are read only")
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        budget_file = root / "budget.json"
        if budget_file.exists() and read(budget_file)["usd"] != budget:
            raise ValueError("Resume with the original run budget")
        save(budget_file, {"usd": budget})
        jobs = {
            k: Definition.model_validate_json((root / k / "job.json").read_text())
            for k in manifest["jobs"]
        }
        todo = []
        spent = 0.0
        peak_input = dict.fromkeys(jobs, 0)
        for key in jobs:
            for path, out in trials(root / key):
                if not out.exists():
                    todo.append((0, key, path, out))
                    continue
                row = read(out)
                if row["status"] == "pending":
                    raise ValueError(
                        f"Unresolved request: {out}; reconcile before resuming"
                    )
                for attempt in attempts(row):
                    spent += charge(attempt)
                    peak_input[key] = max(
                        peak_input[key],
                        (attempt.get("usage") or {}).get("prompt_tokens") or 0,
                    )
                if transient(row):
                    if attempt_number(row) > MAX_RETRIES:
                        apply_policy(row)
                        save(out, row)
                    else:
                        todo.append((row.get("retry_at", 0), key, path, out))
        # Filter only after accounting for every job in the shared run budget.
        if only_model is not None:
            if only_model not in {job.model.id for job in jobs.values()}:
                raise ValueError(f"No such model in this run: {only_model}")
            todo = [item for item in todo if jobs[item[1]].model.id == only_model]
        if only_task is not None:
            if only_task not in {job.task.type for job in jobs.values()}:
                raise ValueError(f"No such task in this run: {only_task}")
            todo = [item for item in todo if jobs[item[1]].task.type == only_task]
        if not todo:
            return
        # Interleave jobs instead of sending every worker to one provider.
        todo.sort(key=lambda t: (t[2].name, t[3].name))
        response = httpx.get("https://openrouter.ai/api/v1/models", timeout=30)
        response.raise_for_status()
        specs = {m["id"]: m for m in response.json()["data"]}
        amounts = {}
        for key in {item[1] for item in todo}:
            m = jobs[key].model
            if m.id not in specs:
                raise ValueError(f"Unknown model: {m.id}")
            spec = specs[m.id]
            if "image" not in spec["architecture"]["input_modalities"]:
                raise ValueError(f"No image input: {m.id}")
            # USD reservation only. No generation limits are sent to the provider.
            amounts[key] = reservation(spec, m.prices, peak_input[key])

        def submit(key, path, out, reserved):
            case = read(path / "input.json")
            payload = read(path / "request.json")
            if payload != make_payload(
                jobs[key].adapter(),
                case,
                "input.jpg",
                prices=jobs[key].model.prices,
                detail=jobs[key].model.detail,
            ):
                raise ValueError(f"Modified request: {path}")
            start = {
                "started": now(),
                "reserved": reserved,
                "attempt": 1,
                "rejections": [],
            }
            if out.exists():
                prior = read(out)
                start["attempt"] = attempt_number(prior) + 1
                start["rejections"] = prior.pop("rejections", []) + [prior]
            save(out, start | {"status": "pending"})
            result = start | request(client, case, path / "input.jpg", payload)
            result.update(finished=now(), points=points(case, result))
            apply_policy(result)
            save(out, result)
            return result

        pending = {}
        total = len(todo)
        finished = 0
        stop = False
        with (
            httpx.Client(
                headers={"Authorization": f"Bearer {token}"},
                timeout=httpx.Timeout(120, read=None),
                transport=httpx.HTTPTransport(socket_options=keepalive_options()),
            ) as client,
            ThreadPoolExecutor(workers) as pool,
        ):
            while pending or (todo and not stop):
                # Retries wait in the queue, never in a worker. Skip expensive
                # reservations that don't currently fit instead of blocking peers.
                wake = None
                while todo and len(pending) < workers and not stop:
                    available = (
                        budget
                        - spent
                        - sum(reserve for _, _, _, reserve in pending.values())
                    )
                    feasible = [
                        (ready, i)
                        for i, (ready, k, _, _) in enumerate(todo)
                        if amounts[k] <= available
                    ]
                    if not feasible:
                        if not pending:
                            raise ValueError(
                                "Budget guard: cannot reserve another request"
                            )
                        break
                    now_s = time.time()
                    index = next((i for ready, i in feasible if ready <= now_s), None)
                    if index is None:
                        ready, index = min(feasible)
                        wake = ready - now_s
                        if pending:
                            break
                        time.sleep(wake)
                    _, key, path, out = todo.pop(index)
                    reserved = amounts[key]
                    pending[pool.submit(submit, key, path, out, reserved)] = (
                        key,
                        path,
                        out,
                        reserved,
                    )
                    wake = None
                if not pending:
                    break
                for future in wait(pending, timeout=wake, return_when=FIRST_COMPLETED)[
                    0
                ]:
                    key, path, out, reserved = pending.pop(future)
                    result = future.result()
                    spent += charge(result)
                    # Only change estimates for future work, never outstanding calls.
                    observed = (result.get("usage") or {}).get("prompt_tokens") or 0
                    if observed > peak_input[key]:
                        peak_input[key] = observed
                        profile = jobs[key].model
                        amounts[key] = reservation(
                            specs[profile.id], profile.prices, observed
                        )
                    if result["status"] == "retrying":
                        todo.insert(0, (result["retry_at"], key, path, out))
                    else:
                        finished += 1
                    permanent = (
                        result["status"] == "error"
                        and result.get("outcome") != "retry_exhausted"
                    )
                    stop |= (
                        permanent
                        or charge(result) > reserved
                        or (
                            result["status"] in ("ok", "invalid")
                            and result.get("cost") is None
                        )
                    )
                    print(
                        f"{finished}/{total} {key} {result['status']} attempt={result['attempt']} ${spent:.5f}",
                        flush=True,
                    )
        if stop:
            raise ValueError(
                "Paused on API or billing issue. Inspect outputs before resuming."
            )


def import_study(source, stage, root):
    # Never write into the live study. Preserve historical attempts separately.
    config = read(source / f"{stage}.json")
    latest = {}
    attempts = {}
    with (source / "ledger.jsonl").open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                continue
            entry = json.loads(line)
            if entry["stage"] != stage:
                continue
            key = entry["key"]
            attempts.setdefault(key, []).append(entry)
            if entry["kind"] == "start":
                latest[key] = (entry, None)
            else:
                latest[key] = (latest[key][0], entry)
    root.mkdir(parents=True, exist_ok=False)
    folders = {}
    images = {}
    stage_name = {v: k for k, v in KINDS.items()}[stage]
    for model, (width, ip, op) in config["models"].items():
        for effort in config["efforts"]:
            name = f"{model.replace('/', '-')}.{effort}.{stage_name}"
            folders[model, effort] = name
            save(
                root / name / "job.json",
                {
                    "model": {
                        "id": model,
                        "width": width,
                        "input_usd_per_million": ip,
                        "output_usd_per_million": op,
                    },
                    "effort": effort,
                    "task": {
                        "type": stage_name,
                        "grids": config[stage],
                        "language": "en",
                        "trials": len(config["seeds"]),
                        "repetitions": 1,
                    },
                },
            )
    for key, (case, result) in latest.items():
        i = (
            config[stage].index([case["rows"], case["cols"]]) * len(config["seeds"])
            + config["seeds"].index(case["seed"])
            + 1
        )
        path = root / folders[case["requested"], case["effort"]] / f"{i:06}"
        save(path / "input.json", case)
        save(path / "events.json", attempts[key])
        # Keep a self-contained snapshot without copying each shared JPEG per model.
        target = path / "input.jpg"
        if case["image"] in images:
            target.hardlink_to(images[case["image"]])
        else:
            shutil.copyfile(source / case["image"], target)
            images[case["image"]] = target
        if result:
            save(path / "output-1.json", result | {"points": points(case, result)})
    save(
        root / "run.json",
        {
            "selector": stage_name,
            "created": now(),
            "imported": True,
            "jobs": list(folders.values()),
            "original": config,
        },
    )


def commands(subs):
    p = subs.add_parser(
        "publish",
        help="Export finished runs to results/v1 for Git, without raw API data",
    )
    p.add_argument("runs", nargs="+")
    p = subs.add_parser("leaderboard", help="Aggregate published runs, no API calls")
    p.add_argument("runs", nargs="*")
    p.add_argument("--effort", choices=["none", "low", "medium", "high"])
    for cmd, description in [
        ("plan", "expand a job or ensemble offline"),
        ("prepare", "generate all trial inputs offline"),
    ]:
        p = subs.add_parser(cmd, help=description)
        p.add_argument("selector", help="ensemble name or model:effort:task")
        p.add_argument(
            "--catalog",
            type=Path,
            default=Path("jobs"),
            help="Directory with models.json, tasks.json and ensembles.json",
        )
        if cmd == "prepare":
            p.add_argument("run")
            p.add_argument("--seed")
    p = subs.add_parser(
        "watch", help="Monitor all runs or selected run names (read only)"
    )
    p.add_argument("runs", nargs="*")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--jobs", action="store_true", help="Include per-job progress")
    mode.add_argument(
        "--results",
        action="store_true",
        help="Live per-grid heatmap and latest trial scores",
    )
    p.add_argument(
        "--effort",
        choices=["none", "low", "medium", "high"],
        help="Filter the results heatmap",
    )
    p.add_argument("--once", action="store_true", help="Print a single snapshot")
    p = subs.add_parser("execute", help="run or resume a prepared selection (paid)")
    p.add_argument("run")
    p.add_argument(
        "--budget",
        required=True,
        type=float,
        help="USD for this run, not a shared account cap",
    )
    p.add_argument("--workers", type=int, default=1)
    p.add_argument(
        "--only-model",
        help="Dispatch only this model ID; count all jobs against the run budget",
    )
    p.add_argument(
        "--only-task", help="Dispatch only this task type; keep shared accounting"
    )
    p.add_argument("--env", type=Path)
    p = subs.add_parser(
        "browse", help="navigate runs, compare leaderboards and inspect trials"
    )
    p.add_argument(
        "run", nargs="*", help="Compare one or more runs by task configuration"
    )
    p.add_argument("--plain", action="store_true")
    p = subs.add_parser(
        "import-study", help="snapshot an existing ensemble ledger without inference"
    )
    p.add_argument("run")
    p.add_argument("--stage", choices=["frequency", "words"], default="frequency")
    p.add_argument("--source", type=Path, default=Path("runs/ensemble"))


def dispatch(parser, args):
    try:
        if args.cmd == "publish":
            from .corpus import publish

            for name in args.runs:
                print(publish(directory(name)))
            return
        if args.cmd == "leaderboard":
            from rich.console import Console

            from .corpus import CORPUS, leaderboard

            roots = [CORPUS / directory(name).name for name in args.runs] or sorted(
                p.parent for p in CORPUS.glob("*/manifest.json")
            )
            Console().print(leaderboard(roots, args.effort))
            return
        if args.cmd == "watch":
            from .progress import watch

            if args.effort and not args.results:
                parser.error("--effort requires --results")
            return watch(
                ROOT,
                args.runs,
                args.jobs,
                args.once,
                results=args.results,
                effort=args.effort,
            )
        if args.cmd == "browse":
            from .browser import browse

            return browse(ROOT, args.run, args.plain)
        if args.cmd == "execute":
            token = (
                dotenv_values(args.env, interpolate=False).get("OR_KEY")
                if args.env
                else os.getenv("OR_KEY")
            )
            if not token:
                parser.error("Set OR_KEY or --env")
            return execute(
                directory(args.run),
                token,
                args.budget,
                args.workers,
                args.only_model,
                args.only_task,
            )
        if args.cmd == "import-study":
            return import_study(args.source, args.stage, directory(args.run))
        jobs = Catalog.load(args.catalog).resolve(args.selector)
        total = 0
        for key, j in jobs.items():
            count = j.adapter().total * j.task.repetitions
            print(f"{key}: {j.task.type}, {count} requests")
            total += count
        print(f"{len(jobs)} jobs, {total} requests. No inference submitted.")
        if args.cmd == "prepare":
            prepare(jobs, directory(args.run), args.selector, args.seed)
    except (ValueError, OSError, httpx.HTTPError) as exc:
        parser.error(str(exc))
