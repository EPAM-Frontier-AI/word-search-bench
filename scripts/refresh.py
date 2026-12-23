"""Rebuild or check public views from published results, without inference."""

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts import charts, site
from word_search_bench.corpus import CORPUS
from word_search_bench.workspace import read


def validate(data, tasks):
    """Reject incomplete v1 profiles and accidental double publication."""
    total = 0
    for lang, boards in sorted(data.items()):
        suffix = "" if lang == "en" else f"-{lang}"
        for kind, names in {
            "count": [f"frequency{suffix}-v1"],
            "search": [f"search{suffix}", f"search-large{suffix}"],
        }.items():
            board = boards[kind]
            grids = [g for name in names for g in tasks[name]["grids"]]
            if board["grids"] != [f"{r}×{c}" for r, c in grids]:
                raise ValueError(f"Unexpected {lang} {kind} grid coverage")
            expected = sum(
                len(tasks[name]["grids"])
                * tasks[name]["trials"]
                * tasks[name]["repetitions"]
                for name in names
            )
            for row in board["rows"]:
                if row["n"] != expected or row["score"] is None:
                    raise ValueError(
                        f"{lang} {kind} {row['key']}: expected {expected} scored trials, got {row['n']}; check missing or duplicate panels"
                    )
            n = len(board["rows"])
            print(f"{lang} {kind}: {n} profiles × {expected} = {n * expected}")
            total += n * expected
    if not total:
        raise ValueError("No published v1 trials")
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare generated files without writing to the checkout",
    )
    args = parser.parse_args()
    roots = sorted(p.parent for p in CORPUS.glob("*/manifest.json"))
    data = site.build(roots)
    print("Total v1 trials:", validate(data, read(Path("jobs/tasks.json"))))
    with TemporaryDirectory() as tmp:
        stage = Path(tmp)
        site.write_data(data, stage / "data.js")
        charts.render(roots, stage / "charts")
        files = {Path("docs/data.js"): stage / "data.js"}
        files.update(
            {
                Path("results/charts") / p.name: p
                for p in (stage / "charts").glob("*.png")
            }
        )
        changed = [
            p
            for p, src in files.items()
            if not p.exists() or p.read_bytes() != src.read_bytes()
        ]
        if args.check and changed:
            raise SystemExit("Stale outputs: " + ", ".join(map(str, changed)))
        for path in changed:
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(files[path], path)
        print(f"{len(files)} outputs checked, {len(changed)} updated")


if __name__ == "__main__":
    main()
