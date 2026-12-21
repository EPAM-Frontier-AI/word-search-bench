import unittest

from word_search_bench.frequency import grade


class FrequencyTests(unittest.TestCase):
    def setUp(self):
        self.truth = {"A": 2, "B": 1}

    def test_tolerated_formats(self):
        for response in [
            '{"frequency":{"A":2,"B":1}}',
            '```json\n{"frequency":{"A":2,"B":1}}\n```\nThese counts are estimates.',
            'My answer: {"b":"1","a":2}',
        ]:
            with self.subTest(response=response):
                result = grade(self.truth, response)
                self.assertTrue(result["parsed"])
                self.assertEqual(result["score"], 1)

    def test_reject_ambiguous_or_invalid(self):
        for response in [
            '{"A":2,"A":1}',
            '{"a":1,"A":2}',
            '{"A":1} {"A":2}',
            '{"frequency":{"A":2}',
            'A:1\n{"A":2}',
            '{"A":true}',
            '{"A":2.5}',
            '{"A":-1}',
            '{"frequency":{}}',
            "I see 2 columns",
            "A: 2\nB=1",
        ]:
            with self.subTest(response=response):
                self.assertFalse(grade(self.truth, response)["parsed"])

    def test_valid_zero_vs_no_answer(self):
        zero = grade(self.truth, '{"A":1,"B":2}')
        self.assertEqual(zero["score"], 0)
        self.assertTrue(zero["parsed"])
        self.assertTrue(zero["total_matches"])
        for text, finish, outcome in [
            (None, "length", "truncated"),
            (None, "error", "provider_error"),
            ('{"error":"unable_to_count"}', "stop", "abstained"),
            (None, "stop", "empty"),
        ]:
            result = grade(self.truth, text, finish)
            self.assertFalse(result["parsed"])
            self.assertEqual(result["outcome"], outcome)

    def test_partial_does_not_shrink_denominator(self):
        result = grade(self.truth, '{"frequency":{"A":2,"E":3},"error":"missing rest"}')
        self.assertEqual(result["outcome"], "partial")
        self.assertFalse(result["total_matches"])
        self.assertEqual(result["score"], 1 / 3)
