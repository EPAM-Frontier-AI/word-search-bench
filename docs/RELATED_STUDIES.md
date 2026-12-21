# Related studies and benchmark design

**Draft research question:** As a letter grid grows, how quickly do vision models lose accuracy at counting letters and discovering words, and what does additional reasoning buy in accuracy, time and cost?

## Closest prior work

| Study | What the model does | What it means for our design |
|---|---|---|
| [Stuck in the Matrix](https://arxiv.org/abs/2510.20198) (§3.4, Fig. 13) | Given a word and a **text** grid, return its coordinates. The sweep covers 5×5 to 100×100, lengths 3, 6 and 9, and eight directions, with partial coordinate credit. | Grid-size scaling is established prior art. Our input is an image, and the model must infer the target words rather than localize a supplied one. |
| [PuzzleBench](https://arxiv.org/abs/2504.10885) (Word Search task description) | Identify specified words in 512×512 images with 3×3 to 9×9 grids and horizontal or vertical placement. | A direct precedent for visual grid difficulty. We use forward horizontal and vertical placement, but score discovery without specifying the target words. |
| [Polaris-Bench](https://arxiv.org/abs/2605.09883) (Fig. 24; [project](https://google-deepmind.github.io/polaris-bench/)) | Count adjacent-cell paths spelling a given word from a specified start, across different geometries. | Tests sensitivity to layout. Our paths are straight, and we vary grid density within one photographic template. |
| [Unreasonable Benchmark](https://huggingface.co/datasets/unreasonablebenchmark/unreasonable-benchmark) (question 17) | Return all valid words of five or more letters in an image, in eight directions, without a supplied list. | A close precedent for **undirected visual word discovery**. The distinguishing question is how to generate, validate and score repeated trials across difficulty levels. |
| [KOR-Bench](https://arxiv.org/abs/2410.06526) (Word Search example) | Find multiple supplied words in a text matrix under explicit rules. | A precedent for multiword search; useful as a directed-search control. |

Related but different objectives: [PUZZLED](https://arxiv.org/abs/2508.01306) uses clues and hidden words to reconstruct masked instructions; [LongReasonArena](https://arxiv.org/abs/2508.19363) studies backtracking in adjacent-cell search. [Character-level structure in subword models](https://aclanthology.org/2023.findings-acl.770/) concerns text representations. [BOPRO](https://proceedings.iclr.cc/paper_files/paper/2025/hash/a79237d6c47feef24c1df723cb41f674-Abstract-Conference.html) and [MiGrATe](https://arxiv.org/abs/2508.08641) study semantic guessing rather than spatial search.

## What sets this study apart

**Proposed contribution:** a repeatable way to compare how two different tasks on dense, photograph-like letter grids degrade with size, and how those curves change with reasoning effort and inference cost. We are not claiming the first visual word search, the first open-ended word search, or the first grid-size sweep.

- **Letter frequency:** report a histogram of the grid. Score the fraction of exact counts over letters present in the truth or predicted with nonzero counts. This tests aggregation as well as recognition.
- **Word discovery:** the prompt gives directions, not target words, counts or lengths. Score the fraction of targets found and hallucinated guesses per reply. A generator checks all eight directions against a larger exclusion dictionary and rejects unintended matches, including duplicate occurrences. This guarantee applies only to that dictionary and its four-letter minimum.
- **Scaling and economics:** report per-size scores, uncertainty across puzzles, completion rates, tokens, latency and cost. The 112×126 upper bound belongs to the **letter-frequency** configuration, not a completed word-search result. Image resolution is fixed per model, not independently swept.

See [study protocol](STUDY.md) for the original experiment and [job catalog](../jobs/) for current configurations. Keep results from different protocols separate.

## Weaknesses and proposed controls

| Risk | Smallest useful change | What we could conclude |
|---|---|---|
| More cells also means fewer pixels per letter. A wrong histogram does not identify an OCR failure. | Near each model’s decline, run the **same underlying grid** as an image and as exact row-delimited text, in separate requests with the same scoring. | A text advantage suggests an image-input penalty. Failure in both conditions points to a bottleneck beyond image reading. Neither proves a specific internal mechanism. |
| Constant word density increases both search area and the number of answers required. | Compare a fixed target count across sizes against the existing density rule. Match the target-length distribution and record actual word count and occupied cells. | Distinguishes the effect of increasing search area from the added burden of returning more answers. |
| A finite vocabulary can reject plausible discoveries and disproportionately exclude long words. | Version the target and exclusion lists. Publish eligible and sampled counts by length, and audit a sample of unmatched predictions against the grid. | Quantifies how much performance depends on vocabulary and generator choices. |
| Truncations and malformed answers can resemble a visual collapse. | Report valid-response rate, accuracy conditional on valid output, and end-to-end score side by side. Keep transport failures separate. | Shows whether a decline comes from bad answers or failure to produce an answer. |
| Five puzzles per cell can produce misleadingly narrow intervals. Selecting sizes on the same results adds bias. | Treat the first sweep as exploratory. Confirm selected sizes on fresh puzzles; average repeated calls per puzzle before resampling. Pair comparisons only where the underlying puzzle is actually shared. | Estimates performance on new puzzles without treating repeated calls as independent evidence. |

**First decision:** keep the main sweep as an end-to-end benchmark. Add a small image-versus-text control at the last strong and first weak grid size for selected models before describing a failure as a *visual* limit. If both formats fail, a directed-search control can test whether providing the target words helps.
