import unittest
from io import StringIO

import numpy as np
from rich.console import Console

from scripts.report import bootstrap, metric, view
from scripts.select_grids import select
from scripts.study import balances
from word_search_bench.catalog import Catalog
from word_search_bench.evaluation import cases
from word_search_bench.runner import make_payload


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.jobs = Catalog.load().resolve("counting-original")
        original = next(iter(self.jobs.values())).adapter()
        self.cfg = {
            "models": list(dict.fromkeys(j.model.id for j in self.jobs.values())),
            "efforts": ["medium", "high"],
            "seeds": original.seeds,
            "frequency": [list(g) for g in original.grids],
            "words": [],
            "budget": 30,
            "prior_spend": 0,
        }

    def panel(self):
        for key, definition in self.jobs.items():
            job = definition.adapter()
            for i, case in enumerate(cases(job)):
                yield f"{key}-{i}", job, case, definition.model.prices

    def test_plans_and_budget(self):
        panel = list(self.panel())
        self.assertEqual(len({k for k, *_ in panel}), 560)
        self.assertEqual(len({tuple(case["grid"]) for _, _, case, _ in panel}), 35)
        self.assertEqual(len(self.jobs), 16)

    def test_no_token_caps(self):
        for _, job, case, prices in self.panel():
            payload = make_payload(job, case, "input.jpg", prices=prices)
            self.assertEqual(payload["reasoning"], {"effort": job.reasoning})
            self.assertEqual(
                set(payload), {"model", "messages", "provider", "reasoning"}
            )
            self.assertEqual(
                set(payload["provider"]), {"require_parameters", "max_price"}
            )

    def test_ledger(self):
        start = {"kind": "start", "key": "x", "reserve": 0.2}
        finish = {"kind": "finish", "key": "x", "cost": 0.05}
        self.assertEqual(balances([start]), {"x": 0.2})
        self.assertEqual(balances([start, finish]), {"x": 0.05})
        self.assertAlmostEqual(sum(balances([start, start, finish]).values()), 0.25)
        self.assertAlmostEqual(
            sum(
                balances(
                    [start, finish | {"cost": None, "http_status": 429}, start, finish]
                ).values()
            ),
            0.05,
        )

    def test_metrics(self):
        f1, recall = metric(
            {
                "status": "ok",
                "task": "words",
                "score": 0.5,
                "truth": ["a", "b"],
                "found": ["a"],
                "extra": ["x", "y"],
            }
        )
        self.assertAlmostEqual(f1, 0.4)
        self.assertAlmostEqual(recall, 0.5)
        exact, soft = metric(
            {
                "status": "ok",
                "task": "frequency",
                "truth": {"A": 3, "B": 2},
                "predicted": {"A": 2, "B": 3},
                "score": 0,
            }
        )
        self.assertEqual((exact, soft), (0, 0.8))

    def test_paired_intervals(self):
        a = np.array([[0, 0.1, 0.2, 0.3, 0.4], [0.2, 0.3, 0.4, 0.5, 0.6]])
        np.testing.assert_allclose(
            bootstrap(a + 0.1, "frequency") - bootstrap(a, "frequency"), 0.1
        )

    def test_selection_and_report(self):
        events = []
        for key, job, case, _ in self.panel():
            score = 1.0 if case["rows"] < 14 else 0.3
            events.append(
                dict(
                    case,
                    key=key,
                    stage="frequency",
                    kind="start",
                    requested=job.model,
                    effort=job.reasoning,
                    reserve=0.01,
                )
            )
            events.append(
                {
                    "key": key,
                    "stage": "frequency",
                    "kind": "finish",
                    "status": "ok",
                    "score": score,
                    "predicted": case["truth"],
                    "cost": 0.001,
                    "seconds": 1,
                }
            )
        records = [a | b for a, b in zip(events[::2], events[1::2])]
        decision = select(self.cfg, records)
        self.assertEqual(decision["words"], [[11, 12], [14, 16], [18, 20]])
        with self.assertRaises(ValueError):
            select(self.cfg, records[:-1])
        stream = StringIO()
        Console(file=stream, width=140).print(
            view(self.cfg, events, self.cfg["efforts"], True)
        )
        self.assertIn("Reasoning gain", stream.getvalue())
