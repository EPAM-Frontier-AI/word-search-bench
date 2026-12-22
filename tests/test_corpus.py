import json
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from word_search_bench.catalog import Catalog
from word_search_bench.corpus import estimate, merge, publish
from word_search_bench.evaluation import cases, score
from word_search_bench.puzzles import place
from word_search_bench.workspace import save


class CorpusTests(unittest.TestCase):
    def test_legacy_provider_failure_keeps_usage_and_scores_zero(self):
        from word_search_bench.browser import score_terminal_failure

        row = {
            "status": "error",
            "outcome": "provider_error",
            "points": None,
            "usd": 0.12,
            "tokens": 9098,
        }
        self.assertEqual(score_terminal_failure(row), row | {"points": 0})
        self.assertIsNone(row["points"])
        for status in ("pending", "retrying", "queued"):
            self.assertIsNone(
                score_terminal_failure(row | {"status": status})["points"]
            )

    def test_filtered_response_is_not_a_json_error(self):
        from word_search_bench.browser import load_result

        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "output-1.json"
            save(
                p,
                {
                    "status": "invalid",
                    "outcome": "malformed",
                    "points": 0,
                    "finish_reason": "content_filter",
                },
            )
            self.assertEqual(load_result(p)["outcome"], "content_filter")
            self.assertEqual(load_result(p)["points"], 0)
            self.assertEqual(json.loads(p.read_text())["outcome"], "malformed")

    def test_search_plan(self):
        jobs = Catalog.load().resolve("word-search")
        self.assertEqual(len(jobs), 14)
        job = next(iter(jobs.values())).adapter()
        self.assertEqual((job.grids[0], job.grids[-1]), ((18, 12), (40, 45)))
        self.assertEqual(job.total, 60)
        with patch(
            "word_search_bench.evaluation.generate",
            return_value=(["TREE"], {}, ["TREE"]),
        ) as gen:
            prompt = next(cases(job))["prompt"]
            self.assertTrue(gen.call_args.kwargs["forward_only"])
            self.assertNotRegex(
                prompt.lower(), r"\d|length|letter|tree|diagonal|backward"
            )
        import random

        for seed in range(10):
            _, answers = place(
                10,
                10,
                ["TREE", "RIVER", "WIND"],
                random.Random(seed),
                lambda *_: True,
                forward_only=True,
            )
            for (r, c), (y, x) in answers.values():
                self.assertTrue((r == y and x > c) or (c == x and y > r))

    def test_single_json_answer_with_commentary(self):
        response = (
            'Some commentary.\n```json\n{"words":["TREE","hard-up"]}\n```\nNot certain.'
        )
        result = score("words", ["TREE"], response, grid=["TREE"])
        self.assertEqual(result["parse_method"], "embedded")
        self.assertEqual(result["score"], 1)
        self.assertEqual(result["hallucinated"], ["HARD-UP"])
        for suffix in (' {"words":[]}', ' ["ANOTHER"]'):
            with self.assertRaises(ValueError):
                score("words", ["TREE"], response + suffix)
        for item in ("not a word", "-tree", "tree--fish", ""):
            with self.assertRaises(ValueError):
                score("words", ["TREE"], json.dumps({"words": [item]}))

    def test_word_matching(self):
        result = score(
            "words",
            ["TREE", "WIND"],
            '{"words":["tree","TREE","REE","EERT","CLOUD"]}',
            grid=["TREE", "WIND"],
        )
        self.assertEqual(result["score"], 0.5)
        self.assertEqual(result["found"], ["TREE"])
        self.assertEqual(result["incidental"], ["REE"])
        self.assertEqual(result["hallucinated"], ["CLOUD", "EERT"])
        with self.assertRaises(ValueError):
            score("words", ["TREE"], '{"words":["TREE"],"words":[]}')
        with self.assertRaises(ValueError):
            score("words", ["TREE"], '{"error":"no"}')
        self.assertEqual(score("words", ["TREE"], '{"words":[]}')["score"], 0)

    def test_export_union_and_protocol_separation(self):
        with TemporaryDirectory() as temp:
            base = Path(temp)
            exports = []
            for i in (1, 2, 3):
                root = base / f"run-{i}"
                save(root / "run.json", {"created": "today", "jobs": ["job"]})
                save(
                    root / "job/job.json",
                    {
                        "task": {
                            "type": "letter_frequency",
                            "language": "en",
                            "grids": [[1, i]],
                            "trials": 1,
                            "repetitions": 1,
                        },
                        "effort": "medium",
                        "model": {"id": "org/name", "width": 600},
                    },
                )
                case = {
                    "prompt": "same" if i != 3 else "changed",
                    "seed": 1,
                    "rows": 1,
                    "cols": i,
                    "grid": ["A" * i],
                    "truth": {"A": i},
                }
                save(root / "job/000001/input.json", case)
                with self.assertRaises(ValueError):
                    publish(root, base / "published")
                save(
                    root / "job/000001/output-1.json",
                    {
                        "points": 1,
                        "status": "ok",
                        "parsed": True,
                        "cost": 0,
                        "raw_response": "private",
                        "request_id": "private",
                    },
                )
                dest = publish(root, base / "published")
                exports.append(dest)
                self.assertNotIn("private", (dest / "job.jsonl").read_text())
                with self.assertRaises(ValueError):
                    publish(root, base / "published")
            self.assertEqual(len(merge(exports)), 2)
            group = next(iter(merge(exports[:2]).values()))
            self.assertEqual(len(group), 1)
            self.assertEqual(set(next(iter(group.values()))), {(1, 1), (1, 2)})

    def test_published_frequency_corpus(self):
        merged = merge([Path("results/v1/ensemble"), Path("results/v1/large-01")])
        original = (
            Catalog.load().resolve("flash:high:frequency-v1").popitem()[1].adapter()
        )
        groups = [
            v
            for k, v in merged.items()
            if json.loads(k)["prompt"] == next(cases(original))["prompt"]
        ]
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]), 16)
        for panels in groups[0].values():
            self.assertEqual(set(panels), set(original.grids))
            for rows in panels.values():
                self.assertEqual(len(rows), 5)
                for r in rows:
                    self.assertEqual(Counter("".join(r["grid"])), r["truth"])
                    if r["status"] == "ok":
                        pred = r["predicted"]
                        truth = r["truth"]
                        letters = pred.keys() | truth.keys()
                        self.assertEqual(
                            r["points"],
                            sum(pred.get(k) == truth.get(k) for k in letters)
                            / len(letters),
                        )

    def test_published_search_corpus(self):
        merged = merge([Path("results/v1/search-01")])
        self.assertEqual(len(merged), 1)
        models = next(iter(merged.values()))
        self.assertEqual(len(models), 14)
        for panels in models.values():
            self.assertEqual(len(panels), 6)
            for (height, width), rows in panels.items():
                self.assertEqual(len(rows), 10)
                for row in rows:
                    grid = row["grid"]
                    self.assertEqual(len(grid), height)
                    self.assertTrue(all(len(line) == width for line in grid))
                    truth = set(row["truth"])
                    self.assertEqual(truth, set(row["answers"]))
                    columns = ["".join(col) for col in zip(*grid)]
                    for word, ((a, b), (y, x)) in row["answers"].items():
                        if a == y:
                            self.assertEqual(grid[a - 1][b - 1 : x], word)
                        else:
                            self.assertEqual(b, x)
                            self.assertEqual(columns[b - 1][a - 1 : y], word)
                    if row["status"] != "ok":
                        self.assertEqual(row["points"], 0)
                        self.assertNotIn("hallucinated", row)
                        continue
                    guesses = set(row["predicted"])
                    self.assertEqual(guesses & truth, set(row["found"]))
                    self.assertEqual(row["points"], len(guesses & truth) / len(truth))
                    absent = {
                        w
                        for w in guesses
                        if not any(w in line for line in grid + columns)
                    }
                    self.assertEqual(absent, set(row["hallucinated"]))
                    self.assertEqual(guesses - truth - absent, set(row["incidental"]))

    def test_broken_never_earns_clean_hallucination_rate(self):
        rows = [
            {"points": 1, "grid": ["TREE"], "hallucinated": ["CLOUD"]},
            {"points": 0, "grid": ["FISH"]},
        ]
        panels = {(1, 4): rows}
        self.assertEqual(estimate(panels, [(1, 4)])[0], 0.5)
        self.assertEqual(estimate(panels, [(1, 4)], "hallucinated")[0], 1)
