import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from PIL import Image

from word_search_bench.browser import summary
from word_search_bench.catalog import Catalog
from word_search_bench.retries import accounting, apply_policy, charge, transient
from word_search_bench.workspace import execute, prepare, read, trials


class RetryTests(unittest.TestCase):
    def test_classification(self):
        for code in (408, 429, 500, 502, 503, 504):
            self.assertTrue(transient({"status": "error", "http_status": code}))
        for code in (400, 401, 402, 403, 404):
            self.assertFalse(transient({"status": "error", "http_status": code}))
        self.assertTrue(transient({"status": "invalid", "finish_reason": "error"}))
        self.assertTrue(transient({"status": "error", "outcome": "transport_error"}))
        for reason in ("abstained", "truncated", "malformed_json"):
            self.assertFalse(transient({"status": "invalid", "outcome": reason}))
        self.assertFalse(transient({"status": "ok", "score": 0}))

    def test_unknown_cost_and_rate_limits(self):
        row = {"status": "error", "cost": None, "reserved": 0.5, "http_status": 502}
        self.assertEqual(charge(row), 0.5)
        self.assertEqual(charge(row | {"http_status": 429}), 0)
        self.assertTrue(accounting({"cost": 0.05, "rejections": [row]})["unknown_cost"])
        apply_policy(row)
        self.assertEqual(row["status"], "retrying")

    @patch("word_search_bench.workspace.time.sleep")
    @patch(
        "word_search_bench.workspace.render", return_value=Image.new("RGB", (64, 48))
    )
    @patch("word_search_bench.workspace.httpx.get")
    @patch("word_search_bench.runner.httpx.Client.post")
    def test_exhaustion_does_not_pause_ensemble_or_reset_on_resume(
        self, post, get, render, sleep
    ):
        catalog = Catalog.load()
        task = catalog.tasks["frequency"]
        task.grids = [(5, 6)]
        task.trials = 1
        jobs = {}
        for alias in ["flash", "luna"]:
            jobs.update(catalog.resolve(f"{alias}:medium:frequency"))
        get.return_value.json.return_value = {
            "data": [
                {
                    "id": j.model.id,
                    "architecture": {"input_modalities": ["image"]},
                    "context_length": 100000,
                }
                for j in jobs.values()
            ]
        }
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            prepare(jobs, root, "sample")
            req = httpx.Request("POST", "https://example.org")
            bad = httpx.Response(502, request=req)
            generated = httpx.Response(
                200,
                request=req,
                json={"choices": [{"finish_reason": "error"}], "usage": {"cost": 0.03}},
            )
            other = root / "luna.medium.frequency"
            truth = read(other / "000001/input.json")["truth"]
            import json

            ok = httpx.Response(
                200,
                request=req,
                json={
                    "choices": [
                        {"message": {"content": json.dumps({"frequency": truth})}}
                    ],
                    "usage": {"cost": 0.01},
                },
            )
            post.side_effect = [bad, ok, generated, bad, bad]
            execute(root, "test", 2, 1)
            execute(root, "test", 2, 1)
            self.assertEqual(post.call_count, 5)
            self.assertEqual(sleep.call_count, 3)
            self.assertEqual(summary(other).score, 1)
            failed = root / "flash.medium.frequency"
            row = read(next(trials(failed))[1])
            self.assertEqual(
                (row["attempt"], row["points"], row["outcome"]),
                (4, 0, "retry_exhausted"),
            )
            self.assertEqual(summary(failed).score, 0)
            self.assertEqual(summary(failed).cost, 0.03)
            self.assertTrue(summary(failed).unknown)
