import json
import unittest
from pathlib import Path

from PIL import Image

from scripts.grid_samples import DEST, RUNS
from scripts.refresh import validate
from scripts.site import CORPUS, billing_gap, board, build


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

    def test_refresh_rejects_incomplete_or_duplicated_profiles(self):
        tasks = json.loads(Path("jobs/tasks.json").read_text())
        data = json.loads(
            Path("docs/data.js").read_text().split("=", 1)[1].strip().rstrip(";")
        )
        row = data["en"]["search"]["rows"][0]
        for n in [60, 140]:
            row["n"] = n
            with self.assertRaisesRegex(ValueError, "expected 70"):
                validate(data, tasks)
        data["en"]["search"]["grids"].pop()
        with self.assertRaisesRegex(ValueError, "grid coverage"):
            validate(data, tasks)

    def test_billing_gap(self):
        partial = {"usd": 99, "unknown_cost": True}
        panels = {1: [partial, {"usd": None}, {"usd": 0}, {"usd": 22, "attempt": 2}]}
        self.assertIsNone(billing_gap(panels))
        panels[2] = [{"usd": 8}]
        self.assertEqual(billing_gap(panels), 16)
        panels[1].extend([{"usd": 1}, {"usd": 3}, {"usd": 15}])
        self.assertEqual(billing_gap(panels), 6)

    def test_gallery_matches_boards(self):
        sizes = json.loads(
            (DEST / "sizes.js").read_text().split("=", 1)[1].strip().rstrip(";")
        )
        data = json.loads(
            Path("docs/data.js")
            .read_text()
            .removeprefix("const boards = ")
            .removesuffix(";\n")
        )
        for task, grids in sizes.items():
            self.assertEqual(
                [f"{h}×{w}" for h, w, _ in grids], data["en"][task]["grids"]
            )
            for lang in RUNS:
                for h, w, targets in grids:
                    self.assertEqual(bool(targets), task == "search")
                    with Image.open(DEST / lang / f"{task}-{h}x{w}.jpg") as image:
                        self.assertEqual(image.size, (1536, 1152))
                        image.verify()

    def test_hallucination_rate(self):
        from word_search_bench.corpus import hallucination_rate

        def reply(words, absent):
            return {
                "status": "ok",
                "points": 0,
                "predicted": words,
                "hallucinated": absent,
            }

        grids = [(1, 1), (2, 2)]
        panels = {
            grids[0]: [
                reply(["STONE", "TONE", "STAR", "STAR"], ["STAR"]),
                reply(["STONE"], []),
                reply([], []),
                {"status": "invalid", "points": 0},
            ],
            grids[1]: [reply(["STAR"], ["STAR"])],
        }
        self.assertEqual(hallucination_rate(panels, grids), (1 / 4 + 1) / 2)
        panels[grids[1]] = [reply([], [])]
        self.assertIsNone(hallucination_rate(panels, grids))

    def test_metrics_and_missing_grid(self):
        rows = [
            {
                "grid": ["A"],
                "points": 1,
                "usd": 0.5,
                "status": "ok",
                "predicted": ["A", "FOO"],
                "hallucinated": ["FOO"],
            },
            {"grid": ["B"], "points": 0, "usd": None, "status": "invalid"},
        ]
        models = {("test", "high", 100, "original"): {(1, 1): rows}}
        full = board(models, [(1, 1)], True)["rows"][0]
        self.assertEqual(full["score"], 0.5)
        self.assertEqual(full["hall"], 1)
        self.assertEqual(full["hallRate"], 0.5)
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
