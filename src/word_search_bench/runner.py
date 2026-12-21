import argparse
import base64
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from dotenv import dotenv_values
from PIL import Image

from .evaluation import Job, cases, score
from .frequency import grade
from .photo import BASELINE, ORIGINAL, erase, render


def now():
    return datetime.now(UTC).isoformat()


def make_payload(job, case, image_url, *, prices=None, detail=None):
    content = [
        {"type": "text", "text": case["prompt"]},
        {
            "type": "image_url",
            "image_url": {"url": image_url},
        },
    ]
    payload = {
        "model": job.model,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0,
        "reasoning": {"effort": job.reasoning},
    }
    if prices:
        payload.pop("temperature")
        payload["provider"] = {
            "require_parameters": True,
            "max_price": {"prompt": prices[0], "completion": prices[1]},
        }
        if detail is None and job.model.startswith("openai/"):
            detail = "original"
    if detail and detail != "default":
        content[1]["image_url"]["detail"] = detail
    return payload


def request(client, job, case, path, *, prices=None, saved_payload=None):
    encoded = base64.b64encode(path.read_bytes()).decode()
    url = "data:image/jpeg;base64," + encoded
    payload = saved_payload or make_payload(job, case, url, prices=prices)
    if saved_payload:
        payload["messages"][0]["content"][1]["image_url"]["url"] = url
    start = time.monotonic()
    result = {"cost": None}
    try:
        response = client.post(
            "https://openrouter.ai/api/v1/chat/completions", json=payload
        )
        if saved_payload:
            result["raw_response"] = response.text
            result["http_status"] = response.status_code
        if response.is_error:
            result["http_status"] = response.status_code
            delay = response.headers.get("retry-after", "")
            if response.status_code == 429 and delay.isdecimal():
                result["retry_after"] = int(delay)
            result["message"] = str(
                response.json().get("error", {}).get("message", "")
            )[:240]
        response.raise_for_status()
        data = response.json()
        usage = data.get("usage") or {}
        result.update(
            request_id=data.get("id"),
            provider=data.get("provider"),
            model=data.get("model"),
            usage=usage,
            cost=usage.get("cost"),
        )
        choice = data["choices"][0]
        text = choice["message"]["content"]
        result.update(response=text, finish_reason=choice.get("finish_reason"))
        try:
            if case["task"] == "frequency":
                result.update(grade(case["truth"], text, choice.get("finish_reason")))
            else:
                result.update(score(case["task"], case["truth"], text), status="ok")
        except (TypeError, ValueError) as e:
            result.update(
                status="invalid",
                score=0,
                error="Token limit reached"
                if choice.get("finish_reason") == "length"
                else str(e),
            )
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
        result.update(
            status="error", error=str(e), outcome="transport_error", parsed=False
        )
    result["seconds"] = time.monotonic() - start
    return result


def run(job, plans, key, output):
    output.mkdir(parents=True, exist_ok=False)
    print(output, flush=True)
    (output / "job.json").write_text(job.model_dump_json(indent=2))
    start = time.monotonic()
    state = {
        "started": now(),
        "total": job.total,
        "completed": 0,
        "cost": 0,
        "unknown_costs": 0,
        "errors": 0,
    }

    def progress(status):
        state.update(status=status, updated=now(), elapsed=time.monotonic() - start)
        tmp = output / "progress.tmp"
        tmp.write_text(json.dumps(state, indent=2))
        tmp.replace(output / "progress.json")

    progress("running")
    try:
        page = (
            Image.open(BASELINE).convert("RGB")
            if BASELINE.exists()
            else erase(ORIGINAL)
        )
        with (
            httpx.Client(
                headers={"Authorization": f"Bearer {key}"},
                timeout=httpx.Timeout(120, read=None),
            ) as client,
            (output / "results.jsonl").open("w", encoding="utf8") as log,
        ):
            for i, case in enumerate(plans, 1):
                path = output / f"{i:04}.jpg"
                image = render(
                    page, case["grid"], case["width"], "LiberationSans-Bold.ttf"
                )
                image.save(path, quality=93)
                result = request(client, job, case, path)
                record = dict(
                    case,
                    **result,
                    index=i,
                    image=path.name,
                    height=image.height,
                    finished=now(),
                )
                log.write(json.dumps(record, ensure_ascii=False) + "\n")
                log.flush()
                state["completed"] = i
                state["cost"] += result["cost"] or 0
                state["unknown_costs"] += result["cost"] is None
                state["errors"] += result["status"] != "ok"
                progress("running")
                print(
                    f"{i}/{job.total} {case['task']} {case['rows']}x{case['cols']} @{case['width']} {result['status']} score={result.get('score')} {result['seconds']:.1f}s known=${state['cost']:.6f} {result.get('error', '')}",
                    flush=True,
                )
                if result["status"] == "error":
                    raise ValueError(
                        "Provider failure; stopping to avoid repeated requests"
                    )
        progress("completed")
    except BaseException:
        progress("interrupted")
        raise
    return state["errors"]


def main():
    from . import workspace

    parser = argparse.ArgumentParser(
        description="Plan, run and compare vision evaluation jobs"
    )
    subs = parser.add_subparsers(dest="cmd", required=True)
    workspace.commands(subs)
    for cmd in ("validate", "run"):
        p = subs.add_parser(cmd)
        p.add_argument("job", type=Path)
        if cmd == "run":
            p.add_argument("--env", type=Path)
            p.add_argument("--output", type=Path)
    view = subs.add_parser("view")
    view.add_argument("path", type=Path)
    view.add_argument("--watch", action="store_true")
    view.add_argument("--case", type=int)
    try:
        args = parser.parse_args()
        if args.cmd not in {"view", "validate", "run"}:
            return workspace.dispatch(parser, args)
        if args.cmd == "view":
            from .viewer import show

            return show(args.path, args.watch, args.case)
        job = Job.model_validate_json(args.job.read_text())
        plans = list(cases(job))
        print(f"{job.total} cases for {job.model}", flush=True)
        if args.cmd == "validate":
            return
        key = (
            dotenv_values(args.env, interpolate=False).get("OR_KEY")
            if args.env
            else os.getenv("OR_KEY")
        )
        if not key:
            parser.error("Set OR_KEY or supply --env FILE")
        output = args.output or Path("runs") / datetime.now(UTC).strftime(
            "%Y%m%dT%H%M%SZ"
        )
        return int(bool(run(job, plans, key, output)))
    except (ValueError, OSError) as e:
        parser.error(str(e))
