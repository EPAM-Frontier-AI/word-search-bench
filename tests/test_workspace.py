import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from PIL import Image

from word_search_bench.browser import summary
from word_search_bench.catalog import Catalog
from word_search_bench.workspace import execute, prepare, read, reservation, trials


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog.load()

    def test_dollar_reservation_respects_provider_output_capacity(self):
        spec = {
            "context_length": 1_050_000,
            "top_provider": {"max_completion_tokens": 128_000},
        }
        self.assertAlmostEqual(reservation(spec, (1, 5), 14807), 0.8370175)
        self.assertAlmostEqual(reservation(spec, (1, 5)), 1.9525)
        self.assertEqual(reservation({"context_length": 1_000_000}, (1, 5)), 6.25)
        self.assertAlmostEqual(reservation(spec, (5, 1), 14807), 0.3450875)

    def test_selectors(self):
        self.assertEqual(len(self.catalog.resolve("combined")), 18)
        self.catalog.ensembles["duplicate"] = ["counting", "counting"]
        self.assertEqual(len(self.catalog.resolve("duplicate")), 16)
        self.catalog.ensembles["bad"] = ["bad"]
        with self.assertRaises(ValueError):
            self.catalog.resolve("bad")
        with self.assertRaises(ValueError):
            self.catalog.resolve("missing:high:search")

    @patch(
        "word_search_bench.workspace.render", return_value=Image.new("RGB", (512, 384))
    )
    @patch("word_search_bench.workspace.httpx.get")
    @patch("word_search_bench.runner.httpx.Client.post")
    def test_filter_preserves_shared_spend(self, post, get, render):
        task = self.catalog.tasks["frequency"]
        task.grids = [(5, 6)]
        task.trials = 1
        jobs = self.catalog.resolve("flash:high:frequency") | self.catalog.resolve(
            "luna:medium:frequency"
        )
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "trial"
            prepare(jobs, root, "mixed")
            _, out = next(trials(root / "luna.medium.frequency"))
            out.write_text(json.dumps({"status": "ok", "cost": 1.99}))
            flash = jobs["flash:high:frequency"].model.id
            get.return_value.json.return_value = {
                "data": [
                    {
                        "id": flash,
                        "architecture": {"input_modalities": ["image"]},
                        "context_length": 1000000,
                    }
                ]
            }
            execute(
                root,
                "dummy-key",
                2,
                1,
                only_model=jobs["luna:medium:frequency"].model.id,
            )
            with self.assertRaisesRegex(ValueError, "No such task"):
                execute(root, "dummy-key", 2, 1, only_task="word_search")
            get.assert_not_called()
            with self.assertRaisesRegex(ValueError, "Budget guard"):
                execute(
                    root,
                    "dummy-key",
                    2,
                    1,
                    only_model=flash,
                    only_task="letter_frequency",
                )
            post.assert_not_called()

    def test_non_reasoning_baseline(self):
        from word_search_bench.runner import make_payload

        jobs = self.catalog.resolve("gpt41-en")
        self.assertEqual(len(jobs), 3)
        for job in jobs.values():
            self.assertEqual(job.effort, "none")
            payload = make_payload(
                job.adapter(),
                {"prompt": "Count"},
                "image",
                prices=job.model.prices,
                detail=job.model.detail,
            )
            self.assertEqual(payload["model"], "openai/gpt-4.1")
            self.assertEqual(set(payload), {"model", "messages", "provider"})
            self.assertEqual(
                payload["messages"][0]["content"][1]["image_url"]["detail"], "high"
            )

    def test_search_extension(self):
        base = self.catalog.resolve("word-search") | self.catalog.resolve("sol-astra")
        extension = self.catalog.resolve("word-search-large")
        self.assertEqual(
            set(extension), {k + "-large" for k in base if k.endswith(":search")}
        )
        for key, job in extension.items():
            original = base[key.removesuffix("-large")]
            self.assertEqual(job.model, original.model)
            self.assertEqual(job.task.grids, [(48, 54)])
            self.assertEqual(
                job.task, original.task.model_copy(update={"grids": [(48, 54)]})
            )

    def test_additions_do_not_repeat_existing_profiles(self):
        for selector, model, languages, expected in [
            ("flash-ru-fr", "deepseek/deepseek-v4.1-flash", {"ru", "fr"}, 580),
            ("sonnet55-mh-en", "anthropic/claude-sonnet-5.5", {"en"}, 290),
        ]:
            jobs = self.catalog.resolve(selector)
            self.assertEqual({job.model.id for job in jobs.values()}, {model})
            self.assertEqual({key.split(":")[1] for key in jobs}, {"medium", "high"})
            self.assertEqual({job.task.language for job in jobs.values()}, languages)
            self.assertEqual(
                sum(job.adapter().total for job in jobs.values()), expected
            )

    def test_astra_language_extensions(self):
        for selector, effort, languages in [
            ("astra-low-en", "low", {"en"}),
            ("astra-low-ru-fr", "low", {"ru", "fr"}),
            ("astra-medium-ru-fr", "medium", {"ru", "fr"}),
        ]:
            jobs = self.catalog.resolve(selector)
            self.assertEqual({job.task.language for job in jobs.values()}, languages)
            for language in languages:
                suffix = "" if language == "en" else f"-{language}"
                self.assertEqual(
                    {
                        key: job.adapter().total
                        for key, job in jobs.items()
                        if job.task.language == language
                    },
                    {
                        f"astra:{effort}:frequency{suffix}-v1": 75,
                        f"astra:{effort}:search{suffix}": 60,
                        f"astra:{effort}:search-large{suffix}": 10,
                    },
                )

    def test_multilingual_expansion(self):
        jobs = self.catalog.resolve("multilingual-next")
        self.assertEqual(sum(job.adapter().total for job in jobs.values()), 3780)
        self.assertEqual(
            {key.split(":")[0] for key in jobs},
            {"terra", "sol", "gpt41", "glimmer", "sonnet55", "sonnet", "inkling"},
        )
        profiles = {}
        for key, job in jobs.items():
            model, effort, task = key.split(":")
            language = job.task.language
            profiles.setdefault(language, set()).add(
                (model, effort, task.replace("-" + language, ""))
            )
            if model == "inkling":
                self.assertEqual(job.task.type, "letter_frequency")
        self.assertEqual(profiles["ru"], profiles["fr"])

    def test_language_plan_reuses_english_baseline(self):
        ru = self.catalog.resolve("russian-core")
        fr = self.catalog.resolve("french-core")
        self.assertEqual(self.catalog.resolve("multilingual-core"), ru | fr)
        for language, jobs in [("ru", ru), ("fr", fr)]:
            self.assertEqual(sum(job.adapter().total for job in jobs.values()), 1450)
            for key, job in jobs.items():
                self.assertEqual(job.task.language, language)
                task = key.split(":")[-1].replace("-" + language, "")
                self.assertEqual(
                    job.task.model_copy(update={"language": "en"}),
                    self.catalog.tasks[task],
                )
        self.assertEqual(
            {
                job.task.language
                for job in self.catalog.resolve("multilingual-next").values()
            },
            {"ru", "fr"},
        )

    def test_length_and_count(self):
        import random

        from word_search_bench.strict import sample_words

        pool = {6: ["OXYGEN", "PENCIL"], 7: ["INQUIRY"]}
        chosen = sample_words(15, 15, pool, random.Random(2), 24, 3)
        self.assertEqual(set(map(len, chosen)), {6, 7})
        with self.assertRaises(ValueError):
            sample_words(5, 5, pool, random.Random(2), 24, 2)

    @patch(
        "word_search_bench.workspace.render", return_value=Image.new("RGB", (512, 384))
    )
    @patch("word_search_bench.workspace.httpx.get")
    @patch("word_search_bench.runner.httpx.Client.post")
    def test_prepare_execute_resume(self, post, get, render):
        task = self.catalog.tasks["frequency"]
        task.grids = [(5, 6)]
        task.trials = 1
        task.repetitions = 2
        selector = "flash:high:frequency"
        jobs = self.catalog.resolve(selector)
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "trial"
            prepare(jobs, root, selector)
            post.assert_not_called()
            folder = root / "flash.high.frequency"
            inputs = list(trials(folder))
            self.assertEqual(len(inputs), 2)
            self.assertEqual(inputs[0][0], inputs[1][0])
            path = inputs[0][0]
            truth = read(path / "input.json")["truth"]
            get.return_value.json.return_value = {
                "data": [
                    {
                        "id": jobs[selector].model.id,
                        "architecture": {"input_modalities": ["image"]},
                        "context_length": 1000000,
                    }
                ]
            }
            post.return_value = httpx.Response(
                200,
                request=httpx.Request("POST", "https://example.com"),
                json={
                    "usage": {"cost": 0.003, "total_tokens": 21},
                    "choices": [
                        {
                            "message": {"content": json.dumps({"frequency": truth})},
                            "finish_reason": "stop",
                        }
                    ],
                },
            )
            rejected = httpx.Response(
                429,
                request=httpx.Request("POST", "https://example.com"),
                headers={"retry-after": "30"},
                json={"error": {"message": "rate limited"}},
            )
            post.side_effect = [rejected, post.return_value, post.return_value]
            # Freeze the clock so writing the rejection cannot shorten the observed wait.
            with (
                patch("time.time", return_value=1_800_000_000),
                patch("word_search_bench.workspace.time.sleep") as delay,
            ):
                execute(root, "dummy-key", 2, 1)
                self.assertGreaterEqual(delay.call_args.args[0], 30)
            execute(root, "dummy-key", 2, 1)
            self.assertEqual(post.call_count, 3)
            self.assertEqual(read(inputs[0][1])["rejections"][0]["http_status"], 429)
            self.assertEqual(summary(folder)[:4], (1, "–", 2, 2))
            output = read(inputs[0][1])
            self.assertIn("raw_response", output)
            self.assertNotIn("dummy-key", str(output))
            self.assertEqual(
                set(post.call_args.kwargs["json"]),
                {"model", "reasoning", "messages", "provider"},
            )
            with self.assertRaises(FileExistsError):
                prepare(jobs, root, selector)
            with self.assertRaises(ValueError):
                execute(root, "dummy-key", 3, 1)
