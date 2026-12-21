import unittest
from unittest.mock import patch

from word_search_bench.strict import audit, generate, matches


class StrictTests(unittest.TestCase):
    def test_density_and_length_mix(self):
        from random import Random

        from word_search_bench.strict import sample_words

        pools = {n: [chr(65 + i) * n for i in range(26)] for n in range(4, 8)}
        for rows, cols, count in [(11, 12, 6), (18, 20, 15), (24, 27, 27)]:
            words = sample_words(rows, cols, pools, Random(42), 24)
            self.assertEqual(len(set(words)), count)
            self.assertTrue({4, 5, 6} <= set(map(len, words)))

    def test_all_directions(self):
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if not (dr or dc):
                    continue
                grid = [["X"] * 7 for _ in range(7)]
                for i, ch in enumerate("TREE"):
                    grid[3 + i * dr][3 + i * dc] = ch
                self.assertEqual(
                    list(matches(grid, {"TREE"}, 4)),
                    [("TREE", (4, 4), (4 + dr * 3, 4 + dc * 3))],
                )

    def test_extra_duplicate_and_missing(self):
        key = {"TREE": [[1, 1], [1, 4]]}
        for row in ("TREELAKE", "TREEEERT", "XXXXTREE"):
            with self.assertRaises(ValueError):
                audit([row], ["TREE"], key, {"TREE", "LAKE"})

    def test_palindrome_one_path(self):
        audit(["LEVEL"], ["LEVEL"], {"LEVEL": [[1, 5], [1, 1]]}, {"LEVEL"})

    @patch("word_search_bench.strict.load_words", return_value=["REST", "FOREST"])
    def test_impossible_target(self, _):
        with self.assertRaisesRegex(ValueError, "REST forward"):
            generate(10, 10, "en", ["FOREST"], 42)

    @patch("word_search_bench.strict.load_words", return_value=["TREE", "LAKE"])
    def test_clean_generation(self, _):
        grid, answers, words = generate(10, 10, "en", ["TREE", "LAKE"], 42)
        audit(grid, words, answers, {"TREE", "LAKE"})
