# Word Search Bench

How large can a letter grid get before a vision model loses track? Word Search Bench tests models on photographed grids of increasing size, with two tasks:

- **Letter frequency:** Count each letter. The score is the percentage of letters counted exactly right.
- **Word search:** Find words left to right or top to bottom, without hints about their number or lengths. We report the percentage found and hallucinated words per usable reply.

## Published results

```sh
uv run word-eval leaderboard
uv run word-eval watch ensemble large-01 --results --once
```

Both commands work from the [Git results corpus](results/README.md) without an API key.

## Run an evaluation

Install [uv](https://docs.astral.sh/uv/) and Liberation Sans Bold. Put `OR_KEY=your_openrouter_key` in `.env`.

```sh
uv sync
uv run word-search-bench dictionaries  # Once, for word search only
uv run word-eval plan search-pilot
uv run word-eval prepare search-pilot demo
uv run word-eval execute demo --env .env --budget 5 --workers 2
```

`plan` shows the request count. `prepare` generates the puzzles locally. **Only `execute` spends money**; `--budget` is the USD budget for this run. Repeat the same command to resume unsent requests.

Use an ensemble like `search-pilot` or a single job like `flash1214:medium:search` (`model:effort:task`). Configure [models](jobs/models.json), [tasks](jobs/tasks.json) and [ensembles](jobs/ensembles.json) separately. `trials` generates different puzzles per grid size; `repetitions` repeats each puzzle.

## Check results

```sh
uv run word-eval watch           # Live progress and spend across runs (Ctrl+C to exit)
uv run word-eval watch demo --results  # Live grid scores (* = partial); add --effort high to filter
uv run word-eval watch demo --jobs     # Per-job progress; add --once for a snapshot
uv run word-eval browse          # List runs
uv run word-eval browse demo     # Inspect a running or completed evaluation
```

Select a job to see scores by grid size, then a trial to compare the model’s answer with the ground truth. Press **Enter** to refresh, **b** to go back, or **q** to quit.

Pass multiple run names to compare models on matching tasks. The viewer shows scores, 95% confidence intervals, cost, tokens, and latency. Transient failures get three retries before scoring zero. A dash means the job is incomplete or has unresolved errors. Images, prompts, and responses are saved under `runs/library/<run>/<job>/`.
