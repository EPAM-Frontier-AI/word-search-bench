# Operating Word Search Bench

Work from the repository root with `uv sync --locked` (Python version in `.python-version`). The published corpus is `results/v1/`. It is sufficient for offline analysis, tests and site builds; do not submit inference to reproduce a chart. Read [the protocol](docs/STUDY.md) and [publication notes](results/README.md) before changing scoring.

## Inspect before spending

```sh
uv run word-eval leaderboard                  # published results only
uv run word-eval watch --once                # local execution state
uv run -m scripts.refresh --check            # validate v1 coverage and compare generated outputs
```

- Check `git status -sb`, existing manifests and `runs/library/` before adding jobs. Match model ID, effort, image width/detail, task, language, prompt version and grids. Reuse completed panels. A catalog entry is a plan, not evidence that a run is missing.
- Ask for explicit spend approval. `--budget` is per run, not an account limit. Count all attempts including failures, outstanding reservations and unknown charges across active runs. Never treat missing billing as free. Do not reuse a previous study's authorization.
- Keep `OR_KEY` in an ignored `.env` or pass an external file with `--env`. Never log credentials or commit `.env`, `runs/`, raw responses, reasoning, dictionaries or evidence. Use only intentionally selected public sample images.

## Add a profile

1. Check that the provider supports image input and the requested efforts. Add an alias to `jobs/models.json` with the exact OpenRouter ID, fixed image profile and current input/output USD per million ceilings. Add a display label in `scripts/charts.py` if needed. `none` omits reasoning entirely. **Never set generation token ceilings, reasoning budgets or inference read deadlines.**
2. Add an ensemble in `jobs/ensembles.json` using existing `jobs/tasks.json` keys. For one new English profile the entry looks like:

   ```json
   "new-en": [{"models": ["alias"], "efforts": ["high"], "tasks": ["frequency-v1", "search", "search-large"]}]
   ```

   | Language | Counting (75) | Search (60 + 10) |
   |---|---|---|
   | EN | `frequency-v1` | `search`, `search-large` |
   | RU | `frequency-ru-v1` | `search-ru`, `search-large-ru` |
   | FR | `frequency-fr-v1` | `search-fr`, `search-large-fr` |

   One effort × one language = 145 trials, including 48×54. `frequency` is a different prompt; `search` alone gives only six sizes. Do not mix protocol changes into v1. Keep profiles separate across efforts, even when comparing languages. Use fresh puzzles unless explicitly matching inputs.
3. Install Liberation Sans Bold for rendering. Generate local dictionaries once if needed. Choose an unused run name; keep panels independently publishable. `prepare` saves resolved jobs and inputs, not just a pointer to the current catalog.

   ```sh
   uv run word-search-bench dictionaries
   uv run word-eval plan new-en
   uv run word-eval prepare new-en new-en-01
   ```

   Verify counts, language, prompt, JPEG dimensions and request settings before **paid execution**. Set `BUDGET_USD` to the approved run allocation, not the total account balance.

   ```sh
   uv run word-eval execute new-en-01 --budget "${BUDGET_USD:?set approved allocation}" --workers 2 --env .env
   ```

## Monitor and recover

- `uv run word-eval watch new-en-01 --once` reports progress; use `--jobs` or `--results` for details. `uv run word-eval browse new-en-01` inspects local cases. A live monitor does not wake an assistant. If asked for active checks, wait and inspect at the requested interval; do not claim unattended wake capability.
- Check the worker, output timestamps and socket activity before declaring a stall. Long generations can be healthy. Do not launch another worker for the same run. Never delete a pending record: after a disconnect, reconcile the provider outcome and cost before any resubmission. Preserve original attempts and reservations.
- Resume an idle run with the **same** `execute` command, run name and budget, not a new `prepare`. `--only-model` takes the full ID, `--only-task` the type (`letter_frequency` or `word_search`); both filter dispatch, not accounting. Check the whole run after a filtered exit. A budget guard can stop work before reported spend reaches the cap. Do not bypass it or change allocations without approval.
- Infrastructure retries are automatic (initial attempt + three retries). Do not replay incorrect, filtered, invalid or exhausted answers. Investigate permanent errors before publication. `runs/` helpers are machine-local history, not portable entry points.

## Publish and verify

1. Confirm all expected trials are terminal, including the 48×54 extension, and review errors, usage and billing. `publish` exports an entire run and refuses overwrites. Never republish a mixed run whose panels were exported separately (notably `sol-astra-en` and `sonnet-helium-en`). Never hand-edit archived trials.
2. Export locally, regenerate the site and charts, then check them:

   ```sh
   uv run word-eval publish new-en-01
   uv run -m scripts.refresh
   uv run -m scripts.refresh --check
   uv run python -m unittest discover -s tests
   uvx ruff check --no-cache src tests scripts
   git diff --check
   ```

   `scripts.refresh` checks the standard trial totals and grid coverage; it does not prove that inputs are unique. Review the new manifest and JSONL against local outputs. An intentional replication or new protocol needs a separate aggregation decision. Update narrative totals and comparisons manually. Gallery regeneration (`scripts.grid_samples`) requires the original local JPEGs and is **not** part of routine refresh.
3. Open `docs/index.html` locally. Check task totals, dashes vs zeros, sorting, language/effort filters, details and the grid gallery on desktop and mobile. Stage only intended source, docs, `results/v1/<run>/`, `results/charts/` and `docs/data.js`. Inspect `git diff --cached --stat` and `git diff --cached --check` before committing.
4. When authorized, push `origin main`. Pages deploys from `main:/docs`. Verify the latest build commit and status with `gh api repos/EPAM-Frontier-AI/word-search-bench/pages/builds/latest --jq '{commit,status}'`, then verify the [live leaderboard](https://epam-frontier-ai.github.io/word-search-bench/) data. Keep the repository public.
