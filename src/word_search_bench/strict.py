"""Exact word matching in the eight straight-line directions."""

import random
from functools import lru_cache
from pathlib import Path

from .puzzles import ALPHABETS, TARGET_COUNT, place


def load_words(language, *, targets=False):
    directory = Path("dictionaries")
    path = (directory if targets else directory / "full") / f"{language}.txt"
    if not path.exists():
        raise ValueError("Run word-search-bench dictionaries first")
    entries = path.read_text(encoding="utf8").splitlines()
    if (targets and len(entries) != TARGET_COUNT) or len(entries) < TARGET_COUNT:
        raise ValueError(
            "Old or incomplete lists; rerun word-search-bench dictionaries"
        )
    return entries


def conflict(word, lexicon):
    for size in range(4, len(word) + 1):
        for i in range(len(word) - size + 1):
            part = word[i : i + size]
            for candidate in (part, part[::-1]):
                if candidate != word and candidate in lexicon:
                    return candidate
    return None


def matches(grid, lexicon, longest):
    rows, cols = len(grid), len(grid[0])
    for r in range(rows):
        for c in range(cols):
            for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                text = ""
                y, x = r, c
                while (
                    0 <= y < rows
                    and 0 <= x < cols
                    and grid[y][x]
                    and len(text) < longest
                ):
                    text += grid[y][x]
                    if len(text) >= 4:
                        if text in lexicon:
                            yield text, (r + 1, c + 1), (y + 1, x + 1)
                        reverse = text[::-1]
                        if reverse != text and reverse in lexicon:
                            yield reverse, (y + 1, x + 1), (r + 1, c + 1)
                    y += dr
                    x += dc


def unexpected(grid, answers, lexicon, longest):
    seen = set()
    for word, start, end in matches(grid, lexicon, longest):
        coords = [list(start), list(end)]
        if answers.get(word) == coords or (
            word == word[::-1] and answers.get(word) == coords[::-1]
        ):
            seen.add(word)
        else:
            yield word, start, end
    if missing := answers.keys() - seen:
        raise ValueError(f"Missing or misplaced targets: {sorted(missing)}")


def audit(grid, words, answers, lexicon):
    if not grid or not grid[0] or any(len(row) != len(grid[0]) for row in grid):
        raise ValueError("Invalid grid")
    if set(words) != answers.keys() or len(words) != len(answers):
        raise ValueError("Targets do not match answer key")
    lexicon.update(words)
    extras = list(unexpected(grid, answers, lexicon, max(map(len, lexicon))))
    if extras:
        raise ValueError(f"{len(extras)} unexpected matches; first: {extras[:5]}")


@lru_cache(maxsize=1)
def vocabulary(language, lengths=range(4, 8)):
    ranked = load_words(language)
    lexicon = frozenset(ranked)
    targets = set(load_words(language, targets=True))
    # Exclude proper names and abbreviations when a local spelling list exists.
    spelling = Path("/usr/share/dict/american-english")
    if language == "en" and spelling.is_file():
        targets.intersection_update(
            w.upper()
            for w in spelling.read_text(encoding="utf8").split()
            if w.islower()
        )
    pools = {n: [] for n in lengths}
    for word in ranked:
        if len(word) in pools and word in targets and not conflict(word, lexicon):
            pools[len(word)].append(word)
    return lexicon, pools


def sample_words(rows, cols, pools, rng, cells_per_word, count=None):
    if count is None:
        count = max(1, round(rows * cols / cells_per_word))
    bins = {
        n: words.copy() for n, words in pools.items() if n <= max(rows, cols) and words
    }
    if sum(map(len, bins.values())) < count:
        raise ValueError("Not enough distinct compatible words for this grid")
    # Mix lengths instead of letting the much larger four-letter pool dominate.
    chosen = []
    cycle = []
    while len(chosen) < count:
        if not cycle:
            cycle = list(bins)
            rng.shuffle(cycle)
        n = cycle.pop()
        bucket = bins[n]
        chosen.append(bucket.pop(int(len(bucket) * rng.random() ** 2)))
        if not bucket:
            del bins[n]
    rng.shuffle(chosen)
    return chosen


def generate(
    rows,
    cols,
    language,
    words,
    seed,
    *,
    cells_per_word=24,
    count=None,
    lengths=range(4, 8),
    forward_only=False,
):
    rng = random.Random(f"{seed}:{rows}x{cols}" if words is None else seed)
    alphabet = ALPHABETS[language]
    if words is None:
        lexicon, pools = vocabulary(language, tuple(lengths))
        words = sample_words(rows, cols, pools, rng, cells_per_word, count)
    else:
        lexicon = set(load_words(language))
        lexicon.update(words)
    if len(set(words)) != len(words):
        raise ValueError("Duplicate targets")
    for word in words:
        if not 4 <= len(word) <= max(rows, cols) or not set(word) <= set(alphabet):
            raise ValueError(
                f"Invalid {language} target {word}: use 4–{max(rows, cols)} letters"
            )
        if other := conflict(word, lexicon):
            raise ValueError(
                f"{word} necessarily contains {other} forward or backward; replace {word}"
            )
    longest = max(map(len, lexicon))
    filler = "ABCDEFGHIJKLMNOPQRSTUVWXYZÉÈÀÇ" if language == "fr" else alphabet

    def valid(grid, answers):
        return next(unexpected(grid, answers, lexicon, longest), None) is None

    for _ in range(30):
        placement = place(rows, cols, words, rng, valid, forward_only=forward_only)
        if placement is None:
            continue
        fixed, answers = placement
        grid = [[ch or rng.choice(filler) for ch in row] for row in fixed]
        for _ in range(60):
            extras = list(unexpected(grid, answers, lexicon, longest))
            if not extras:
                return ["".join(row) for row in grid], answers, words
            for word, (r, c), (y, x) in extras:
                dr, dc = (y - r) // (len(word) - 1), (x - c) // (len(word) - 1)
                cells = [(r - 1 + i * dr, c - 1 + i * dc) for i in range(len(word))]
                # A previous repair may have already removed this match.
                if all(grid[a][b] == ch for (a, b), ch in zip(cells, word)):
                    a, b = rng.choice([(a, b) for a, b in cells if not fixed[a][b]])
                    grid[a][b] = rng.choice(filler.replace(grid[a][b], ""))
    raise ValueError(
        "No clean placement found; try a larger grid, different targets or another seed"
    )
