"""One versioned, append-only result format for live runs and Git exports."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

import numpy as np
from rich.console import Group
from rich.table import Table
from rich.text import Text

from .browser import load_result, score_terminal_failure
from .retries import attempts
from .workspace import read, save, trials

CORPUS = Path("results/v1")


def local_jobs(root):
    manifest = read(root / "run.json")
    for name in manifest["jobs"]:
        folder = root / name
        job = read(folder / "job.json")
        task = job["task"]
        rows = []
        for path, out in trials(folder):
            case = read(path / "input.json")
            if "prompt" in job and case["prompt"] != job["prompt"]:
                raise ValueError(f"Mixed prompts in {folder}")
            job["prompt"] = case["prompt"]
            result = load_result(out) if out.exists() else {}
            status = result.get("status", "queued")
            usage = [a["usage"] for a in attempts(result) if a.get("usage")]
            # Whitelist fields. No headers, raw responses, reasoning or provider errors.
            row = {k: case[k] for k in ("rows", "cols", "seed", "grid", "truth")}
            if case.get("answers") is not None:
                row["answers"] = case["answers"]
            row.update(
                repeat=int(out.stem.split("-")[-1]),
                status=status,
                points=result.get("points"),
                usd=result.get("cost"),
                unknown_cost=result.get("unknown_cost", False),
                tokens=(result.get("usage") or {}).get("total_tokens"),
                input_tokens=sum(u.get("prompt_tokens", 0) for u in usage)
                if usage
                else None,
                output_tokens=sum(u.get("completion_tokens", 0) for u in usage)
                if usage
                else None,
                reasoning_tokens=sum(
                    u["completion_tokens_details"]["reasoning_tokens"] for u in usage
                )
                if usage
                and all(
                    (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
                    is not None
                    for u in usage
                )
                else None,
                finished=result.get("finished", result.get("time")),
            )
            for k in (
                "seconds",
                "provider",
                "model",
                "finish_reason",
                "original_status",
                "original_points",
                "parse_method",
                "outcome",
                "predicted",
                "attempt",
                "found",
                "missed",
                "incidental",
                "hallucinated",
            ):
                if k in result:
                    row[k] = result[k]
            rows.append(row)
        if task["type"] == "letter_frequency":
            job["protocol"] = task.get("frequency_protocol") or manifest.get(
                "frequency_protocol", 1
            )
        elif task["type"] == "word_search" and task.get("directions") != "right_down":
            raise ValueError(
                "Legacy word-search scoring is not compatible with this corpus"
            )
        else:
            job["protocol"] = 1
        yield name, job, rows


def publish(root, corpus=CORPUS):
    target = corpus / root.name
    if target.exists():
        raise ValueError(f"{target} already exists; never overwrite a published run")
    source = read(root / "run.json")
    corpus.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=corpus.parent) as temp:
        stage = Path(temp) / "export"
        stage.mkdir()
        jobs = {}
        for name, job, rows in local_jobs(root):
            if any(r["status"] not in ("ok", "invalid", "error") for r in rows):
                raise ValueError(f"{name} has unfinished trials")
            jobs[name] = job
            with (stage / f"{name}.jsonl").open("w", encoding="utf8") as out:
                for row in rows:
                    out.write(
                        json.dumps(
                            row,
                            ensure_ascii=False,
                            separators=(",", ":"),
                            allow_nan=False,
                        )
                        + "\n"
                    )
        save(
            stage / "manifest.json",
            {"schema": 1, "run": root.name, "created": source["created"], "jobs": jobs},
        )
        stage.rename(target)
    return target


def published_jobs(root):
    manifest = read(root / "manifest.json")
    if manifest["schema"] != 1:
        raise ValueError("Unsupported corpus schema")
    for name, job in manifest["jobs"].items():
        with (root / f"{name}.jsonl").open(encoding="utf8") as f:
            rows = [score_terminal_failure(json.loads(line)) for line in f]
        t = job["task"]
        expected = {
            (h, w, repeat): t["trials"]
            for h, w in t["grids"]
            for repeat in range(1, t["repetitions"] + 1)
        }
        actual = Counter((r["rows"], r["cols"], r["repeat"]) for r in rows)
        if actual != expected:
            raise ValueError(f"Unexpected grid or repetition counts: {root.name}/{name}")
        yield name, job, rows


def merge(roots, effort=None):
    """Keep protocols distinct, pool trials by grid, group repeats by actual puzzle."""
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for root in dict.fromkeys(roots):
        jobs = (
            published_jobs(root)
            if (root / "manifest.json").exists()
            else local_jobs(root)
        )
        for name, job, rows in jobs:
            if effort and job["effort"] != effort:
                continue
            task = {
                k: v
                for k, v in job["task"].items()
                if v is not None
                and k not in ("trials", "repetitions", "grids", "frequency_protocol")
            }
            task.update(protocol=job["protocol"], prompt=job["prompt"])
            model = job["model"]
            # The original study requested original detail for the OpenAI profiles.
            detail = model.get(
                "detail", "original" if model["id"].startswith("openai/") else "default"
            )
            key = model["id"], job["effort"], model["width"], detail
            panels = groups[json.dumps(task, sort_keys=True)][key]
            for r in rows:
                panels[r["rows"], r["cols"]].append(r)
    return groups


def samples(rows, metric="points"):
    out = defaultdict(list)
    for r in rows:
        value = r.get(metric)
        if value is not None:
            out[tuple(r["grid"])].append(
                len(value) if metric == "hallucinated" else value
            )
    return out


def hallucination_rate(panels, grids):
    """Pool distinct guesses per reply within sizes, then weight sizes equally."""
    rates = []
    for grid in grids:
        absent = guesses = 0
        for row in panels.get(grid, []):
            if row["points"] is None:
                return None
            if row["status"] == "ok":
                absent += len(set(row["hallucinated"]))
                guesses += len(set(row["predicted"]))
        if not guesses:
            return None
        rates.append(absent / guesses)
    return mean(rates) if rates else None


def estimate(panels, grids, metric="points"):
    rng = np.random.default_rng(42)
    means = []
    draws = []
    for grid in grids:
        rows = panels.get(grid, [])
        if not rows or any(r["points"] is None for r in rows):
            return None, "–"
        values = list(map(mean, samples(rows, metric).values()))
        if not values:
            return None, "–"
        means.append(mean(values))
        if len(values) > 1:
            draws.append(rng.choice(values, (10000, len(values))).mean(axis=1))
    ci = "–"
    if len(draws) == len(grids):
        lo, hi = np.percentile(np.mean(draws, axis=0), [2.5, 97.5])
        ci = f"{lo:.1%}–{hi:.1%}" if metric == "points" else f"{lo:.2f}–{hi:.2f}"
    return mean(means), ci


def leaderboard(roots, effort=None):
    blocks = []
    for signature, models in merge(roots, effort).items():
        task = json.loads(signature)
        search = task["type"] == "word_search"
        grids = sorted(set().union(*models.values()))
        title = f"{task['type']} · {task['language']} · v{task['protocol']} · {len(grids)} grids"
        table = Table(
            "Model",
            "Effort",
            "Found" if search else "Exact",
            "95% CI",
            *(["Hall. rate", "Hall./reply", "95% CI"] if search else []),
            "Bad",
            "N",
            "USD",
            "Tokens",
            title=title,
            padding=0,
        )
        ranked = []
        for (model, e, width, detail), panels in models.items():
            score, ci = estimate(panels, grids)
            label = model.split("/")[-1]
            if sum(k[:2] == (model, e) for k in models) > 1:
                label += f"@{width}/{detail}"
            cells = [
                label,
                e,
                "–" if score is None else f"{score:.1%}",
                ci,
            ]
            if search:
                rate = hallucination_rate(panels, grids)
                cells.append("–" if rate is None else f"{rate:.1%}")
                hall, hci = estimate(panels, grids, "hallucinated")
                cells.extend(["–" if hall is None else f"{hall:.2f}", hci])
            rows = [r for g in panels.values() for r in g]
            usd = sum(r["usd"] or 0 for r in rows)
            unknown = any(r["usd"] is None or r["unknown_cost"] for r in rows)
            cells.extend(
                [
                    str(sum(r["status"] != "ok" for r in rows)),
                    str(len(rows)),
                    f"{usd:.4f}" + (" + ?" if unknown else ""),
                    f"{sum(r['tokens'] or 0 for r in rows):,}",
                ]
            )
            ranked.append((score if score is not None else -1, cells))
        for _, cells in sorted(ranked, reverse=True):
            table.add_row(*cells)
        blocks.append(table)
    if not blocks:
        raise ValueError("No matching results")
    blocks.append(
        Text(
            "– unavailable, including sizes with no guesses for Hall. rate. Bad = invalid or failed trials."
        )
    )
    return Group(*blocks)
