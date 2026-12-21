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


def place(rows, cols, words, rng):
    grid = [[""] * cols for _ in range(rows)]
    answers = {}
    for word in sorted(words, key=len, reverse=True):
        candidates = []
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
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
        if not candidates:
            return None
        r, c, dr, dc = rng.choice(candidates)
        for i, ch in enumerate(word):
            grid[r + i * dr][c + i * dc] = ch
        answers[word] = [
            [r + 1, c + 1],
            [r + 1 + dr * (len(word) - 1), c + 1 + dc * (len(word) - 1)],
        ]
    return grid, answers
