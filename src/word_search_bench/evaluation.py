import json
import random
import unicodedata
from collections import Counter
from itertools import product
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
            )
            lang = {"en": "English", "fr": "French", "ru": "Russian"}[job.language]
            prompt = f'Find all {len(truth)} hidden {lang} words of at least four letters in this grid. Search straight lines in all eight directions, including backwards and diagonals. Preserve accents. Return only JSON: {{"words":["..."]}}.'
        else:
            rng = random.Random(f"{word_salt}:{r}:{c}:{seed}" if word_salt else seed)
            grid = ["".join(rng.choices(alphabet, k=c)) for _ in range(r)]
            answers = None
            if task == "count":
                truth = r * c
                prompt = 'Count the total number of letters inside the grid. Count each cell once. Return only JSON: {"count": integer}.'
            else:
                truth = dict(Counter("".join(grid)))
                prompt = 'Count occurrences of each distinct letter in the grid. Preserve accents. Return only JSON: {"frequency":{"A": integer, ...}}.'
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


def score(task, truth, text):
    if not isinstance(text, str):
        raise TypeError("No text answer")
    obj = json.loads(
        text.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    )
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
        task == "frequency"
        and isinstance(answer, dict)
        and all(
            len(k) == 1 and k.isalpha() and type(v) is int and v >= 0
            for k, v in answer.items()
        )
    ):
        counts = {normalize(k): v for k, v in answer.items() if v}
        keys = counts.keys() | truth.keys()
        return {
            "score": sum(counts.get(k) == truth.get(k) for k in keys) / len(keys),
            "predicted": counts,
        }
    if (
        task == "words"
        and isinstance(answer, list)
        and all(isinstance(w, str) and w.strip() for w in answer)
    ):
        found = {normalize(w) for w in answer}
        hits = found.intersection(truth)
        return {
            "score": len(hits) / len(truth),
            "precision": len(hits) / max(1, len(found)),
            "found": sorted(hits),
            "missed": sorted(set(truth) - found),
            "extra": sorted(found - set(truth)),
        }
    raise ValueError("Invalid answer type")
