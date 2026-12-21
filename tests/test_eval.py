import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from word_search_bench.evaluation import Job, cases, score
from word_search_bench.progress import heat_cell, library, study
from word_search_bench.workspace import save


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
        plans = list(cases(make_job(tasks=["count", "frequency"], seeds=[1, 2])))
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
        self.assertEqual(result["hallucinated"], ["CHAT", "ROSE"])
        self.assertEqual(result["missed"], ["VENT"])

    def test_rolling_scores(self):
        self.assertEqual(heat_cell({}, 4).plain, "·")
        self.assertEqual(heat_cell({"first": [0]}, 4).plain, "0*")
        self.assertEqual(heat_cell({"first": [1, 1], "second": [0]}, 4).plain, "50*")
        self.assertEqual(heat_cell({"first": [1, 1], "second": [0, 1]}, 4).plain, "75")

    def test_progress_and_billing(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            save(root / "run.json", {"jobs": ["example"]})
            save(
                root / "example/job.json",
                {"task": {"grids": [[10, 12]], "trials": 2, "repetitions": 2}},
            )
            for i, status in enumerate(("ok", "invalid", "pending"), 1):
                save(
                    root
                    / "example"
                    / f"{(i + 1) // 2:06}"
                    / f"output-{1 + (i - 1) % 2}.json",
                    {"status": status, "cost": 0.002 if i < 3 else None},
                )
            jobs, active = library(root)
            p = jobs["example"]
            self.assertFalse(active)
            self.assertEqual((p.total, p.finished, p.pending, p.invalid), (4, 2, 1, 1))
            self.assertEqual(p.cost, 0.004)

    def test_legacy_retries_count_only_once(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            save(
                root / "frequency.json",
                {
                    "models": ["org/test"],
                    "efforts": ["medium"],
                    "frequency": [[5, 6]],
                    "seeds": [42],
                },
            )
            start = {
                "key": "1",
                "kind": "start",
                "stage": "frequency",
                "requested": "org/test",
                "effort": "medium",
            }
            finish = {"key": "1", "kind": "finish", "status": "ok", "cost": 0.02}
            events = [start, finish | {"status": "error", "cost": 0.01}, start, finish]
            (root / "ledger.jsonl").write_text(
                "".join(json.dumps(e) + "\n" for e in events) + '{"key":'
            )
            jobs, _ = study(root)
            p = jobs["test.medium.frequency"]
            self.assertEqual((p.finished, p.errors, p.pending), (1, 0, 0))
            self.assertAlmostEqual(p.cost, 0.03)
