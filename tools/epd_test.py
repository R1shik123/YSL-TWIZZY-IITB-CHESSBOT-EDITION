#!/usr/bin/env python3
"""
Tactical regression test: how many test-suite positions does the bot solve on a fixed budget?

  python tools/epd_test.py                               # my_bot, WAC (300), 10000 nodes each
  python tools/epd_test.py --bot runs/base.py --nodes 10000
  python tools/epd_test.py --time 0.25                   # time budget instead of nodes
  python tools/epd_test.py --compare runs/base.py        # which positions changed between two bots

A position counts as solved when the bot's move is one of the EPD's "bm" moves (and none of its
"am" moves). Node-limited runs are deterministic and machine-independent, so a search change
that loses tactics shows up in a minute, before any SPRT. A higher solve rate is NOT proof of
more Elo (WAC is pure tactics); a drop after a pruning change is a red flag worth a look.
Each position gets a fresh import (empty TT). Runs positions in parallel on all cores.
Default suite: tools/books/wac.epd ("Win At Chess", Reinfeld; EPD as distributed with
fsmosca/chess-artist). Local tooling only: never submitted.
"""

import argparse
import importlib.util
import itertools
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import chess

KIT = Path(__file__).resolve().parents[1]
_count = itertools.count()


def bot_path(spec):
    p = Path(spec)
    if not p.is_absolute():
        p = KIT / p
    return p / "bot.py" if p.is_dir() else p


def solve(job):
    path, line, nodes, seconds = job
    board, ops = chess.Board.from_epd(line, chess960=True)   # our suites hold Chess960 positions (castling as O-O-O)
    spec = importlib.util.spec_from_file_location(f"epd_bot_{os.getpid()}_{next(_count)}", path)
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)
    if nodes:
        bot.NODE_LIMIT = nodes
    t0 = time.perf_counter()
    move = bot.get_move(board.copy(), seconds if not nodes else 60.0)
    took = time.perf_counter() - t0
    good = ops.get("bm") or []
    bad = ops.get("am") or []
    ok = (not good or move in good) and move not in bad
    info = getattr(bot, "LAST_INFO", {}) or {}
    return ops.get("id", line[:30]), ok, board.san(move), info.get("depth"), took


def run(path, lines, nodes, seconds, workers):
    jobs = [(path, ln, nodes, seconds) for ln in lines]
    with Pool(workers) as pool:
        return pool.map(solve, jobs, chunksize=1)


def main():
    ap = argparse.ArgumentParser(description="Tactical test-suite solve rate.")
    ap.add_argument("--bot", default="my_bot")
    ap.add_argument("--epd", default=str(KIT / "tools" / "books" / "wac.epd"))
    ap.add_argument("--nodes", type=int, default=10000, help="node budget per position (0 = use --time)")
    ap.add_argument("--time", type=float, default=0.25, help="seconds per position when --nodes 0")
    ap.add_argument("--limit", type=int, help="only the first N positions")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--compare", help="a second bot: list positions solved by only one of them")
    ap.add_argument("--show-fails", action="store_true")
    args = ap.parse_args()
    if args.time and not args.nodes:
        args.nodes = None
    lines = [ln.strip() for ln in open(args.epd, encoding="utf-8") if ln.strip() and not ln.startswith("#")]
    lines = lines[:args.limit] if args.limit else lines
    good = []
    for ln in lines:                   # skip entries whose FEN and move disagree (e.g. castling rights lost)
        try:
            chess.Board.from_epd(ln, chess960=True)
            good.append(ln)
        except ValueError:
            pass
    if len(good) < len(lines):
        print(f"skipped {len(lines) - len(good)} unparseable position(s) of {len(lines)}")
    lines = good
    budget = f"{args.nodes} nodes" if args.nodes else f"{args.time} s"
    t0 = time.perf_counter()
    res = run(bot_path(args.bot), lines, args.nodes, args.time, args.workers)
    solved = sum(r[1] for r in res)
    depths = [r[3] for r in res if isinstance(r[3], int)]
    print(f"{args.bot}: {solved}/{len(res)} solved ({100 * solved / len(res):.1f}%) at {budget}, "
          f"mean depth {sum(depths) / max(1, len(depths)):.1f}, {time.perf_counter() - t0:.0f} s")
    if args.show_fails:
        print("  missed: " + ", ".join(f"{r[0]} ({r[2]})" for r in res if not r[1]))
    if args.compare:
        other = run(bot_path(args.compare), lines, args.nodes, args.time, args.workers)
        s2 = sum(r[1] for r in other)
        print(f"{args.compare}: {s2}/{len(other)} solved")
        only_a = [a[0] for a, b in zip(res, other) if a[1] and not b[1]]
        only_b = [b[0] for a, b in zip(res, other) if b[1] and not a[1]]
        print(f"  only {args.bot}: {', '.join(only_a) or '-'}")
        print(f"  only {args.compare}: {', '.join(only_b) or '-'}")


if __name__ == "__main__":
    main()
