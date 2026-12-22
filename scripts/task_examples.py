"""Build the README illustration from the original JPEGs and published answers."""

import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

from word_search_bench.photo import perspective

SAMPLES = Path("assets/samples")


def example(run, job, name):
    record = Path("results/v1") / run / f"{job}.jsonl"
    with record.open() as source:
        trial = json.loads(next(source))
    rows, cols = trial["rows"], trial["cols"]
    photo = Image.open(SAMPLES / f"{name}-{rows}x{cols}.jpg").convert("RGB")
    w, h = 3500, 3150
    step = min(w / cols, h / rows)
    x, y = (w - cols * step) / 2, (h - rows * step) / 2
    mask = Image.new("L", (w, h))
    pen = ImageDraw.Draw(mask)
    if name == "frequency":
        spans = [
            ((r, c), (r, c))
            for r, line in enumerate(trial["grid"], 1)
            for c, ch in enumerate(line, 1)
            if ch == "F"
        ]
        caption = f"F appears {len(spans)} times."
    else:
        words = ["PENCIL", "JOYFUL", "BEAR"]
        spans = [trial["answers"][word] for word in words]
        caption = "  ·  ".join(words)
    for (r, c), (end_r, end_c) in spans:
        pen.rounded_rectangle(
            (
                x + (c - 0.91) * step,
                y + (r - 0.91) * step,
                x + (end_c - 0.09) * step,
                y + (end_r - 0.09) * step,
            ),
            radius=step * 0.27,
            fill=255,
        )
    mask = mask.transform(
        (4096, 3072),
        Image.Transform.PERSPECTIVE,
        perspective(1, w, h),
        Image.Resampling.BICUBIC,
    ).resize(photo.size, Image.Resampling.LANCZOS)
    highlighted = ImageChops.multiply(photo, Image.new("RGB", photo.size, "#ffe13a"))
    photo.paste(highlighted, mask=mask)
    return photo, caption


def main():
    panels = [
        (
            "Letter frequency",
            "ensemble",
            "deepseek-deepseek-v4.1-flash-1214.high.letter_frequency",
            "frequency",
        ),
        ("Word search", "search-01", "flash1214.high.search", "search"),
    ]
    canvas = Image.new("RGB", (2424, 1152), "#ffffff")
    pen = ImageDraw.Draw(canvas)
    for index, (title, run, job, name) in enumerate(panels):
        photo, caption = example(run, job, name)
        x = index * 1224
        canvas.paste(photo.resize((1200, 900), Image.Resampling.LANCZOS), (x, 126))
        for y, text, background, foreground, size in [
            (0, title, "#12263b", "white", 62),
            (1026, caption, "#e4f4f3", "#0b5563", 50),
        ]:
            pen.rectangle((x, y, x + 1199, y + 125), fill=background)
            pen.text(
                (x + 600, y + 62),
                text,
                anchor="mm",
                fill=foreground,
                font=ImageFont.truetype("LiberationSans-Bold.ttf", size),
            )
    canvas.save(SAMPLES / "tasks.jpg", quality=93, subsampling=0, optimize=True)


if __name__ == "__main__":
    main()
