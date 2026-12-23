"""Regenerate the README scorecards from the published corpus, without inference."""

import json
from functools import cache
from pathlib import Path
from statistics import mean

from PIL import Image, ImageDraw, ImageFont

from word_search_bench.corpus import (
    CORPUS,
    estimate,
    hallucination_rate,
    merge,
    samples,
)

NAMES = {
    "gpt-4.1": "GPT-4.1",
    "claude-sonnet-5.5": "Claude Sonnet 5.5",
    "claude-sonnet-5.6": "Claude Sonnet 5.6*",
    "gemini-helium": "Gemini Helium",
    "muse-glimmer-1.5": "Muse Glimmer 1.5",
    "gpt-6.2-sol": "GPT-6.2 Sol",
    "gpt-6.3-astra": "GPT-6.3 Astra",
    "gpt-6.1-terra": "GPT-6.1 Terra",
    "gpt-6-luna": "GPT-6 Luna",
    "deepseek-v4.1-flash": "DeepSeek V4.1 Flash 0910",
    "deepseek-v4.1-flash-1214": "DeepSeek V4.1 Flash 1214",
    "claude-haiku-5.5": "Claude Haiku 5.5",
    "glm-5.3-flash": "GLM 5.3 Flash",
    "qwen4-35b-a3b": "Qwen4 35B A3B",
    "inkling-2-mini": "Inkling 2 Mini",
}
SCALE = 2
INK = "#141a31"
MUTED = "#566078"
PAPER = "#f5f7fc"
INDIGO = "#394ac3"
EMBER = "#b23c22"
PALETTE = {
    "search": [
        "#f5f6fc",
        "#e5eafd",
        "#d0dafa",
        "#b4c5ff",
        "#95abff",
        "#8294ef",
        "#5669d3",
        "#4053c3",
        "#3243ae",
        "#263694",
        "#172675",
    ],
    "count": [
        "#faf6f4",
        "#ffede4",
        "#ffdccb",
        "#ffc5ab",
        "#ffa47e",
        "#f38c66",
        "#ca5735",
        "#b84127",
        "#a33220",
        "#872719",
        "#691e16",
    ],
}


@cache
def font(size, bold):
    weight = "SemiBold" if bold else "Regular"
    return ImageFont.truetype(f"docs/fonts/IBMPlexSans-{weight}.woff2", size * SCALE)


def chart(models, search, trend_path=None):
    grids = sorted(set().union(*models.values()), key=lambda g: g[0] * g[1])
    title = "Word search" if search else "Letter frequency"
    metric = "Targets found" if search else "Letter counts exactly right"
    ranked = []
    for (model, effort, width, detail), panels in models.items():
        score, ci = estimate(panels, grids)
        rows = [r for group in panels.values() for r in group]
        spent = sum(r["usd"] or 0 for r in rows)
        incomplete = any(r["unknown_cost"] or r["usd"] is None for r in rows)
        extra = hallucination_rate(panels, grids) if search else None
        cells = []
        for grid in grids:
            group = panels.get(grid, [])
            if not group or any(r["points"] is None for r in group):
                cells.append(None)
            else:
                cells.append(mean(map(mean, samples(group).values())))
        ranked.append(
            (
                score,
                model.split("/")[-1],
                effort,
                ci,
                extra,
                cells,
                f"${spent:.2f}" + ("+" if incomplete else ""),
                sum(r["status"] != "ok" for r in rows),
            )
        )
    ranked.sort(key=lambda r: -1 if r[0] is None else r[0], reverse=True)
    if trend_path and any(r[0] is not None for r in ranked):
        trends(grids, ranked, search).save(trend_path)
    left = 362
    cell = max(62, (1050 if search else 1130) // len(grids))
    end = left + cell * len(grids)
    width = end + 360 + (90 if search else 0)
    bottom = 133 + len(ranked) * 44
    image = Image.new("RGB", (width * SCALE, (bottom + 50) * SCALE), "white")
    pen = ImageDraw.Draw(image)

    def rect(x, y, w, h, color):
        pen.rectangle(
            (x * SCALE, y * SCALE, (x + w) * SCALE - 1, (y + h) * SCALE - 1), fill=color
        )

    def label(x, y, text, size=20, bold=False, color=INK, anchor="mm"):
        pen.text(
            (x * SCALE, y * SCALE),
            text,
            fill=color,
            font=font(size, bold),
            anchor=anchor,
        )

    rect(0, 0, width, 59, INDIGO if search else EMBER)
    rect(0, 59, width, 74, PAPER)
    rect(left, 59, end - left, 36, PALETTE["search" if search else "count"][1])
    label((left + end) / 2, 77, "Grid size", 19, True, INDIGO if search else EMBER)
    label(18, 29, title, 28, True, "white", "lm")
    label(
        width - 20, 29, metric + " (%)   /   rows × columns", 21, False, "white", "rm"
    )
    label(18, 96, "Model", 19, True, MUTED, "lm")
    label(304, 96, "Effort", 19, True, MUTED)
    for i, (r, c) in enumerate(grids):
        label(left + (i + 0.5) * cell, 114, f"{r}×{c}", 17, True, MUTED)
    for dx, heading in [
        (42, "Mean"),
        (145, "95% CI"),
        (width - end - 124, "Bad"),
        (width - end - 48, "Cost"),
    ]:
        label(end + dx, 96, heading, 18, True, MUTED)
    if search:
        label(end + 259, 96, "Hall. rate", 17, True, MUTED)
    colors = PALETTE["search" if search else "count"]
    for idx, (score, model, effort, ci, extra, cells, usd, bad) in enumerate(ranked):
        y = 155 + 44 * idx
        if not idx % 2:
            rect(0, y - 22, width, 44, PAPER)
        label(18, y, NAMES.get(model, model), 18, True, INK, "lm")
        label(304, y, effort, 18, False, MUTED)
        for i, v in enumerate(cells):
            x = left + i * cell
            if v is None:
                label(x + cell / 2, y, "–")
                continue
            level = round(v * 10)
            rect(x + 1, y - 21, cell - 2, 42, colors[level])
            label(
                x + cell / 2,
                y,
                f"{100 * v:.0f}",
                20,
                True,
                "white" if level >= 6 else INK,
            )
        label(end + 42, y, "–" if score is None else f"{score * 100:.1f}", 21, True)
        label(end + 145, y, ci.replace("%", ""), 18, False, MUTED)
        if search:
            label(end + 259, y, "–" if extra is None else f"{extra:.1%}")
        label(width - 124, y, str(bad), 18)
        label(width - 48, y, usd, 18)
    note = (
        "Hall. rate = share of guesses absent from the grid."
        if search
        else "Dash = incomplete coverage. + = cost partly unknown."
    )
    label(
        18,
        bottom + 24,
        "Darker = higher accuracy.   Bad = invalid or failed trials.   "
        + note
        + (
            "   * Sonnet 5.6: classifier refusals scored zero."
            if any(r[1] == "claude-sonnet-5.6" for r in ranked)
            else ""
        ),
        18,
        False,
        MUTED,
        "lm",
    )
    return image


def trends(grids, ranked, search):
    """Equal model weights; the best complete configuration stays fixed across sizes."""
    grouped = {}
    for score, model, _, _, _, cells, *_ in ranked:
        if score is not None:
            grouped.setdefault(model, []).append(cells)
    average = [
        mean(mean(row[i] for row in group) for group in grouped.values())
        for i in range(len(grids))
    ]
    _, model, effort, _, _, best, *_ = ranked[0]
    accent = INDIGO if search else EMBER
    canvas = Image.new("RGB", (2400, 815), "white")
    pen = ImageDraw.Draw(canvas)
    metric = "Targets found" if search else "Exact counts"
    for offset, title, values in [
        (0, f"Mean of {len(grouped)} models", average),
        (1210, f"{NAMES.get(model, model)} · {effort}", best),
    ]:
        left = offset + 116
        right = offset + 1100
        pen.text(
            ((left + right) / 2, 758),
            "Grid size (rows × columns)",
            font=font(16, True),
            fill=INK,
            anchor="mm",
        )
        base = 642
        pen.text((offset + 24, 28), title, fill=INK, font=font(25, True))
        pen.text(
            (offset + 24, 102),
            metric
            + " (%)   /   "
            + ("Overall leader" if offset else "Equal weight per model"),
            fill=MUTED,
            font=font(16, False),
        )
        for pct in range(0, 101, 25):
            y = base - 4.4 * pct
            pen.line((left, y, right, y), fill="#dce1ed", width=2)
            pen.text(
                (left - 32, y), str(pct), font=font(15, False), fill=MUTED, anchor="rm"
            )
        points = [
            (left + i * (right - left) / max(len(values) - 1, 1), base - 440 * v)
            for i, v in enumerate(values)
        ]
        if len(points) > 1:
            pen.line(points, fill=accent, width=8, joint="curve")
        for i, ((x, y), (h, w), v) in enumerate(
            zip(points, grids, values, strict=True)
        ):
            pen.ellipse(
                (x - 10, y - 10, x + 10, y + 10), fill=accent, outline="white", width=3
            )
            if len(grids) <= 8 or i % 2 == 0:
                pen.text(
                    (x, 690), f"{h}×{w}", font=font(15, False), fill=MUTED, anchor="mm"
                )
                pen.text(
                    (x, y - 28),
                    f"{v:.0%}",
                    font=font(16, True),
                    fill=accent,
                    anchor="mb",
                    stroke_width=4,
                    stroke_fill="white",
                )
    pen.line((1190, 30, 1190, 785), fill="#dce1ed", width=2)
    return canvas


def overview(counting, search):
    """Join complete profiles only. Each task contributes half, regardless of trial count."""

    def scores(models):
        grids = sorted(set().union(*models.values()))
        return {k: estimate(panels, grids)[0] for k, panels in models.items()}

    a, b = scores(counting), scores(search)
    rows = sorted(
        (
            (mean((a[k], b[k])), k, a[k], b[k])
            for k in a.keys() & b.keys()
            if a[k] is not None and b[k] is not None
        ),
        reverse=True,
    )
    marked = any(key[0].endswith("claude-sonnet-5.6") for _, key, _, _ in rows)
    im = Image.new("RGB", (1800, 110 + 80 * len(rows) + 65 * marked), PAPER)
    draw = ImageDraw.Draw(im)
    for x, title, color in [
        (36, "Model", INK),
        (550, "Effort", INK),
        (785, "Counting", EMBER),
        (1155, "Search", INDIGO),
        (1530, "50 / 50", INK),
    ]:
        draw.text((x, 53), title, font=font(19, True), fill=color, anchor="lm")
    for i, (avg, (model, effort, _, _), f, s) in enumerate(rows):
        y = 145 + 80 * i
        draw.line((35, y - 40, 1765, y - 40), fill="#d9dfef", width=2)
        name = model.split("/")[-1]
        draw.text(
            (36, y), NAMES.get(name, name), font=font(18, True), fill=INK, anchor="lm"
        )
        draw.text((550, y), effort, font=font(18, False), fill=MUTED, anchor="lm")
        for x, v, color in [(785, f, EMBER), (1155, s, INDIGO)]:
            draw.rectangle((x, y - 9, x + 180, y + 9), fill="#e0e6f4")
            if v:
                draw.rectangle((x, y - 9, x + 180 * v, y + 9), fill=color)
            draw.text(
                (x + 300, y), f"{v:.1%}", font=font(18, False), fill=color, anchor="rm"
            )
        draw.text((1660, y), f"{avg:.1%}", font=font(20, True), fill=INK, anchor="rm")
    if marked:
        draw.text(
            (36, im.height - 45),
            "* Sonnet 5.6: classifier refusals scored zero on both tasks.",
            font=font(15, False),
            fill=MUTED,
            anchor="lm",
        )
    return im


if __name__ == "__main__":
    roots = sorted(p.parent for p in CORPUS.glob("*/manifest.json"))
    output = Path("results/charts")
    output.mkdir(exist_ok=True)
    seen = set()
    pairs = {}
    for signature, models in merge(roots).items():
        task = json.loads(signature)
        filename = f"{task['type']}-{task['language']}-v{task['protocol']}.png"
        if filename in seen:
            raise ValueError(f"Distinct settings would overwrite {filename}")
        seen.add(filename)
        # Keep the shared six-size baseline comparable during the rolling extension.
        if task["type"] == "word_search" and any(
            (48, 54) not in p for p in models.values()
        ):
            models = {
                key: {g: rows for g, rows in panels.items() if g != (48, 54)}
                for key, panels in models.items()
                if any(g != (48, 54) for g in panels)
            }
        chart(
            models, task["type"] == "word_search", output / ("trends-" + filename)
        ).save(output / filename)
        if task["protocol"] == 1:
            pairs.setdefault(task["language"], {})[task["type"]] = models
    for lang, pair in pairs.items():
        if {"letter_frequency", "word_search"} <= pair.keys():
            overview(pair["letter_frequency"], pair["word_search"]).save(
                output / f"overview-{lang}-v1.png"
            )
