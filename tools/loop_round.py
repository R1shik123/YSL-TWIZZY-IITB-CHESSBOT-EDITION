"""Relabel a training window and build gated, checked Texel candidates."""

import argparse
import ast
import csv
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import tune
from _common import KIT, resolve_bot


def combine(paths, destination):
    temporary = destination.with_suffix(".tmp")
    rows = 0
    with temporary.open("w", newline="", encoding="utf-8") as output:
        writer = None
        for index, path in enumerate(paths):
            with path.open(newline="", encoding="utf-8-sig") as source:
                reader = csv.DictReader(source)
                if reader.fieldnames is None or "game" not in reader.fieldnames:
                    raise ValueError(f"{path}: expected extract with game IDs")
                if writer is None:
                    writer = csv.DictWriter(output, reader.fieldnames)
                    writer.writeheader()
                if reader.fieldnames != writer.fieldnames:
                    raise ValueError(f"{path}: inconsistent extract columns")
                for row in reader:
                    row["game"] = f"{index}:{row['game']}"
                    writer.writerow(row)
                    rows += 1
    temporary.replace(destination)
    return rows


def replace_weights(source, weights):
    """Replace only the top-level W value, preserving the rest of the file."""
    node, = [statement.value for statement in ast.parse(source).body
             if isinstance(statement, ast.Assign) and len(statement.targets) == 1
             and isinstance(statement.targets[0], ast.Name) and statement.targets[0].id == "W"]
    if not isinstance(node, ast.Dict):
        raise ValueError("expected a literal W dictionary")
    lines = source.splitlines(keepends=True)
    start = sum(map(len, lines[:node.lineno - 1])) + node.col_offset
    end = sum(map(len, lines[:node.end_lineno - 1])) + node.end_col_offset
    return source[:start] + weights + source[end:]


def checked(arguments, logfile, expected=None):
    with logfile.open("w", encoding="utf-8") as log:
        result = subprocess.run([sys.executable, *arguments], cwd=KIT, stdout=log,
                                stderr=subprocess.STDOUT)
    if result.returncode or (expected and expected not in logfile.read_text(encoding="utf-8")):
        raise RuntimeError(f"{arguments[0]} failed. See {logfile}")


def fit(labelled, baseline, original, round_no, label, lam, step, logs):
    options = SimpleNamespace(init=str(baseline), lam=lam, step=step, seed=round_no,
                              pst_sym=True, freeze="mat", epochs=3000, lr=1.0,
                              sections=tune.SECTIONS, drop_hanging=True, max_change=None)
    initial = tune.bot_weights(str(baseline))
    with (logs / f"{label}-fit.log").open("w", encoding="utf-8") as log, redirect_stdout(log):
        for cap in (None, 60):
            options.max_change = cap
            output, k, before, after, result_before, result_after = tune.tune([labelled], options)
            weights = ast.literal_eval(output.read_text(encoding="ascii").partition("=")[2].strip())
            changes = sorted(((name, value - initial[name]) for name, value in weights.items()),
                             key=lambda item: abs(item[1]), reverse=True)
            if abs(changes[0][1]) <= 60:
                break
    largest_weight = max(abs(value) for name, value in weights.items() if name not in tune.MATERIAL_NAMES)
    passed = after < before and result_after <= result_before and largest_weight <= 250 and abs(changes[0][1]) <= 60
    summary = dict(label=label, lam=lam, step=step, k=k, holdout=[before, after],
                   vs_result=[result_before, result_after], largest_weight=largest_weight,
                   changes=changes[:5], cap=options.max_change, passed=passed)
    if passed:
        candidate = KIT / "runs" / f"cand{round_no}{label}.py"
        candidate.write_text(replace_weights(original, weights=output.read_text(encoding="ascii").partition("=")[2].strip()),
                             encoding="utf-8", newline="\n")
        checked(["tools/tune.py", "--check", str(candidate)], logs / f"{label}-parity.log", "2000/2000 positions")
        checked(["tools/check_bot.py", "--bot", str(candidate)], logs / f"{label}-check.log", "0 FAIL")
        summary["candidate"] = str(candidate)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("round", type=int)
    parser.add_argument("csv", type=Path, nargs="+")
    parser.add_argument("--bot", default="my_bot")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 1) - 1))
    parser.add_argument("--half", choices=("A", "B"), help="also fit a half-step of this candidate")
    args = parser.parse_args()
    logs = KIT / "runs" / f"loop-r{args.round}"
    logs.mkdir(parents=True, exist_ok=True)
    original = resolve_bot(args.bot).read_text(encoding="utf-8")
    baseline = logs / "baseline.py"
    if baseline.exists() and original != baseline.read_text(encoding="utf-8"):
        parser.error(f"{logs} already has a different teacher")
    baseline.write_text(original, encoding="utf-8", newline="\n")
    checked(["tools/tune.py", "--check", str(baseline)], logs / "baseline-parity.log", "2000/2000 positions")
    combined = logs / "window.csv"
    rows = combine(args.csv, combined)
    labelled = KIT / "data" / f"win{args.round}_r.csv"
    started = time.monotonic()
    checked(["tools/relabel.py", str(combined), "--bot", str(baseline), "--nodes", "8000",
             "--workers", str(args.workers), "--out", str(labelled)], logs / "relabel.log")
    last_line = (logs / "relabel.log").read_text(encoding="utf-8").splitlines()[-1]
    relabelled = int(last_line.split("(")[1].split()[0])
    rate = round(3600 * relabelled / (time.monotonic() - started))
    print(f"r{args.round}: {rows:,} rows, {relabelled:,} relabelled at {rate:,} rows/hour", flush=True)
    fits = [("A", 0.5, 1.0), ("B", 0.25, 1.0)]
    if args.half:
        fits.append(("H", 0.5 if args.half == "A" else 0.25, 0.5))
    summaries = []
    for label, lam, step in fits:
        summary = fit(labelled, baseline, original, args.round, label, lam, step, logs)
        summaries.append(summary)
        print(json.dumps(summary), flush=True)
    (logs / "summary.json").write_text(json.dumps(dict(rows=rows, relabel_rate=rate, fits=summaries), indent=2),
                                       encoding="utf-8")


if __name__ == "__main__":
    main()
