"""Deterministic speed and behaviour check: a fixed-depth search of 8 fixed positions.

    python tools/bench.py                 # depth 5: total nodes, time, nodes/s
    python tools/bench.py --depth 6
    python tools/bench.py --eval          # also microseconds per evaluate() call
    python tools/bench.py --bot versions/v2.py

Each position is searched by a freshly imported bot (empty tables) through its
bench_search(board, depth), so the node count depends only on the code: a speed-only
change must leave it identical. Owned by B1 (docs/PLAN.md).
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import SCREEN_POSITIONS, chess960_board, load_bot, resolve_bot  # noqa: E402

# Chess960 start #518 (the standard setup) + the 7 fixed middlegame/endgame FENs.
BENCH = [p for p in SCREEN_POSITIONS if p[0] == "960 start #518" or not p[0].startswith("960 start")]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bot", default="my_bot", help="bot folder or .py file (default: my_bot)")
    ap.add_argument("--depth", type=int, default=5)
    ap.add_argument("--eval", action="store_true", help="also time evaluate() (microseconds per call)")
    ap.add_argument("--quiet", action="store_true", help="only the summary line")
    args = ap.parse_args()

    path = resolve_bot(args.bot)
    total_nodes, total_time = 0, 0.0
    for name, fen in BENCH:
        bot = load_bot(path)
        board = chess960_board(fen)
        t = time.perf_counter()
        move, score, nodes = bot.bench_search(board, args.depth)
        dt = time.perf_counter() - t
        total_nodes += nodes
        total_time += dt
        if not args.quiet:
            print(f"  {name:20s} {move.uci():6s} {score:7d} {nodes:9d} nodes {dt:6.2f} s")
    nps = int(total_nodes / total_time) if total_time else 0
    print(f"bench: {total_nodes} nodes, {nps} nodes/s, {total_time:.2f} s  (depth {args.depth} on {len(BENCH)} positions)")

    if args.eval:
        bot = load_bot(path)
        boards = [chess960_board(fen) for _, fen in BENCH]
        reps = 2000
        t = time.perf_counter()
        for _ in range(reps):
            for b in boards:
                bot.evaluate(b)
        us = (time.perf_counter() - t) / (reps * len(boards)) * 1e6
        print(f"eval: {us:.2f} us per evaluate() call")


if __name__ == "__main__":
    main()
