"""OpenRouter transport and entry point for the job library."""

import argparse
import base64
import time
from datetime import UTC, datetime

import httpx

from .evaluation import score
from .frequency import grade


def now():
    return datetime.now(UTC).isoformat()


def make_payload(job, case, image_url, *, prices, detail="default"):
    image = {"url": image_url}
    if detail != "default":
        image["detail"] = detail
    content = [
        {"type": "text", "text": case["prompt"]},
        {"type": "image_url", "image_url": image},
    ]
    payload = {
        "model": job.model,
        "messages": [{"role": "user", "content": content}],
        "provider": {
            "require_parameters": True,
            "max_price": {"prompt": prices[0], "completion": prices[1]},
        },
    }
    if job.reasoning != "none":
        payload["reasoning"] = {"effort": job.reasoning}
    return payload


def request(client, case, path, payload):
    encoded = base64.b64encode(path.read_bytes()).decode()
    payload["messages"][0]["content"][1]["image_url"]["url"] = (
        "data:image/jpeg;base64," + encoded
    )
    start = time.monotonic()
    result = {"cost": None}
    try:
        response = client.post(
            "https://openrouter.ai/api/v1/chat/completions", json=payload
        )
        result.update(raw_response=response.text, http_status=response.status_code)
        if response.is_error:
            delay = response.headers.get("retry-after", "")
            if delay.isdecimal():
                result["retry_after"] = int(delay)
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
        if choice.get("finish_reason") == "error" or choice.get("error"):
            result.update(
                status="error",
                outcome="provider_error",
                parsed=False,
                error="Provider generation error",
                finish_reason="error",
                seconds=time.monotonic() - start,
            )
            return result
        text = choice["message"]["content"]
        result.update(response=text, finish_reason=choice.get("finish_reason"))
        try:
            if case["task"] == "frequency":
                result.update(grade(case["truth"], text, choice.get("finish_reason")))
            else:
                result.update(
                    score(case["task"], case["truth"], text, grid=case["grid"]),
                    status="ok",
                    parsed=True,
                )
        except (TypeError, ValueError) as e:
            result.update(
                status="invalid",
                parsed=False,
                outcome="truncated"
                if choice.get("finish_reason") == "length"
                else "malformed",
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


def main():
    from . import workspace

    parser = argparse.ArgumentParser(
        description="Plan, run and compare vision evaluation jobs"
    )
    workspace.commands(parser.add_subparsers(dest="cmd", required=True))
    return workspace.dispatch(parser, parser.parse_args())
