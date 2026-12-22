"""Export just the first Flash 1214 high input at each size, never API data."""

import json
import shutil
from pathlib import Path

from PIL import Image

from word_search_bench.workspace import ROOT, read

RUNS = {
    "en": ["ensemble", "large-01", "search-01", "search-48"],
    "ru": ["russian-core"],
    "fr": ["french-core"],
}
DEST = Path("docs/samples")


def export():
    sizes = {}
    for lang, runs in RUNS.items():
        folder = DEST / lang
        folder.mkdir(parents=True, exist_ok=True)
        tasks = {"count": {}, "search": {}}
        for run in runs:
            for job in sorted((ROOT / run).glob("*1214.high.*")):
                for case in sorted(job.glob("*/input.json")):
                    data = read(case)
                    task = "search" if data["task"] == "words" else "count"
                    size = data["rows"], data["cols"]
                    if size in tasks[task]:
                        continue
                    src = case.with_name("input.jpg")
                    with Image.open(src) as image:
                        if image.format != "JPEG" or image.size != (1536, 1152):
                            raise ValueError(src)
                    shutil.copyfile(src, folder / f"{task}-{size[0]}x{size[1]}.jpg")
                    tasks[task][size] = len(data["answers"] or [])
        manifest = {
            task: [[*size, count] for size, count in sorted(grids.items())]
            for task, grids in tasks.items()
        }
        if not all(manifest.values()) or (sizes and sizes != manifest):
            raise ValueError(f"Missing or inconsistent grid sizes for {lang}")
        sizes = manifest
    (DEST / "sizes.js").write_text(
        f"const sampleSizes = {json.dumps(sizes)};\n", encoding="utf8"
    )


if __name__ == "__main__":
    export()
