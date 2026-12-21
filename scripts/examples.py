"""Run from the repository root with uv run -m scripts.examples."""

import json
import subprocess
from pathlib import Path

from PIL import Image, ImageOps


def cli(*args):
    subprocess.run(["word-search-bench", *map(str, args)], check=True)


cli("dictionaries")
cli("erase")
out = Path("evidence")
out.mkdir(exist_ok=True)
preview = Image.new("RGB", (1440, 1080), "white")


def sample(index, name, width, *args):
    path = out / f"{name}.jpg"
    cli("render", path, "--source", "assets/baseline.jpg", "--width", width, *args)
    with Image.open(path) as image:
        assert image.size == (width, width * 3 // 4)
        preview.paste(
            ImageOps.contain(image, (472, 352)),
            (index % 3 * 480 + 4, index // 3 * 360 + 4),
        )
    return path


for i, (rows, cols, width) in enumerate(
    [(7, 8, 640), (12, 18, 1280), (18, 20, 4096), (24, 16, 1920), (36, 40, 5120)]
):
    sample(i, f"c-{rows}x{cols}-{width}", width, "--fill", "c", "--size", rows, cols)

for i, (lang, targets) in enumerate(
    [
        ("en", "TREE LEAF BEAR FISH BIRD LAKE ROCK WIND"),
        ("fr", "FORÊT OCÉAN NUAGE LUNE VENT LION OURS LOUP"),
        ("ru", "ГОРА МОРЕ РЫБА ЛИСТ ПОЛЕ ЗИМА СОВА ЁЖИК"),
    ]
):
    path = sample(
        i + 6,
        lang,
        1600 + i * 400,
        "--language",
        lang,
        "--seed",
        i,
        "--words",
        *targets.split(),
    )
    cli("verify", path.with_suffix(".json"))
    puzzle = json.loads(path.with_suffix(".json").read_text(encoding="utf8"))
    assert set(puzzle["answers"]) == set(targets.split())
    for word, ((r, c), (y, x)) in puzzle["answers"].items():
        dr, dc = (y - r) // (len(word) - 1), (x - c) // (len(word) - 1)
        assert max(abs(dr), abs(dc)) == 1
        assert (
            "".join(
                puzzle["grid"][r - 1 + j * dr][c - 1 + j * dc] for j in range(len(word))
            )
            == word
        )
    if lang == "ru":
        grid = out / "grid.txt"
        grid.write_text("\n".join(puzzle["grid"]), encoding="utf8")
        sample(5, "from-grid", 960, "--grid", grid)

preview.save(out / "preview.jpg", quality=92)
