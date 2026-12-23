# Word Search Bench: protocol and reproducibility

## Configuration and monitoring

All new evaluations use `word-eval` and one catalog: [models](../jobs/models.json) define the OpenRouter ID, image width, detail setting and price ceilings; [tasks](../jobs/tasks.json) define grids, trials, repetitions and puzzle generation; [ensembles](../jobs/ensembles.json) group jobs. See the [quick start](../README.md#run-an-evaluation) and [operations guide](../AGENTS.md). The following counting plans reproduce the original eight-model roster and dimensions, not the published v1 prompt.

```sh
uv run word-eval plan counting-original   # Seven grid sizes, 560 requests
uv run word-eval plan counting-large      # Eight larger sizes, 640 requests
uv run word-eval plan counting            # All fifteen sizes, 1,200 requests
uv run word-eval watch                    # Live progress, no inference
uv run word-eval watch large-01 --jobs --once
uv run word-eval browse large-01
```

`watch` reports finished trials, pending requests, invalid answers, errors and reported costs. It excludes imported copies to avoid double counting. It counts each logical trial once, even after retries. A pending record in an idle run needs investigation before resuming. Use `--once` for noninteractive output. Quitting the monitor does not stop the workers.

Each new run saves the resolved job configuration and trial inputs under `runs/library/`. The USD budget applies to one run, not to the account or other runs. The scheduler reserves dollars for outstanding calls at the configured price ceilings, with 25% headroom. It prices input and output separately, respecting the provider's advertised context and output capacities. After observing a job's usage, it allows twice that job's peak prompt size for its fixed image and prompt. This is a spending estimate, not a provider-enforced cap. Existing reservations are not reduced in flight. The API request sets reasoning effort unless the profile uses `none`. It sets no token limits or generation deadline. Provider defaults still apply. Temperature is omitted. The actual provider can vary; identical effort names do not imply identical reasoning budgets.

## Original study and reproducibility

The first study's `runs/ensemble/` directory contains its own frozen `frequency.json`, `pilot.json`, images and append-only `ledger.jsonl`. No editable job definitions are needed to read it. The 16 pilot calls count toward progress and spend, but not accuracy. The 560 scored cases used five shared grids per size across model/effort combinations. Current runs instead generate independent puzzles per job. `counting-original` recreates the dimensions and trial counts, not the exact inputs or original prompt. Use `MODEL:EFFORT:frequency-v1` to extend the published 15-size matrix with its original prompt.

```sh
uv run -m scripts.report --detail           # Original paired heatmaps and reasoning gains
uv run -m scripts.audit_frequency ensemble large-01
uv run word-eval import-study archive        # Optional read-only snapshot for browse
```

The historical report retains its original scoring protocol. The audit replays raw responses using the current parser without rewriting results. The library groups scores by task settings and frequency prompt version.

## Image profiles

Resolution is fixed per model, not swept. These are input profiles, not measured internal resolutions. Sources: [OpenRouter](https://openrouter.ai/api/v1/models), [OpenAI](https://developers.openai.com/api/docs/guides/images-vision), [Claude](https://platform.claude.com/docs/en/build-with-claude/vision), [DeepSeek](https://api-docs.deepseek.com/guides/vision/), [GLM](https://docs.z.ai/guides/vlm/glm-5.3-flash), [Inkling](https://thinkingmachines.ai/model-card/inkling-2-mini/).

| Models | Input | Rationale |
|---|---|---|
| DeepSeek Flash 0910, Flash 1214 | 1536×1152 | Near the documented ~1300² pixel / 1,024-token cap. |
| GPT-4.1 | 4096×3072 | Native input, `detail: high` with provider resizing. Non-reasoning baseline: `none` in the tables, no reasoning parameter sent. |
| Gemini Helium | 4096×3072 | Native with `detail: high`. |
| Muse Glimmer 1.5 | 4096×3072 | Native fallback. |
| Haiku 5.5, Sonnet 5.5 and 5.6 | 2176×1632 | Fits high-resolution limits (2,576 long edge, 4,784 visual tokens). |
| Luna, Terra, Sol, Astra | 4096×3072 | Native with `detail: original`. |
| GLM, Inkling, Qwen | 4096×3072 | Native fallback; exact effective limits unverified. |

## Larger search grids

`word-search-large` adds 48×54 to the six English search sizes, following the counting grid sequence. The grid keeps the 8:9 aspect ratio of 40×45 and has 2,592 cells, a 44% increase. At one target per 24 cells that means 108 targets. This size was selected after seeing the first six. The historical `search-48` run extended nine models at two efforts (180 requests). The standard comparison now uses **all seven sizes**. For a new English profile, combine `search` with `search-large`; for a six-size profile, run only the missing extension. Six-size figures in the historical notes are not current leaderboard scores.

## Matched Sonnet comparison

`sonnet55-en` uses low effort. For the refusal audit, the study reused all 145 Sonnet 5.6 low JPEGs and prompts, changing only the model ID. A fresh `prepare` creates new puzzles instead. Report native refusals separately from abstentions and wrong answers. Never retry a refusal.

`sonnet55-mh-en` adds fresh English puzzles for Sonnet 5.5 at medium and high effort (290 calls). Only the low-effort comparison uses matched images.

## DeepSeek Flash versions

The leaderboard label **0910** identifies the undated API ID `deepseek/deepseek-v4.1-flash`. The [OpenRouter model catalog](https://openrouter.ai/api/v1/models) lists its canonical slug as `deepseek/deepseek-v4.1-flash-20260910` (September 10, 2026). October 17 (`-1017`) and December 14 (`-1214`) have separate API IDs. The label describes the catalog entry, not independent verification of each provider’s weights.

## Language comparison

`uv run word-eval plan multilingual-core` combines `russian-core` and `french-core` (1,450 calls each). Both cover Qwen, GLM, Haiku, Luna and Flash 1214 at medium and high effort, with 15 counting sizes and seven search sizes including 48×54. The existing English results serve as the baseline. No English replication is included. `flash-ru-fr` adds the undated `deepseek/deepseek-v4.1-flash` for Russian and French (580 calls), separately from Flash 1214. `multilingual-next` adds 3,780 calls across Terra, Sol, GPT-4.1, Glimmer, Sonnet 5.5, Sonnet 5.6 and Inkling (counting only). Each uses the same efforts and tasks as its English profile. `astra-low-ru-fr` and `astra-low-en` cover Astra low (290 + 145 trials). `astra-medium-ru-fr` adds only the 290 Russian and French trials at medium effort, reusing the English medium results from `astra-count-en`, `astra-search-en` and `search-48`. Never mix effort levels to fill a language gap. Helium is English-only. Plan commands do not submit requests.

For language comparisons, restrict the published English data to matching profiles and completed grid sizes. Compare English, Russian and French side by side for each task, grid size, model and effort, with equal trial counts. Report changes in percentage points, hallucinations separately and unusable reply counts. Use independent puzzles, not paired differences. Instructions stay in English; the search prompt names the target language. Russian uses 33 letters including Ё, English 26. Alphabet size, dictionary composition, tokenization and letter shapes all change together, so differences cannot isolate script recognition.

## Scoring

- Letter frequency: exact count accuracy over the union of actual letters and nonzero predictions. The original study also reports twice the sum of per-letter minima divided by the sum of both histograms. This measures recognition and aggregation, not eyesight alone.
- Word search: seven sizes from 18×12 to 48×54, with ten independent puzzles per size. The historical `word-search` ensemble covers only the first six. Words run only left to right or top to bottom. The prompt discloses neither the word count nor the length range. Configure `word_lengths` and either `cells_per_word` or `word_count` explicitly. The generator still excludes extra dictionary entries of four or more letters in eight directions.
- Report planted words recovered (Found) and guesses absent from permitted lines (Hallucinated) separately. Deduplicate within each reply, ignoring case but preserving accents. For each size, divide total absent guesses by total guesses from usable replies, including unplanted real substrings in the denominator. Average the seven rates equally. If any size has no guesses, report no rate. Empty lists and broken replies score zero Found and contribute no guesses. The secondary absolute count per usable reply includes empty lists as zero and excludes broken replies.
- Found and counting average repetitions within puzzles, then puzzles within grids, then grid means. Invalid model answers score zero without retries. Transient network, HTTP 408/425/429/5xx and provider generation failures get up to three retries with exponential backoff and jitter. Each attempt counts against the same budget. After four failed attempts, `retry_exhausted` is counted as one zero and remains visible as an infrastructure error. Unresolved billing and permanent request errors still pause execution. Check answer rate and accuracy on parsed answers separately.
- The secondary overview averages the two unrounded task scores within a language for matching model, effort, width and detail. A missing grid or unresolved score excludes that profile. The overview does not adjust for guessing, hallucinations or cost.
- Multi averages the EN, RU and FR 50/50 scores for the same profile. Spread is their population standard deviation in percentage points. Both require all six task scores. Spread measures consistency and does not change the default ranking.
- Confidence intervals use 10,000 bootstrap draws resampling puzzles within grids. The historical paired effort intervals rely on shared inputs. Small samples and adaptive grid selection limit interpretation; a degenerate interval does not imply certainty.
- `scripts.select_grids` suggests three common word-search dimensions from the original frequency results. It chooses the largest consecutive eligible grid with median accuracy ≥90%, then the first grid at least two steps larger with median ≤50% (or the largest), and the intermediate grid with greatest dispersion. This is exploratory and does not change the catalog.
