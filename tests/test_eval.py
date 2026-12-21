import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from PIL import Image

from word_search_bench.evaluation import Job, cases, score
from word_search_bench.runner import run
from word_search_bench.viewer import snapshot


def make_job(**options):
    data = {
        "model": "test/model",
        "tasks": ["count"],
        "grids": [[10, 12]],
        "widths": [512, 1024],
    }
    return Job.model_validate_json(json.dumps(data | options))


class EvalTests(unittest.TestCase):
    def test_validation(self):
        for invalid in (
            {"seeds": []},
            {"tasks": ["other"]},
            {"widths": [128, 128]},
            {"widths": [64]},
            {"typo": 1},
        ):
            with self.assertRaises(ValueError):
                make_job(**invalid)

    def test_paired_grid(self):
        job = make_job(tasks=["count", "frequency"], seeds=[1, 2])
        plans = list(cases(job))
        self.assertEqual(len(plans), 8)
        self.assertEqual(plans[0]["grid"], plans[1]["grid"])
        self.assertEqual(plans[0]["grid"], plans[4]["grid"])
        self.assertNotEqual(plans[0]["grid"], plans[2]["grid"])
        self.assertEqual(plans[0]["truth"], sum(plans[4]["truth"].values()))

    def test_scoring(self):
        self.assertEqual(score("count", 120, '{"count":119}')["absolute_error"], 1)
        with self.assertRaises(ValueError):
            score("count", 1, '{"count":true}')
        self.assertEqual(
            score("frequency", {"A": 2, "B": 1}, '{"frequency":{"a":2,"B":3}}')[
                "score"
            ],
            0.5,
        )
        result = score(
            "words",
            ["FORÊT", "VENT"],
            '```json\n{"words":["forêt","FORÊT","CHAT","ROSE"]}\n```',
        )
        self.assertEqual(result["score"], 0.5)
        self.assertEqual(result["precision"], 1 / 3)
        self.assertEqual(result["missed"], ["VENT"])

    @patch("word_search_bench.runner.render", return_value=Image.new("RGB", (20, 20)))
    @patch("word_search_bench.runner.httpx.Client.post")
    def test_progress_and_billing(self, post, render):
        def reply(text, finish):
            return httpx.Response(
                200,
                request=httpx.Request("POST", "https://example.org"),
                json={
                    "choices": [
                        {"message": {"content": text}, "finish_reason": finish}
                    ],
                    "usage": {"cost": 0.002},
                },
            )

        post.side_effect = [reply('{"count":120}', "stop"), reply(None, "length")]
        job = make_job()
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "out"
            self.assertEqual(run(job, cases(job), "dummy", output), 1)
            payload = post.call_args.kwargs["json"]
            self.assertFalse(any("token" in k for k in payload))
            self.assertEqual(payload["reasoning"], {"effort": job.reasoning})
            state, rows = snapshot(output)
            self.assertEqual(state["completed"], 2)
            self.assertEqual(state["cost"], 0.004)
            self.assertEqual(rows[1]["status"], "invalid")
            self.assertEqual(rows[0]["score"], 1)
            self.assertNotIn("dummy", (output / "results.jsonl").read_text())
