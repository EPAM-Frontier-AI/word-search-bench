# Benchmark results

```sh
uv run word-eval leaderboard
uv run word-eval watch ensemble large-01 --results --once
```

These commands work on a fresh checkout, without an API key or local images. `ensemble` covers 7 sizes and `large-01` adds 8. Together they contain 1,200 letter-frequency trials (8 models × 2 reasoning efforts × 15 sizes × 5 puzzles). Pilot calls are excluded. The original study shared puzzles across models; later runs use independent samples. Do not treat comparisons across the combined corpus as paired.

## Add another model

1. Add its profile to [models.json](../jobs/models.json). Use `alias:high:frequency-v1` for the original counting protocol or `alias:high:search` for word discovery. The newer `frequency` prompt is a separate comparison.
2. [Prepare and execute](../README.md) under a new run name. Never overwrite existing runs.
3. Export the completed run, review the diff and commit it:

```sh
uv run word-eval publish my-run
uv run word-eval leaderboard
git add results/v1/my-run jobs/models.json
git diff --cached --stat
git commit -m 'Add my-run benchmark results'
```

`publish` writes local files only. `leaderboard` discovers all published runs. Pass run names to restrict the comparison. `watch ... --results` prefers a local run to its published copy and never counts both.

## Format and aggregation

`v1/<run>/manifest.json` records job settings and prompts. Each job has one JSONL file, one row per trial/repetition, with the grid, truth, parsed answer when available, score (`points`), status, usage, cost and timing. Raw provider payloads, reasoning traces, API credentials and JPEGs remain local. `v1` is the file schema, not the prompt version.

Only compatible prompts, languages and task settings pool. Within each model, effort and image profile, repetitions of the same grid are averaged first, then distinct puzzles and then grid sizes, equally weighted. The 95% intervals resample puzzles within grids. Scores are withheld if a model lacks a grid size or has an unresolved observation. The original Inkling high-effort run has one such provider failure. Later `retry_exhausted` outcomes are recorded as zero after retries; 49 such outcomes in `large-01` affect Inkling. `+ ?` means some charges were unavailable.

Word search reports target recall and hallucinations per usable response separately. See [scoring rules](../docs/STUDY.md#scoring). No composite across tasks is implied.
