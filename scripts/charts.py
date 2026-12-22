"""Regenerate the README scorecards from the published corpus, without inference."""

import json
from functools import cache
from pathlib import Path
from statistics import mean

from PIL import Image, ImageDraw, ImageFont

from word_search_bench.corpus import CORPUS, estimate, merge, samples

NAMES = {
    "gpt-6.2-sol": "GPT-6.2 Sol",
    "gpt-6.3-astra": "GPT-6.3 Astra",
    "gpt-6.1-terra": "GPT-6.1 Terra",
    "gpt-6-luna": "GPT-6 Luna",
    "deepseek-v4.1-flash": "DeepSeek V4.1 Flash",
    "deepseek-v4.1-flash-1214": "DeepSeek V4.1 Flash 1214",
    "claude-haiku-5.5": "Claude Haiku 5.5",
    "glm-5.3-flash": "GLM 5.3 Flash",
    "qwen4-35b-a3b": "Qwen4 35B A3B",
    "inkling-2-mini": "Inkling 2 Mini",
}
SCALE = 2
INK = "#292828"
MUTED = "#58534e"
PAPER = "#fcf7ed"
PINE = "#155449"
CLAY = "#923d2c"


@cache
def font(size, bold):
    weight = "Bold" if bold else "Regular"
    return ImageFont.truetype(f"LiberationSans-{weight}.ttf", size * SCALE)


def chart(models, search):
    grids = sorted(set().union(*models.values()), key=lambda g: g[0] * g[1])
    title = "Word search" if search else "Letter frequency"
    metric = "Targets found" if search else "Letter counts exactly right"
    ranked = []
    for (model, effort, width, detail), panels in models.items():
        score, ci = estimate(panels, grids)
        rows = [r for group in panels.values() for r in group]
        spent = sum(r["usd"] or 0 for r in rows)
        incomplete = any(r["unknown_cost"] or r["usd"] is None for r in rows)
        extra = estimate(panels, grids, "hallucinated")[0] if search else None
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
    left = 362
    cell = max(62, (1050 if search else 1130) // len(grids))
    end = left + cell * len(grids)
    width = end + 360 + (90 if search else 0)
    bottom = 106 + len(ranked) * 44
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

    rect(0, 0, width, 59, PINE if search else CLAY)
    rect(0, 59, width, 47, PAPER)
    label(18, 29, title, 28, True, "white", "lm")
    label(
        width - 20, 29, metric + " (%)   /   rows × columns", 21, False, "white", "rm"
    )
    label(18, 82, "Model", 19, True, MUTED, "lm")
    label(304, 82, "Effort", 19, True, MUTED)
    for i, (r, c) in enumerate(grids):
        label(left + (i + 0.5) * cell, 82, f"{r}×{c}", 17, True, MUTED)
    for dx, heading in [
        (42, "Mean"),
        (145, "95% CI"),
        (width - end - 124, "Bad"),
        (width - end - 48, "Cost"),
    ]:
        label(end + dx, 82, heading, 18, True, MUTED)
    if search:
        label(end + 259, 82, "Hall./reply", 17, True, MUTED)
    colors = (
        "#f6f5eb #e0eee1 #c3e0d2 #9bcebe #75bfac #57aa97 #33806e #206959 #155449 #103f39 #092f2b"
        if search
        else "#fbf4e8 #fae5c9 #f9d3a6 #f4bd86 #eda077 #e18a66 #b5573c #a04430 #893528 #702a25 #552222"
    ).split()
    for idx, (score, model, effort, ci, extra, cells, usd, bad) in enumerate(ranked):
        y = 128 + 44 * idx
        if not idx % 2:
            rect(0, y - 22, width, 44, "#f9f7f3")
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
            label(end + 259, y, "–" if extra is None else f"{extra:.2f}")
        label(width - 124, y, str(bad), 18)
        label(width - 48, y, usd, 18)
    note = (
        "Hall./reply = absent words per usable reply."
        if search
        else "Dash = incomplete coverage. + = cost partly unknown."
    )
    label(
        18,
        bottom + 24,
        "Darker = higher accuracy.   Bad = invalid or failed trials.   " + note,
        18,
        False,
        MUTED,
        "lm",
    )
    return image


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
    im = Image.new("RGB", (1800, 110 + 80 * len(rows)), PAPER)
    draw = ImageDraw.Draw(im)
    for x, title, color in [
        (36, "Model", INK),
        (550, "Effort", INK),
        (785, "Counting", CLAY),
        (1155, "Search", PINE),
        (1530, "50 / 50", INK),
    ]:
        draw.text((x, 53), title, font=font(19, True), fill=color, anchor="lm")
    for i, (avg, (model, effort, _, _), f, s) in enumerate(rows):
        y = 145 + 80 * i
        draw.line((35, y - 40, 1765, y - 40), fill="#e4ddce", width=2)
        name = model.split("/")[-1]
        draw.text(
            (36, y), NAMES.get(name, name), font=font(18, True), fill=INK, anchor="lm"
        )
        draw.text((550, y), effort, font=font(18, False), fill=MUTED, anchor="lm")
        for x, v, color in [(785, f, CLAY), (1155, s, PINE)]:
            draw.rectangle((x, y - 9, x + 180, y + 9), fill="#e6dece")
            if v:
                draw.rectangle((x, y - 9, x + 180 * v, y + 9), fill=color)
            draw.text(
                (x + 300, y), f"{v:.1%}", font=font(18, False), fill=color, anchor="rm"
            )
        draw.text((1660, y), f"{avg:.1%}", font=font(20, True), fill=INK, anchor="rm")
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
        chart(models, task["type"] == "word_search").save(output / filename)
        if task["protocol"] == 1:
            pairs.setdefault(task["language"], {})[task["type"]] = models
    for lang, pair in pairs.items():
        if {"letter_frequency", "word_search"} <= pair.keys():
            overview(pair["letter_frequency"], pair["word_search"]).save(
                output / f"overview-{lang}-v1.png"
            )
