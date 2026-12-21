"""Retry policy and accounting for one logical trial, across process restarts."""

import secrets
import time

MAX_RETRIES = 3


def transient(row):
    if row.get("outcome") == "retry_exhausted":
        return False
    if row.get("finish_reason") == "error" or row.get("outcome") == "provider_error":
        return True
    if row["status"] not in ("error", "retrying"):
        return False
    code = row.get("http_status")
    return (
        code in (408, 425, 429)
        or (code is not None and 500 <= code < 600)
        or (code in (None, 200) and row.get("outcome") == "transport_error")
    )


def attempt_number(row):
    # Older runs stored only a list of unbilled 429 rejections. Count those
    # against a continuing 429, not against a later generation failure.
    return row.get(
        "attempt",
        1 + (len(row.get("rejections", [])) if row.get("http_status") == 429 else 0),
    )


def apply_policy(row):
    if not transient(row):
        return
    attempt = attempt_number(row)
    if attempt > MAX_RETRIES:
        row.update(status="error", outcome="retry_exhausted", points=0, score=0)
        return
    delay = max(10 * 2 ** (attempt - 1), row.get("retry_after", 0)) + secrets.randbelow(
        6
    )
    row.update(status="retrying", points=None, retry_at=time.time() + delay)


def charge(row):
    """Unknown charges retain their USD reservation, except rejected 429s."""
    if row.get("cost") is not None:
        return row["cost"]
    if row.get("http_status") == 429:
        return 0
    return row["reserved"]


def attempts(row):
    yield from row.get("rejections", [])
    yield row


def accounting(row):
    """Roll up reported spend/usage for display without changing saved attempts."""
    if not row.get("rejections"):
        return row
    records = list(attempts(row))
    cost = sum(r.get("cost") or 0 for r in records)
    unknown = any(
        r.get("cost") is None
        and r.get("http_status") != 429
        and r["status"] != "pending"
        for r in records
    )
    tokens = sum((r.get("usage") or {}).get("total_tokens", 0) for r in records)
    return row | {
        "cost": cost,
        "unknown_cost": unknown,
        "seconds": sum(r.get("seconds", 0) for r in records),
        "usage": (row.get("usage") or {}) | {"total_tokens": tokens},
    }
