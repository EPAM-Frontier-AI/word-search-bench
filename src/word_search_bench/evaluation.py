import json
import random
import unicodedata
from collections import Counter
from itertools import product
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .frequency import PROMPT, grade, unique
from .puzzles import ALPHABETS
from .strict import generate

Dimension = Annotated[int, Field(ge=1, le=700)]


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model: str = Field(pattern=r"^[\w.-]+/[\w.:-]+$")
    tasks: list[Literal["count", "frequency", "words"]]
    grids: list[tuple[Dimension, Dimension]]
    widths: list[Annotated[int, Field(ge=64, le=8192)]]
    seeds: list[int] = [42]
    language: Literal["en", "fr", "ru"] = "en"
    words: list[str] | None = None
    frequency_protocol: Literal[1, 2] = 2
    cells_per_word: int = Field(default=24, ge=1)
    word_count: int | None = Field(default=None, ge=1)
    word_lengths: list[Annotated[int, Field(ge=4)]] = [4, 5, 6, 7]
    reasoning: Literal["none", "low", "medium", "high"] = "low"
    threshold: float = Field(default=0.5, ge=0, le=1)

    @model_validator(mode="after")
    def check(self):
        for axis in (self.tasks, self.grids, self.widths, self.seeds):
            if not axis or len(set(axis)) != len(axis):
                raise ValueError("Sweep axes must be nonempty and unique")
        for r, c in self.grids:
            if min(3500 / c, 3150 / r) * min(self.widths) / 4096 < 10:
                raise ValueError(f"Grid {r}x{c} too dense for smallest width")
        if self.words is not None:
            self.words = [normalize(w) for w in self.words]
            if (
                "words" not in self.tasks
                or not self.words
                or len(set(self.words)) != len(self.words)
            ):
                raise ValueError("Provide distinct targets for the words task")
        return self

    @property
    def total(self):
        return len(self.tasks) * len(self.grids) * len(self.widths) * len(self.seeds)


def normalize(word):
    return unicodedata.normalize("NFC", word.strip().upper())


def cases(job, *, word_salt=""):
    alphabet = ALPHABETS[job.language]
    for task, (r, c), seed in product(job.tasks, job.grids, job.seeds):
        if task == "words":
            puzzle_seed = f"{word_salt}:{seed}" if word_salt else seed
            grid, answers, truth = generate(
                r,
                c,
                job.language,
                job.words,
                puzzle_seed,
                cells_per_word=job.cells_per_word,
                count=job.word_count,
                lengths=job.word_lengths,
                forward_only=True,
            )
            lang = {"en": "English", "fr": "French", "ru": "Russian"}[job.language]
            prompt = (
                f"Find all hidden {lang} words in the grid. Read horizontally from left to right or vertically from top to bottom only. "
                'Return only a JSON object with a single key "words" containing an array of distinct words. Preserve accents. If none are found, return {"words":[]}.'
            )
        else:
            rng = random.Random(f"{word_salt}:{r}:{c}:{seed}" if word_salt else seed)
            grid = ["".join(rng.choices(alphabet, k=c)) for _ in range(r)]
            answers = None
            if task == "count":
                truth = r * c
                prompt = 'Count the total number of letters inside the grid. Count each cell once. Return only JSON: {"count": integer}.'
            else:
                truth = dict(Counter("".join(grid)))
                prompt = (
                    PROMPT
                    if job.frequency_protocol == 2
                    else 'Count occurrences of each distinct letter in the grid. Preserve accents. Return only JSON: {"frequency":{"A": integer, ...}}.'
                )
        for width in job.widths:
            yield {
                "task": task,
                "rows": r,
                "cols": c,
                "width": width,
                "seed": seed,
                "grid": grid,
                "answers": answers,
                "truth": truth,
                "prompt": prompt,
            }


def score(task, truth, text, *, grid=None):
    if task == "frequency":
        result = grade(truth, text)
        if not result["parsed"]:
            raise ValueError(result["outcome"])
        return result
    if not isinstance(text, str):
        raise TypeError("No text answer")
    cleaned = (
        text.strip()
        .removeprefix("```json")
        .removeprefix("```")
        .removesuffix("```")
        .strip()
    )
    method = "json" if cleaned == text.strip() else "fenced"
    if task == "words" and "{" in cleaned:
        # Accept one unambiguous object, never pick between competing answers.
        start = cleaned.index("{")
        obj, end = json.JSONDecoder(object_pairs_hook=unique).raw_decode(cleaned, start)
        outside = cleaned[:start] + cleaned[end:]
        if any(c in outside for c in "{}[]"):
            raise ValueError("Ambiguous word list")
        if outside.strip():
            method = "embedded"
    else:
        obj = json.loads(cleaned, object_pairs_hook=unique)
    if not isinstance(obj, dict) or task not in obj:
        raise ValueError(f"Expected JSON key {task}")
    answer = obj[task]
    if task == "count" and type(answer) is int and answer >= 0:
        return {
            "score": int(answer == truth),
            "absolute_error": abs(answer - truth),
            "predicted": answer,
        }
    if (
        task == "words"
        and isinstance(answer, list)
        and set(obj) == {"words"}
        and all(
            isinstance(w, str)
            and all(part.isalpha() for part in normalize(w).split("-"))
            for w in answer
        )
    ):
        found = {normalize(w) for w in answer}
        hits = found.intersection(truth)
        # The prompt has no minimum length. A real, unplanted substring
        # (e.g. CAT inside CATCH) is neither a hit nor a hallucination.
        lines = [*grid, *("".join(col) for col in zip(*grid))] if grid else []
        extra = found - set(truth)
        incidental = {w for w in extra if any(w in line for line in lines)}
        return {
            "parse_method": method,
            "score": len(hits) / len(truth),
            "predicted": sorted(found),
            "incidental": sorted(incidental),
            "hallucinated": sorted(extra - incidental),
            "found": sorted(hits),
            "missed": sorted(set(truth) - found),
            "extra": sorted(extra),
        }
    raise ValueError("Invalid answer type")
