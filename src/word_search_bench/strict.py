"""Exact word matching in the eight straight-line directions."""

import random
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


def generate(rows, cols, language, words, seed):
    rng = random.Random(seed)
    ranked = load_words(language)
    lexicon = set(ranked)
    alphabet = ALPHABETS[language]
    if words is None:
        targets = set(load_words(language, targets=True))
        entries = [word for word in ranked if word in targets]
        words = []
        for _ in range(5000):
            candidate = entries[int(len(entries) * rng.random() ** 3)]
            if (
                len(candidate) <= min(12, max(rows, cols))
                and candidate not in words
                and not conflict(candidate, lexicon)
            ):
                words.append(candidate)
                if len(words) == 8:
                    break
        else:
            raise ValueError("Not enough compatible targets; increase the grid size")
    if len(set(words)) != len(words):
        raise ValueError("Duplicate targets")
    lexicon.update(words)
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
    for _ in range(30):
        placement = place(rows, cols, words, rng)
        if placement is None:
            continue
        fixed, answers = placement
        if next(unexpected(fixed, answers, lexicon, longest), None):
            continue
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
