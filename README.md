# word-search-bench

Render puzzles on the page photographed in `assets/img.jpg`. Run from the repository root with uv and Python 3.15.2 (`uv sync` creates `.venv`). Install Liberation Sans Bold or supply `--font /path/to/font.ttf` with Latin and Cyrillic support.

```sh
uv sync
uv run word-search-bench erase
uv run word-search-bench render trial.jpg --source assets/baseline.jpg --size 12 18 --fill c --width 1280
uv run word-search-bench render custom.jpg --grid grid.txt --width 5120
uv run word-search-bench dictionaries
uv run word-search-bench render french.jpg --language fr --words FORÊT OCÉAN NUAGE
uv run word-search-bench verify french.json
uv run word-search-bench render russian.jpg --language ru --seed 17
```

`erase` reconstructs the field from local paper colours and simulated grain. Its geometry is specific to the original 4096×3072 photograph. `render` erases `assets/img.jpg` in memory unless given the cached blank via `--source assets/baseline.jpg`. The original is never needed as an output.

- `--grid` reads a rectangular UTF-8 text file, one row per line, ignoring whitespace. Case and accents are preserved. For example, `printf 'CAT\nAPE\nTEN\n' > grid.txt`.
- `--size ROWS COLS` defaults to 18 × 20 for fill and puzzle modes. Cells are square before perspective projection; unmatched proportions leave margins. `--width` preserves the 4:3 photo, defaults to 4096 and supports 64–8192 pixels subject to a 10-pixel cell minimum. Higher resolutions redraw the ink but upscale the original paper.
- `--language en|fr|ru` places supplied words or samples one target per 24 grid cells (rounded, minimum one). Words may cross and run in any of eight directions. If placement fails, change the seed or increase the grid. A sibling JSON file records the grid, targets and intended start/end coordinates (one-based row, column). Automatic selection mixes 4–7 letter words from the 100,000-word target list that pass strict exclusion. When installed, `/usr/share/dict/american-english` filters out names and abbreviations by requiring a lowercase spelling.

## Job library

Use `jobs/catalog.json` to define named models, tasks and ensembles. A job is `model:effort:task`. Ensembles can contain job IDs, other ensemble names, or matrices; duplicate IDs run once. Each task explicitly sets the grids, language and number of independent `trials` per grid. `repetitions` makes multiple requests for the **same** puzzle. Word search requires `word_lengths` (eligible lengths, minimum four) and either `word_count` or `cells_per_word`. Infeasible puzzles fail during preparation, before inference.

```sh
uv run word-eval plan combined
uv run word-eval prepare flash1214:medium:search trial-01
uv run word-eval browse trial-01
# Paid, separate USD budget for this run. Repeat to resume unsent trials.
uv run word-eval execute trial-01 --env .env --budget 5 --workers 2
```

`prepare` also accepts an ensemble. Each new run gets fresh inputs by default; `--seed` reuses a generation seed with the same job IDs. Inputs are independent across jobs. Run names cannot overwrite existing runs. Each `runs/library/<run>/<job>/` contains the resolved configuration and numbered puzzle directories: `input.jpg`, `input.json` (prompt and ground truth), `request.json` (local image reference instead of base64), `output-N.json` (provider response, score, time, usage and cost). Unknown in-flight calls require manual reconciliation; finished trials including errors are never automatically rebilled. Only `execute` makes paid requests in this workflow. Its budget is per run, not shared with `scripts/study.py`.

`uv run word-eval browse` opens the interactive browser. Choose a number to drill down; Enter refreshes, `b` goes back, `q` quits. Pass multiple run names to compare, or `--plain` for noninteractive output. Results are grouped by task settings; no comparison across incompatible tasks. Exact accuracy or word-set F1 is averaged over repetitions, puzzles and grids in that order. Bootstrap intervals resample puzzles within grids, not individual repetitions. Invalid outputs score zero; incomplete jobs and jobs with provider errors are unranked.

`uv run word-eval import-study snapshot-name` creates a read-only point-in-time copy from `runs/ensemble/` without modifying the live study. Historical inputs, images and recorded events are preserved; unrecorded raw responses cannot be reconstructed.

## Multi-model research

See [docs/STUDY.md](docs/STUDY.md) for the eight-model experiment, budget ledger, image profiles, task definitions, confidence intervals, and stage selection. Use `uv run -m scripts.report --watch` for the live ensemble heatmaps and leaderboard.

## OpenRouter evaluation

Run `uv sync` and `uv run word-search-bench dictionaries` first. Validation builds all grids locally and makes **no API calls**. `run` sends the prompt and JPEG only to OpenRouter and incurs charges. Supply `OR_KEY` in the environment or use `--env PATH` to read it from a dotenv file.

```sh
uv run word-eval validate jobs/smoke.json
uv run word-eval run jobs/smoke.json --env .env --output runs/demo
# In another terminal, or after the run:
uv run word-eval view runs/demo --watch
uv run word-eval view runs/demo
uv run word-eval view runs/demo --case 5
```

Copy `jobs/smoke.json` (8 requests) or `jobs/sweep.json` (135 requests). Each job crosses tasks × grids `[rows, columns]` × widths in pixels × seeds, using one model and language. Each seed reuses the same grid across widths. The model sees neither the seed, dimensions, answer key nor the target list. Set `reasoning` (`none`, `low`, `medium`, `high`) to request an effort level. No token limits are sent. OpenRouter and provider defaults still apply. Temperature is zero; seeds govern generation, not provider determinism.

- `count`: exact total number of letters, with absolute error saved. This can be solved by counting rows and columns.
- `frequency`: fraction of letters with correct counts over the union of nonzero predicted and true letters. Uses the same random alphabet grid as `count`.
- `words`: fraction of unique targets recovered (recall), alongside precision. The prompt states the number of targets. Supply fixed `words` or omit for dictionary sampling; `cells_per_word` controls density. Predictions are case-insensitive, accent-sensitive, deduplicated and scored by spelling, not coordinates.

The viewer averages scores over seeds, sorted by cell count per task and width. `LOW` marks a complete valid group below `threshold` (default 0.5); the first such grid is a descriptive warning, not a statistically established breakpoint. Use multiple seeds. Malformed or missing answers score zero and flag the group `INVALID` or `LIMIT` instead. Provider errors stop the job without a score for that request. Runs with errors return nonzero.

Each new run directory (default `runs/<UTC timestamp>`) contains `job.json`, numbered JPEGs, atomic `progress.json` snapshots, and `results.jsonl` flushed after each request. Records include grids, prompts, ground truth, response text, scoring, usage, OpenRouter cost in USD and request latency. Elapsed time includes rendering but excludes local preflight. Missing provider prices are marked unknown. `runs/` is ignored by Git. Run offline tests with `uv run python -m unittest discover -s tests`.

## Checking for accidental words

Run `uv run word-search-bench dictionaries` once after updating from the old 20k lists. Every `--language` puzzle now requires these lists, even for custom targets. The generator checks every straight path in eight directions for exact matches of four or more letters in the selected language, including duplicate target occurrences. It retries placements, repairs filler and rescans before rendering. It fails rather than exporting an unchecked puzzle. A palindrome on one path counts once. Targets that necessarily contain another dictionary entry (e.g. FOREST contains REST) are rejected, even if both were requested. This favours shorter targets.

`uv run word-search-bench verify puzzle.json` checks the saved grid and answer coordinates against the current dictionary, not the JPEG. Add `--language en` for legacy files. Raw `--grid` and `--fill` rendering is not validated for words. Checks distinguish accents and do not cover shorter words, other languages or words missing from the list.

## Word lists and examples

`dictionaries` exports all distinct alphabetic entries of at least four letters in each supported alphabet from the downloaded [wordfreq 3.1.1](https://pypi.org/project/wordfreq/3.1.1/) data into `dictionaries/full/{en,fr,ru}.txt` in frequency order. The 100,000 most frequent entries per language are shuffled reproducibly into `dictionaries/{en,fr,ru}.txt` for target selection. Accidental-word detection still uses the full lists. Entries are uppercase and accent-preserving. These are corpus lists, not curated dictionaries: expect names, inflections and potentially sensitive words. Use `--words` for controlled content. The derived lists are under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); see [wordfreq's source credits and terms](https://github.com/rspeer/wordfreq#license) before redistribution.

`uv run -m scripts.examples` regenerates the baseline, lists and `evidence/preview.jpg` with five all-`c` grids, a supplied-grid render and three themed puzzles. It checks JPEG dimensions and reads each target back from the recorded solution. `evidence/` and `dictionaries/` are gitignored.
