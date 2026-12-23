# Benchmark results

The published corpus contains **12,195 trials**: 4,355 English, 3,920 Russian and 3,920 French. Each language has 26 matching profiles across both tasks. The totals also include Inkling counting and additional English profiles.

`astra-low-en` completes `astra-low-ru-fr`. `astra-medium-ru-fr` reuses the English medium baseline for comparison without duplicating it. `inkling-ru-fr` adds 300 counting trials: 120 usable, 179 invalid and one exhausted HTTP 429. Responses rejected before inference because of a key spending limit were resubmitted after the limit was raised, not counted as additional trials.

```sh
uv run word-eval leaderboard
uv run word-eval watch ensemble large-01 --results --once
uv run word-eval watch search-01 --results --once
```

These commands work on a fresh checkout, without an API key or local images. `ensemble` covers 7 sizes and `large-01` adds 8. Together they contain 1,200 letter-frequency trials (8 models × 2 reasoning efforts × 15 sizes × 5 puzzles). Pilot calls are excluded. The original study shared puzzles across models; later runs use independent samples. Do not treat comparisons across the combined corpus as paired.

`search-01` adds 840 English word-search trials: seven models, two efforts, six grid sizes and ten puzzles per size. The 32,760 planted words were checked against the full English dictionary in all eight directions; 16,464 run right and 16,296 run down. The test prompt gives neither the word count nor a length hint. Counts grow from 9 to 75 targets per puzzle, so larger grids also require longer answers.

All 840 requests finished ($11.7962; 24,741,353 tokens). Of 815 initially accepted answers, none changed score on replay. We recovered 21 answers with a single JSON object surrounded by commentary and one containing a hyphenated guess. Three remained invalid: two truncated responses and one list containing a multiword item. This increased the highest-scoring model’s recall from 82.24% to 83.67% without changing the winner.

The offline word parser accepts one unambiguous JSON object, including a fenced object surrounded by commentary. A hyphenated guess is scored literally, not split or silently repaired. `original_status` and `original_points` preserve the initial grade when replayed. Two or more competing lists are rejected. An invalid answer earns zero recall and no hallucination measurement. A valid empty list earns zero recall and adds no guesses to the hallucination rate. An incidental substring present in an allowed direction is neither a hit nor a hallucination.

`sol-en` contains only the four completed GPT-6.2 Sol jobs from `sol-astra-en`: 150 counting trials and 120 search trials. The 37 invalid counting responses were 18 abstentions and 19 invalid maps. All 120 search replies were usable. `astra-search-en` contains the two complete 60-trial Astra search jobs from that same run. `astra-count-en` adds the 150 Astra counting trials without duplicating any other panel. `search-48` adds 180 extension trials for the nine earlier search models. `sonnet55-mh-en` contains 290 fresh English trials at medium and high effort.

The three `glimmer-*-en` panels contain all 290 Muse Glimmer 1.5 trials ($7.42). High effort improved counting from 46.7% to 70.5% and six-size word search from 35.6% to 41.5%. At 48×54, seven of ten high-effort answers ended with `finish_reason=length`; recall averaged 5.6% versus 16.3% at medium effort. No application token cap was used.

The three `sonnet-*-en` panels include all 290 Sonnet 5.6 trials at low and medium effort. The provider reported `content_filter` on 60: three counting, 43 original search and 14 extension trials. These are unusable responses scored as zero, not evidence that the model misread the grid. No blocked responses were retried. Only the Sonnet jobs from `sonnet-helium-en` are included in these files.

### Sonnet 5.6 audit

All 290 requests returned HTTP 200 from Claude Platform on AWS. All 60 `content_filter` cases had native finish reason `refusal`, no answer text, and a provider message identifying Claude’s cryptanalysis classifier. No refusal was interpreted as an empty word list. Re-rendering from the stored grids reproduced all 290 local input JPEGs byte for byte. Independent scoring of the 171 usable JSON answers matched every published score. The other 59 responses were counting non-answers; none contained a recoverable letter tally. These transport checks used local records, not publicly exported raw responses.

| Original six search sizes | Usable | All trials | Usable only | 40×45 usable only |
|---|---:|---:|---:|---:|
| Low | 40/60 | 32.5% | 40.1% | 13.8% (3/10 usable) |
| Medium | 37/60 | 33.1% | 45.2% | 18.7% (4/10 usable) |

Both columns weight the six sizes equally. Filtering disproportionately affected larger grids. The usable-only comparison describes the surviving replies, not how the model would have scored on blocked puzzles. For counting, neither effort returned usable answers at every size, so no full-range conditional average is shown. Even on grids where all five medium replies were usable, counting dropped from 100% at 24×27 to 80% at 32×36 and 26.9% at 36×40.

The separate `sonnet56-ru-fr` panel recorded 39 filtered Russian responses and 54 filtered French responses (290 trials per language). All 93 filter messages mentioned cryptanalysis. A further 71 Russian and 76 French responses stopped normally but were unusable; these are not counted as classifier refusals.

### Matched Sonnet 5.5 check

`sonnet55-en` used the same 145 JPEGs, prompts, price ceilings, and low effort as Sonnet 5.6 low. Only the model ID changed. Sonnet 5.5 cost $1.83. No Sonnet 5.5 response had a native refusal or `content_filter`; 5.6 low had 30 (two counting, 20 original search, eight extension). On the 40 original search images where both returned usable answers, recall averaged 8.0% for 5.5 and 40.1% for 5.6, weighting the six sizes equally.

All 70 Sonnet 5.5 search replies were usable. For counting, 57 of 75 were unusable under the original rules, including 13 graded ambiguous. In a sensitivity check, accepting just the JSON object in 12 ambiguous answers with a single `frequency` key raised counting from 7.2% to 22.3%. That is not the leaderboard score: the official parser rejects potentially competing prose and JSON counts for every model. No raw responses or grades were changed.

## Static leaderboard

Open `docs/index.html` directly or serve `docs/` with a static file server. Keep the directory intact for bundled fonts and the grid gallery. GitHub Pages deploys `main` → `/docs`. The site reads only aggregate data from `docs/data.js`. The trial corpus and chart images live under `results/`.

### Billing coverage

The web leaderboard displays and sorts by reported USD only. Expand **Incomplete cost records** for a benchmark-wide breakdown. The affected-trial fraction is exact. The missing dollar share is estimated as `gap / (reported + gap)`. The attempt logs for the first 12,195 trials confirm one unpriced attempt per affected trial. For each, use the median positive charge of fully billed, single-attempt peers at the same model, effort, image profile, language, task and grid size. If none exist, pool sizes within that profile, language and task; if still unavailable, suppress the estimate. An interrupted generation may cost nothing or differ substantially from its peers. The estimate is neither a bill nor a budget reserve.

## Add another model

Follow the [operations guide](../AGENTS.md#add-a-profile) to add, run and verify a profile. One complete English effort needs `frequency-v1`, `search` **and** `search-large`. Check that no trial has already been exported under another run name. After execution:

```sh
uv run word-eval publish my-run
uv run word-eval leaderboard
uv run -m scripts.refresh          # Validate coverage and regenerate data + charts
uv run -m scripts.refresh --check  # Offline verification, no checkout writes
```

`publish` writes local files only. `leaderboard` discovers all published runs. Pass run names to restrict the comparison. `watch ... --results` prefers a local run to its published copy and never counts both.

## Format and aggregation

`v1/<run>/manifest.json` records job settings and prompts. Each job has one JSONL file, one row per trial/repetition, with the grid, truth, parsed answer when available, score (`points`), status, usage, cost and timing. Raw provider payloads, reasoning traces, API credentials and JPEGs remain local. `v1` is the file schema, not the prompt version.

Only compatible prompts, languages and task settings pool. Within each model, effort and image profile, repetitions of the same grid are averaged first, then distinct puzzles and then grid sizes, equally weighted. The 95% intervals resample puzzles within grids. Scores are withheld if a model lacks a grid size or has an unresolved observation. For the original Inkling high-effort 14×16 trial (seed 104), the pre-retry provider failure is scored as zero on read. The archived record retains `points: null`, `outcome: provider_error`, 9,098 tokens and the reported $0.00. Pending and retrying trials remain unscored. Later `retry_exhausted` outcomes are recorded as zero after retries; 49 such outcomes in `large-01` affect Inkling. `+ ?` means some charges were unavailable.

Word search reports target recall and the share of guesses hallucinated separately. The model details also show hallucinations per usable response. See [scoring rules](../docs/STUDY.md#scoring). The secondary 50/50 and Multi scores use Found and counting only. Live `watch --results` and `browse` show the absolute count labeled Hall./reply; `leaderboard` shows both the rate and count.
