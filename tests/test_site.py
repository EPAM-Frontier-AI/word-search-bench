import json
import unittest
from pathlib import Path

from scripts.site import CORPUS, board, build


class SiteTests(unittest.TestCase):
    def test_published_snapshot(self):
        data = build(sorted(p.parent for p in CORPUS.glob("*/manifest.json")))
        stored = Path("docs/data.js").read_text(encoding="utf8")
        self.assertEqual(
            json.loads(stored.removeprefix("const boards = ").removesuffix(";\n")),
            json.loads(json.dumps(data)),
        )
        self.assertNotIn("raw_response", stored)
        self.assertNotIn("predicted", stored)

    def test_metrics_and_missing_grid(self):
        rows = [
            {
                "grid": ["A"],
                "points": 1,
                "usd": 0.5,
                "status": "ok",
                "hallucinated": ["FOO"],
            },
            {"grid": ["B"], "points": 0, "usd": None, "status": "invalid"},
        ]
        models = {("test", "high", 100, "original"): {(1, 1): rows}}
        full = board(models, [(1, 1)], True)["rows"][0]
        self.assertEqual(full["score"], 0.5)
        self.assertEqual(full["hall"], 1)
        self.assertEqual(full["bad"], 1)
        self.assertEqual(full["answeredScore"], 1)
        self.assertIsNone(full["cost"])
        self.assertEqual(full["reportedCost"], 0.5)
        self.assertEqual(full["unknownBills"], 1)
        self.assertEqual(full["unresolved"], 0)
        partial = board(models, [(1, 1), (1, 2)], True)["rows"][0]
        self.assertEqual(partial["cells"], [0.5, None])
        self.assertIsNone(partial["score"])
        self.assertIsNone(partial["answeredScore"])
        rows[1].update(points=None, status="error", usd=0.1, unknown_cost=True)
        failed = board(models, [(1, 1)], True)["rows"][0]
        self.assertIsNone(failed["score"])
        self.assertEqual(failed["unresolved"], 1)
        self.assertEqual(failed["unknownBills"], 1)
        self.assertAlmostEqual(failed["reportedCost"], 0.6)
