"""Expand reusable model/task profiles into atomic, validated jobs."""

import json
from itertools import product
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveFloat,
    PositiveInt,
    model_validator,
)

from .evaluation import Job

Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$")]
Effort = Literal["none", "low", "medium", "high"]
KINDS = {
    "letter_frequency": "frequency",
    "word_search": "words",
    "letter_count": "count",
}


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Model(Schema):
    id: str
    width: PositiveInt
    detail: Literal["default", "low", "high", "original", "auto"] = "default"
    input_usd_per_million: PositiveFloat
    output_usd_per_million: PositiveFloat

    @property
    def prices(self):
        return (self.input_usd_per_million, self.output_usd_per_million)


class Task(Schema):
    type: Literal["letter_frequency", "word_search", "letter_count"]
    grids: list[tuple[PositiveInt, PositiveInt]]
    language: Literal["en", "fr", "ru"]
    trials: PositiveInt
    repetitions: PositiveInt = 1
    word_lengths: list[Annotated[int, Field(ge=4)]] | None = None
    frequency_protocol: Literal[1, 2] | None = None
    directions: Literal["right_down"] | None = None
    cells_per_word: PositiveInt | None = None
    word_count: PositiveInt | None = None

    @model_validator(mode="after")
    def validate_settings(self):
        if self.frequency_protocol and self.type != "letter_frequency":
            raise ValueError("frequency_protocol requires letter_frequency")
        if self.type == "word_search":
            if self.directions != "right_down":
                raise ValueError("Specify directions: right_down for word search")
            if (
                not self.word_lengths
                or len(set(self.word_lengths)) != len(self.word_lengths)
                or (self.word_count is None) == (self.cells_per_word is None)
            ):
                raise ValueError(
                    "Choose word_lengths and either cells_per_word or word_count"
                )
            if any(max(g) < min(self.word_lengths) for g in self.grids):
                raise ValueError("Grid cannot fit requested length range")
        elif any(
            v is not None
            for v in (
                self.word_lengths,
                self.word_count,
                self.cells_per_word,
                self.directions,
            )
        ):
            raise ValueError("Word settings only apply to word_search")
        return self


class Matrix(Schema):
    models: list[Name] = Field(min_length=1)
    efforts: list[Effort] = Field(min_length=1)
    tasks: list[Name] = Field(min_length=1)


class Definition(Schema):
    model: Model
    effort: Effort
    task: Task

    def adapter(self):
        t = self.task
        return Job(
            model=self.model.id,
            reasoning=self.effort,
            tasks=[KINDS[t.type]],
            grids=t.grids,
            widths=[self.model.width],
            language=t.language,
            seeds=list(range(1, t.trials + 1)),
            **t.model_dump(
                include={
                    "word_lengths",
                    "word_count",
                    "cells_per_word",
                    "frequency_protocol",
                },
                exclude_none=True,
            ),
        )


class Catalog(Schema):
    models: dict[Name, Model]
    tasks: dict[Name, Task]
    ensembles: dict[Name, list[str | Matrix]]

    @classmethod
    def load(cls, directory=Path("jobs")):
        profiles = {
            name: json.loads((directory / f"{name}.json").read_text(encoding="utf8"))
            for name in ("models", "tasks", "ensembles")
        }
        return cls.model_validate_json(json.dumps(profiles))

    def resolve(self, selector):
        jobs = {}

        def expand(key, chain):
            if key in chain:
                raise ValueError(f"Circular ensemble: {key}")
            if key in self.ensembles:
                for item in self.ensembles[key]:
                    if isinstance(item, str):
                        expand(item, chain + [key])
                    else:
                        for triple in product(item.models, item.efforts, item.tasks):
                            expand(":".join(triple), chain + [key])
                return
            if key.count(":") != 2:
                raise ValueError(f"Unknown ensemble or job: {key}")
            model, effort, task = key.split(":")
            if model not in self.models or task not in self.tasks:
                raise ValueError(f"Unknown profile: {key}")
            job = Definition(
                model=self.models[model], effort=effort, task=self.tasks[task]
            )
            job.adapter()
            jobs[key] = job

        expand(selector, [])
        if not jobs:
            raise ValueError("Empty ensemble")
        return jobs
