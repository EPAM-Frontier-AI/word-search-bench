import argparse
import json
from pathlib import Path
from unicodedata import normalize

from PIL import Image

from .photo import BASELINE, ORIGINAL, SIZE, erase, render
from .puzzles import ALPHABETS, dictionaries
from .strict import audit, generate, load_words


def main():
    parser = argparse.ArgumentParser(
        description="Render word searches on the photographed page",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples (from the repository root):
  uv run word-search-bench erase
  uv run word-search-bench render trial.jpg --source assets/baseline.jpg --size 12 18 --fill c
  uv run word-search-bench render custom.jpg --grid grid.txt --width 5120
  uv run word-search-bench dictionaries
  uv run word-search-bench render french.jpg --language fr --words FORÊT OCÉAN NUAGE
  uv run word-search-bench verify french.json

Run `uv run -m scripts.examples` to regenerate the examples in evidence/.""",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("dictionaries", help="Build local target and exclusion lists")
    check = commands.add_parser(
        "verify", help="Check the JSON grid and answer coordinates, not the JPEG"
    )
    check.add_argument("puzzle", type=Path)
    check.add_argument(
        "--language", choices=ALPHABETS, help="For older JSON without a language"
    )
    blank = commands.add_parser(
        "erase", help="Rebuild assets/baseline.jpg from assets/img.jpg"
    )
    blank.add_argument("--source", type=Path, default=ORIGINAL)
    blank.add_argument("--output", type=Path, default=BASELINE)
    draw = commands.add_parser(
        "render",
        help="Write a puzzle JPEG",
        description="Use --language for a validated puzzle and JSON answer key. Raw --grid and --fill inputs bypass word validation.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    draw.add_argument("output", type=Path)
    draw.add_argument(
        "--source", type=Path, help="Pre-erased page; otherwise erase img.jpg on demand"
    )
    draw.add_argument(
        "--width",
        type=int,
        default=4096,
        help="4:3 image width in pixels (64–8192, minimum 10 pixels per cell)",
    )
    draw.add_argument(
        "--font",
        default="LiberationSans-Bold.ttf",
        help="Font name or path with matching script coverage",
    )
    modes = draw.add_mutually_exclusive_group(required=True)
    modes.add_argument(
        "--grid",
        type=Path,
        help="Rectangular UTF-8 text, one row per line; whitespace ignored",
    )
    modes.add_argument("--fill", help="Repeat one character in every cell")
    modes.add_argument(
        "--language",
        choices=ALPHABETS,
        help="Generate using local dictionaries; run dictionaries first",
    )
    draw.add_argument(
        "--size",
        nargs=2,
        type=int,
        metavar=("ROWS", "COLS"),
        default=(18, 20),
        help="Dimensions for --fill or --language",
    )
    draw.add_argument(
        "--words",
        nargs="+",
        help="Explicit targets; otherwise sample roughly one word per 24 cells",
    )
    draw.add_argument("--seed", type=int, default=42, help="Random seed for generation")
    args = parser.parse_args()
    try:
        if args.command == "dictionaries":
            return dictionaries()
        if args.command == "verify":
            data = json.loads(args.puzzle.read_text(encoding="utf8"))
            lang = args.language or data.get("language")
            if lang not in ALPHABETS:
                parser.error("Specify --language for this puzzle")
            audit(data["grid"], data["words"], data["answers"], set(load_words(lang)))
            print(
                f"OK: {len(data['words'])} targets, no additional {lang} matches (4+ letters)"
            )
            return
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.output.resolve() == ORIGINAL.resolve() or (
            args.source and args.output.resolve() == args.source.resolve()
        ):
            parser.error("Choose an output different from the source")
        if args.command == "erase":
            erase(args.source).save(args.output, quality=96)
            return
        rows, cols = args.size
        answers = None
        if args.words and not args.language:
            parser.error("--words requires --language")
        if args.grid:
            text = normalize("NFC", args.grid.read_text(encoding="utf-8-sig"))
            grid = ["".join(line.split()) for line in text.splitlines() if line.strip()]
            if not grid:
                parser.error("Empty grid")
        elif min(rows, cols) < 1 or max(rows, cols) > args.width // 10:
            parser.error("Grid dimensions must be positive and fit the output")
        elif args.fill is not None:
            if len(args.fill) != 1:
                parser.error("--fill takes one character")
            grid = [args.fill * cols] * rows
        else:
            words = (
                [normalize("NFC", word.upper()) for word in args.words]
                if args.words
                else None
            )
            grid, answers, words = generate(rows, cols, args.language, words, args.seed)
        page = (
            Image.open(args.source).convert("RGB") if args.source else erase(ORIGINAL)
        )
        if page.size != SIZE:
            parser.error("Use the full-size erased page")
        image = render(page, grid, args.width, args.font)
        image.save(args.output, "JPEG", quality=93)
        if answers:
            data = {
                "language": args.language,
                "grid": grid,
                "words": words,
                "answers": answers,
            }
            args.output.with_suffix(".json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
            )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
