from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ORIGINAL = Path("assets/img.jpg")
BASELINE = Path("assets/baseline.jpg")
SIZE = (4096, 3072)
CORNERS = [(382, 183), (3621, 164), (3871, 3055), (121, 3065)]


def erase(source: Path) -> Image.Image:
    """Replace the grid with locally sampled paper colour and simulated grain.

    The mask and projection are calibrated for assets/img.jpg, not arbitrary
    photos. Save the returned RGB image as assets/baseline.jpg for reuse.
    """
    photo = Image.open(source).convert("RGB")
    if photo.size != SIZE:
        raise ValueError("Expected the original 4096×3072 img.jpg")
    mask = Image.new("L", SIZE)
    ImageDraw.Draw(mask).polygon(
        [(361, 154), (3645, 132), (3900, 3080), (95, 3080)], 255
    )
    # Estimate local paper colour from light pixels, excluding ink and its edges.
    pixels = np.asarray(photo)
    paper = pixels[:, :, 1] > 140

    def smooth(channel):
        return np.asarray(
            Image.fromarray(channel).resize((40, 30), Image.Resampling.BOX), dtype=float
        )

    weight = smooth(paper.astype("f"))
    channels = [
        smooth(pixels[:, :, i] * paper.astype("f")) / weight.clip(0.01)
        for i in range(3)
    ]
    field = Image.fromarray(np.stack(channels, axis=-1).round().astype("uint8"))
    field = field.filter(ImageFilter.GaussianBlur(0.85)).resize(SIZE)
    grain = np.random.default_rng(42).normal(0, 2.3, SIZE[::-1]).astype("int16")
    textured = (np.asarray(field) + grain[:, :, None]).clip(0, 255).astype("uint8")
    photo.paste(
        Image.fromarray(textured), mask=mask.filter(ImageFilter.GaussianBlur(3))
    )
    return photo


def perspective(scale, width, height):
    # Pillow maps destination coordinates back to the flat page.
    matrix = []
    target = []
    for (x, y), (u, v) in zip(
        CORNERS, [(0, 0), (width, 0), (width, height), (0, height)]
    ):
        x, y = x * scale, y * scale
        matrix.extend(
            [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        )
        target.extend([u, v])
    return np.linalg.solve(matrix, target).tolist()


def render(page, grid, width, font_path):
    """Project a rectangular sequence of letter rows onto a blank page.

    Square cells are centred before projection; unused space becomes margins.
    The 4:3 output redraws the ink at the requested width but resamples the
    original paper. The font must cover every character in the grid.
    """
    rows, cols = len(grid), len(grid[0])
    if not all(len(row) == cols for row in grid):
        raise ValueError("Grid rows must have the same length")
    if not 64 <= width <= 8192:
        raise ValueError("Image width must be 64–8192 pixels")
    size = (width, round(width * 0.75))
    # Supersample small exports. Original field is 20 columns by 18 rows.
    scale = max(0.75, width / SIZE[0])
    w, h = round(3500 * scale), round(3150 * scale)
    step = min(w / cols, h / rows)
    if step * width / (SIZE[0] * scale) < 10:
        raise ValueError(
            "Cells too small to read; increase --width or reduce grid dimensions"
        )
    x, y = (w - step * cols) / 2, (h - step * rows) / 2
    mask = Image.new("L", (w, h))
    pen = ImageDraw.Draw(mask)
    stroke = max(1, round(step * 0.095))
    for i in range(cols + 1):
        xx = x + step * i
        pen.line((xx, y, xx, h - y), 255, stroke)
    for j in range(rows + 1):
        yy = y + step * j
        pen.line((x, yy, w - x, yy), 255, stroke)
    pen.rectangle((x, y, w - x, h - y), outline=255, width=stroke)
    font = ImageFont.truetype(font_path, round(step * 0.59))
    for j, row in enumerate(grid):
        for i, letter in enumerate(row):
            pen.text(
                (x + (i + 0.5) * step, y + (j + 0.51) * step),
                letter,
                font=font,
                anchor="mm",
                fill=235,
            )
    mask = mask.transform(
        tuple(round(s * scale) for s in SIZE),
        Image.Transform.PERSPECTIVE,
        perspective(scale, w, h),
        Image.Resampling.BICUBIC,
    )
    mask = mask.filter(ImageFilter.GaussianBlur(max(0.55, 1.45 * scale))).resize(
        size, Image.Resampling.LANCZOS
    )
    result = page.resize(size, Image.Resampling.LANCZOS)
    # Let the page's illumination and grain show through the dark brown ink.
    ink = result.point(
        [round(i * factor) for factor in (0.25, 0.19, 0.15) for i in range(256)]
    )
    result.paste(ink, mask=mask)
    return result
