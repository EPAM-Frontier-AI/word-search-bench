import argparse
import json
from pathlib import Path
from unicodedata import normalize

from PIL import Image

from .photo import SIZE, erase, render
from .puzzles import ALPHABETS, dictionaries
from .strict import audit, generate, load_words


def main():
    parser = argparse.ArgumentParser(
        description="Render word searches on the photographed page"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("dictionaries")
    check = commands.add_parser("verify")
    check.add_argument("puzzle", type=Path)
    check.add_argument(
        "--language", choices=ALPHABETS, help="For older JSON without a language"
    )
    blank = commands.add_parser("erase")
    blank.add_argument("--source", type=Path, default=Path("img.jpg"))
    blank.add_argument("--output", type=Path, default=Path("baseline.jpg"))
    draw = commands.add_parser("render")
    draw.add_argument("output", type=Path)
    draw.add_argument(
        "--source", type=Path, help="Pre-erased page; otherwise erase img.jpg on demand"
    )
    draw.add_argument("--width", type=int, default=4096)
    draw.add_argument("--font", default="LiberationSans-Bold.ttf")
    modes = draw.add_mutually_exclusive_group(required=True)
    modes.add_argument("--grid", type=Path, help="UTF-8 text, one row per line")
    modes.add_argument("--fill")
    modes.add_argument("--language", choices=ALPHABETS)
    draw.add_argument(
        "--size", nargs=2, type=int, metavar=("ROWS", "COLS"), default=(18, 20)
    )
    draw.add_argument("--words", nargs="+")
    draw.add_argument("--seed", type=int, default=42)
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
        if args.output.resolve() == Path("img.jpg").resolve() or (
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
            Image.open(args.source).convert("RGB")
            if args.source
            else erase(Path("img.jpg"))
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
