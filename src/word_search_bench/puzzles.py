import random
import re
from pathlib import Path
from string import ascii_uppercase

ALPHABETS = {
    "en": ascii_uppercase,
    "fr": ascii_uppercase + "ÀÂÆÇÉÈÊËÎÏÔŒÙÛÜŸ",
    "ru": "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ",
}


TARGET_COUNT = 100_000


def dictionaries():
    """Export uppercase, accent-preserving wordfreq lists for English, French and Russian.

    dictionaries/full keeps frequency order for exclusion checks. The target
    lists contain the 100,000 most frequent eligible words, shuffled reproducibly.
    These are corpus entries, not curated vocabulary. Derived data: CC BY-SA 4.0.
    See https://github.com/rspeer/wordfreq#license for source credits and terms.
    """
    from wordfreq import iter_wordlist

    directory = Path("dictionaries")
    full = directory / "full"
    full.mkdir(parents=True, exist_ok=True)
    for lang, letters in ALPHABETS.items():
        words = {}
        pattern = re.compile(f"[{letters.lower()}]{{4,}}")
        for token in iter_wordlist(lang, "large"):
            if pattern.fullmatch(token):
                words[token.upper()] = None
        (full / f"{lang}.txt").write_text("\n".join(words) + "\n", encoding="utf8")
        targets = list(words)[:TARGET_COUNT]
        random.Random(f"word-search-{lang}").shuffle(targets)
        (directory / f"{lang}.txt").write_text(
            "\n".join(targets) + "\n", encoding="utf8"
        )
        print(f"{lang}: {len(targets):,} targets, {len(words):,} full")


def place(rows, cols, words, rng, valid, *, forward_only=False):
    grid = [[""] * cols for _ in range(rows)]
    answers = {}
    for word in sorted(words, key=len, reverse=True):
        candidates = []
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if forward_only and (dr, dc) not in ((0, 1), (1, 0)):
                    continue
                if not (dr or dc):
                    continue
                dy, dx = dr * (len(word) - 1), dc * (len(word) - 1)
                for r in range(max(0, -dy), rows - max(0, dy)):
                    for c in range(max(0, -dx), cols - max(0, dx)):
                        if all(
                            grid[r + i * dr][c + i * dc] in ("", ch)
                            for i, ch in enumerate(word)
                        ):
                            candidates.append((r, c, dr, dc))
        for r, c, dr, dc in rng.sample(candidates, min(40, len(candidates))):
            added = []
            for i, ch in enumerate(word):
                y, x = r + i * dr, c + i * dc
                if not grid[y][x]:
                    grid[y][x] = ch
                    added.append((y, x))
            answers[word] = [
                [r + 1, c + 1],
                [r + 1 + dr * (len(word) - 1), c + 1 + dc * (len(word) - 1)],
            ]
            if valid(grid, answers):
                break
            for y, x in added:
                grid[y][x] = ""
        else:
            return None
    return grid, answers
