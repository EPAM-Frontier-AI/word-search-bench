# Eight-model study

Run from the repository root with `uv sync`, Liberation Sans Bold and the word lists (`uv run word-search-bench dictionaries`). `jobs/ensemble.json` fixes the models, two requested efforts, five independent puzzle seeds, grids and budget. Each model entry is `[JPEG width, max USD per million input tokens, max USD per million completion tokens]`. The provider is allowed to vary; the actual provider and resolved model are logged. OpenRouter accepting an effort is not evidence of equal reasoning budgets across vendors. Temperature is omitted for this study for compatibility.

## Monitoring (no API calls)

```sh
uv run -m scripts.report --watch --effort high
uv run -m scripts.report
COLUMNS=130 uv run -m scripts.report --detail
```

`runs/ensemble/ledger.jsonl` stores start and finish events keyed by stage, grid, seed, effort and requested model. Starts include the prompt, image name and ground truth. Finishes include request ID, provider, response, usage, latency, score and status. `--detail` adds a paired effort difference matrix, token statistics, sample SD/variance, cell intervals and secondary metrics. `*` denotes an incomplete cell. The main board ranks complete panels only. Monetary totals in the header include preflight; the table excludes it. The app shows reported USD, not outstanding reservations, in the leaderboard. Reasoning tokens are a subset of completion tokens, not an extra charge to add. P95 latency excludes local rendering and rate-limit backoff.

## Stages (paid)

`--env` points at a dotenv containing `OR_KEY`. Do not delete or move the ledger, or run other paid commands against the same budget. Start each stage once. `scripts/finish_stage.py` can run while the stage is in flight: it waits for the file lock, then fills unsubmitted cases and retries rate limits or transient HTTP 5xx errors in up to three passes. It never repeats invalid model answers. A crash with a start but no finish requires manual reconciliation; do not assume such calls were free.

```sh
uv run -m scripts.study pilot --env .env
uv run -m scripts.study frequency --env .env
uv run -m scripts.finish_stage frequency --env .env
# Review runs/ensemble/selection.json, copy the three grids to `words` in jobs/ensemble.json.
uv run -m scripts.study words --env .env
uv run -m scripts.finish_stage words --env .env
```

Each stage snapshots its config and caches JPEGs in `runs/ensemble/`. All models see the same puzzle for a given grid and seed. Pilot: one 11×12 frequency case per model/effort, seed 100, excluded from all scores. B: 560 cases. C: 240 cases. `scripts/finish_stage.py` saves a text report after the stage is fully scored. C is deliberately gated on review of B.

The local scheduler serializes writers with `flock`. Neither runner sends token limits. The `reasoning` object contains effort only. Provider defaults and capacity limits can still apply. For dollar accounting only, the scheduler looks up the model's published output capacity in the OpenRouter catalog, adds cost headroom for one image and the prompt, and reserves 125% of that estimated cost. It waits for outstanding reservations to settle if necessary. No local read deadline cuts off generation. The `prior_spend` amount carries forward the deleted experiment's charges against the same $30 budget. This is an estimate, not a provider-enforced account limit. OpenRouter `provider.max_price` caps the token rates. Unknown costs retain their reservation except for rejected HTTP 429 calls. The runner stops submitting if its projected total exceeds $30, the configured lower limit, a response exceeds its reservation, or too many provider failures accumulate. No tools or search are enabled.

## Image profiles

Native source is 4096×3072. Resolution is fixed per model, not swept. These are **input** profiles, not claims of measured internal resolution. Source and pricing checks: [OpenRouter catalog](https://openrouter.ai/api/v1/models), [OpenAI](https://developers.openai.com/api/docs/guides/images-vision), [Claude](https://platform.claude.com/docs/en/build-with-claude/vision), [DeepSeek](https://api-docs.deepseek.com/guides/vision/), [GLM](https://docs.z.ai/guides/vlm/glm-5.3-flash), [Inkling](https://thinkingmachines.ai/model-card/inkling-2-mini/).

| Models | Input | Rationale |
|---|---:|---|
| DeepSeek Flash, Flash 1214 | 1536×1152 | Near the documented ~1300² pixel / 1,024-token cap. Both stages use this profile. |
| Haiku 5.5 | 2176×1632 | Fits high-resolution limits (2,576 long edge, 4,784 visual tokens). |
| Luna, Terra | 4096×3072 | Native with `detail: original`; 12,288 32px patches before provider processing. |
| GLM, Inkling, Qwen | 4096×3072 | Native fallback; exact effective limit for these routes unverified. |

## Scoring

- **B**: exact letter count accuracy over the union of nonzero predicted and actual letters. Secondary soft score = twice the sum of per-letter minima divided by the sum of both histograms. This measures visual recognition **and** counting, not eyesight alone.
- **C**: word-set F1, secondary recall. Each new word-search study draws fresh dictionary targets, varying by trial and grid size. `cells_per_word` controls density (default 24 cells per target, rounded to nearest, minimum one). A random study salt is saved for resumption. Lengths mix 4–7 letters. Strict exclusion against the full English list; the prompt gives only the number of targets, not the words. Scoring is by spelling, not coordinates. The generic runner's per-request `score` is recall; the ensemble report computes F1 from hits, extras and truth.
- For word search, exclude 5×6 because it is too small for a useful collection of words. `scripts/select_grids.py` chooses the last consecutive eligible B size with median model–effort accuracy ≥90% (or the smallest if none), leaving two larger options. Hard is the first size at least two steps above easy with median ≤50%, otherwise the largest. Middle maximizes between-panel SD strictly between those sizes. Same three sizes for every model. These are exploratory, data-selected levels.
- Each task is an unweighted mean of grid means. Composite is 50% B and 50% C. G90/75/50 are the largest consecutive **tested** grids meeting each cutoff from the smallest onward. Invalid model outputs, including truncation, score zero. Provider failures are not model errors and block a complete score.
- 95% percentile intervals use 10,000 bootstrap draws of five trials with replacement within each grid, paired across models/efforts. High-minus-medium intervals use paired differences. The five puzzles estimate input variation, not repeat-inference variability. Small samples and adaptive grid selection limit interpretation. A degenerate cell interval does not prove certainty.
