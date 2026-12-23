# Word Search Bench

Around Christmas, a café gave me a word search to pass the time while I waited for my order. I tried it on ChatGPT and Claude. They did surprisingly well, finding 10–12 words out of 16. How many more letters could I fit on the page before they started to struggle? Would they have trouble seeing the letters, keeping track of them, or spotting the words?

I built this benchmark to find out. It reminds me of the eye chart at the doctor’s office. But on an eye chart you only have to read a line. On a word search you have to scan the whole page, remember what you’ve seen and keep looking. That gave me two ways to test the same photograph:

- **Letter frequency:** Count each letter. The score is the percentage of letters counted exactly right.
- **Word search:** Find words left to right or top to bottom, without hints about their number or lengths. We report the percentage of targets found and the percentage of guesses absent from the grid.

[![Two benchmark examples: all six occurrences of F highlighted on the left; WOBBLY, OPAQUE and FIND highlighted on the right.](assets/samples/tasks.jpg)](assets/samples/README.md)

Highlights show sample answers. Models see [unmarked grids](https://epam-frontier-ai.github.io/word-search-bench/grids.html). We redraw the letters on the café photo, keeping the paper, camera angle and lighting. As more letters fit on the page, each gets smaller and there’s more to process. The scores capture both effects.

**[Interactive leaderboard →](https://epam-frontier-ai.github.io/word-search-bench/)** · Select **Grid size** for a gallery of the table’s input sizes, a dimension to sort, or a model for confidence intervals, cost, tokens and latency. Also works offline: open `docs/index.html` in a browser.

## English results

**4,210 English trials** across two tasks, including 280 word searches at 48×54. Each cell is mean accuracy at one grid size. The overall score weights each size equally. The 95% bootstrap intervals reflect variation across puzzles. Compare rows within a task, not across tasks.

Read each pair of graphs left to right as grids get denser. The left graph averages complete effort settings within each model, then gives each model equal weight. The right follows the single model and effort with the best overall score, not a different winner at each size.

### Word search

**GPT-6.3 Astra at high effort found 95.3% of targets** across seven sizes (95% CI 94.7–95.9%). On the largest grids it found 91.9%, compared with 69.5% for GPT-6.2 Sol high. Astra high hallucinated 0.7% of guesses versus Sol high’s 0.2%, averaging grid sizes equally.

Fourteen models, 28 model/effort combinations, seven sizes and ten puzzles per size: 1,960 trials ($92.65 in reported charges, plus unknown charges). Grids contain 9 to 108 targets. **Hallucinated** measures the share of guesses absent from the grid. Lower is better. It is not the complement of **Found**, which measures the share of planted targets recovered. The 95 unusable replies scored zero for words found and were excluded from the hallucination average. These include [57 Sonnet 5.6 refusals](results/README.md#sonnet-56-audit) attributed to Claude’s cryptanalysis classifier and 29 truncated Muse Glimmer high replies.

For example, suppose **STONE** is planted and **STAR** is absent. A reply of `STONE, TONE, STAR, STAR` finds one target and makes **one hallucination**. `TONE` appears inside `STONE`, so it is neutral; `STAR` counts only once. Only left-to-right and top-to-bottom matches qualify. That is **1 of 3 distinct guesses, or 33.3% hallucinated**. We pool guesses within each grid size and average the seven rates equally. Empty lists contribute no guesses. If any size has no guesses, the rate is unavailable (–). Model details retain the absolute count per usable reply.

![Word search by grid size: model average and the overall leader](results/charts/trends-word_search-en-v1.png)

![Word-search recall by grid size, hallucination rate and cost](results/charts/word_search-en-v1.png)

**48×54 extension:** Gemini Helium high found 51.5% of the 108 targets per puzzle, compared with 41.3% at medium effort. All profiles now cover seven grids. Astra high scored 95.9% on the original six sizes and 95.3% across all seven.

### Letter frequency

Fifteen models, 30 model/effort combinations, five puzzles per size. **GPT-6.2 Sol at high effort averaged 80.9%** (95% CI 78.8–83.3%), including 13 unusable answers scored as zero. No model averaged more than 2% at 112×126. These are end-to-end scores: missing answers and exhausted retries can also cause a drop. Inkling had 49 trials that exhausted retries and one earlier provider failure at 14×16. All 50 count as zero, with reported charges included.

![Letter counting by grid size: model average and the overall leader](results/charts/trends-letter_frequency-en-v1.png)

![Exact letter-count accuracy across 15 grid sizes](results/charts/letter_frequency-en-v1.png)

**Sonnet comparison.** On 145 identical images at low effort, Claude Sonnet 5.5 received no classifier refusals, versus 30 for 5.6. Despite this, 5.6 found 32.5% of targets on the six original sizes versus 8.1% for 5.5. The strict counting parser penalized 5.5 for mixing prose tallies and JSON. [Matched results and parser sensitivity](results/README.md#matched-sonnet-55-check).

### Non-reasoning baseline

We sent GPT-4.1 the same tasks without a reasoning setting (`None` in the leaderboard). It counted **7.5%** of letter categories exactly and found **9.7%** of targets on the original six sizes, with 4.50 hallucinations per reply. On 48×54, it found just 2 of 1,080 planted words and returned eight empty lists in ten trials. The comparison spans model generations and image processing, so it does not isolate the effect of reasoning.

### Both tasks at a glance

Astra high narrowly leads the combined view (83.0%) over Sol high (82.4%). On the original six search sizes their order reverses: Sol high scored 83.6% versus Astra high’s 83.3%. Astra high found more words but scored 70.6% on counting (95% CI 69.2–71.9%), about 10 percentage points behind Sol. Claude Haiku 5.5 at high effort counted 57.3% of letter categories correctly but found only 14.3% of the hidden words. GPT-6.1 Terra at high effort found 80.9% but counted fewer than half the letter categories exactly right. The two tasks reward different skills.

![Counting and search scores side by side, sorted by their equal-weight mean](results/charts/overview-en-v1.png)

The **50/50 column is a secondary summary**: the mean of the two unrounded task scores for the same model, effort and image settings. Only complete results on both tasks qualify. It gives no extra weight to counting for having more grid sizes and does not include hallucinations or cost.

## English, Russian and French

Open **Languages** on the [leaderboard](https://epam-frontier-ai.github.io/word-search-bench/) to compare English, Russian and French side by side. **Multi**, the default ranking, averages the three language scores, each weighted 50/50 between tasks. **Spread** is their population standard deviation in percentage points: lower means more consistent, not necessarily more accurate. For example, 80%, 70% and 60% give 70% Multi and 8.2 pp Spread. Both metrics require all six scores at the same effort. Dashes indicate unavailable results, not zeros.

Across **12 models tested on both tasks in all three languages**, English had the highest average on both tasks. The gap was larger for word search: 12.5 percentage points over Russian and 16.4 over French. Each language contributes 3,480 trials to this comparison: 1,800 counting puzzles and 1,680 word searches. Select a score to see the full grid-by-grid results.

| Language | Letter counting | Word search |
|---|---:|---:|
| English | [45.2%](results/charts/letter_frequency-en-v1.png) | [35.5%](results/charts/word_search-en-v1.png) |
| Russian | [38.8%](results/charts/letter_frequency-ru-v1.png) | [23.0%](results/charts/word_search-ru-v1.png) |
| French | [37.0%](results/charts/letter_frequency-fr-v1.png) | [19.1%](results/charts/word_search-fr-v1.png) |

These averages weight the 24 shared model/effort profiles equally, reusing their English results. They exclude Helium (English only), Inkling (counting only) and Astra (medium/high in English, low in Russian and French). Unusable replies, including refusals, score zero. The puzzles are independent, and the alphabets, dictionaries and tokenization differ. These results do not isolate script recognition. [Comparison protocol](docs/STUDY.md#language-comparison)

## Explore the data

Explore the [published trials and scoring details](results/README.md) without an API key:

```sh
uv run word-eval leaderboard
uv run word-eval watch ensemble large-01 search-01 sol-en --results --once
```

## Run an evaluation

Install [uv](https://docs.astral.sh/uv/) and Liberation Sans Bold. This example is a six-size pilot, not a full leaderboard submission. For a new model, the seven-size search protocol, recovery and publication, follow the [operations guide](AGENTS.md).

```sh
uv sync --locked
uv run word-eval plan search-pilot     # Two models, 120 requests
uv run word-search-bench dictionaries  # Once, for word search only
uv run word-eval prepare search-pilot demo
```

For paid inference, put `OR_KEY=your_openrouter_key` in an untracked `.env` file. The example budget is not a cost estimate or a guarantee of completion.

```sh
uv run word-eval execute demo --env .env --budget 5 --workers 2
```

`plan` shows the request count. `prepare` generates the puzzles locally. **Only `execute` spends money**; `--budget` is the USD budget for this run. Repeat the same command to resume unsent requests after the worker stops. Reconcile any pending requests first. To resume just one model, add `--only-model anthropic/claude-sonnet-5.6` with the relevant OpenRouter ID. The budget still includes all jobs in the run.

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
