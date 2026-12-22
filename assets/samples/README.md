# Sample inputs

[Browse every size and language](https://epam-frontier-ai.github.io/word-search-bench/grids.html) · [Original JPEG files](../../docs/samples/)

The full gallery contains 15 counting and seven search grids each in English, Russian and French. It uses the first prepared DeepSeek Flash 1214 high-effort puzzle at each size. Open `docs/grids.html` offline, or rebuild from the local run library with `uv run -m scripts.grid_samples`.

These are the original 1536×1152 JPEGs sent to DeepSeek V4.1 Flash 1214 at high reasoning effort. Click an image to inspect it at full resolution. Sizes are rows × columns.

## Letter frequency

| 5×6 · 30 letters | 18×20 · 360 letters | 112×126 · 14,112 letters |
|---|---|---|
| [![5×6 grid](frequency-5x6.jpg)](frequency-5x6.jpg) | [![18×20 grid](frequency-18x20.jpg)](frequency-18x20.jpg) | [![112×126 grid](frequency-112x126.jpg)](frequency-112x126.jpg) |

[First two trials](../../results/v1/ensemble/deepseek-deepseek-v4.1-flash-1214.high.letter_frequency.jsonl) (lines 1 and 21) · [Largest grid](../../results/v1/large-01/flash1214.high.frequency-large.jsonl) (line 36)

## Word search

The [18×20 puzzle](search-18x20.jpg) in the main illustration contains 15 targets (line 11 in the answer file below). Regenerate the annotated image with `uv run -m scripts.task_examples`.

| 18×12 · 9 targets | 24×27 · 27 targets | 40×45 · 75 targets |
|---|---|---|
| [![18×12 grid](search-18x12.jpg)](search-18x12.jpg) | [![24×27 grid](search-24x27.jpg)](search-24x27.jpg) | [![40×45 grid](search-40x45.jpg)](search-40x45.jpg) |

[Answer keys and model predictions](../../results/v1/search-01/flash1214.high.search.jsonl) (lines 1, 21 and 51)
