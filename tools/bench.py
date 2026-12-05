"""Deterministic speed and behaviour check: a fixed-depth search of 8 fixed positions.

    python tools/bench.py                 # depth 5: total nodes, time, nodes/s
    python tools/bench.py --depth 6
    python tools/bench.py --eval          # also microseconds per evaluate() call
    python tools/bench.py --bot versions/v2.py
    python tools/bench.py --selftest      # behaviour cases that must pass (exit code 1 if not)
    python tools/bench.py --nps-only --opt USE_RFP=1   # just "nps: N" for these options (--nps-scale)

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

# --selftest: (name, FEN, move the bot must play at 0.25 s). Later bundles add their cases.
SELFTEST = [
    ("mate on the 200th ply", "r5k1/8/8/8/8/8/5PPP/6K1 b - - 0 100", "a8a1"),
    ("mate on the 100th quiet half-move", "6k1/5ppp/8/8/8/8/8/R5K1 w - - 99 120", "a1a8"),
]


def selftest(path):
    """Fresh import per case; returns the number of failures."""
    fails = 0
    for name, fen, want in SELFTEST:
        bot = load_bot(path)
        move = bot.get_move(chess960_board(fen), 0.25)
        ok = move.uci() == want
        fails += not ok
        print(f"  {'OK  ' if ok else 'FAIL'}  {name}: played {move.uci()}, want {want}")
    print(f"selftest: {len(SELFTEST) - fails}/{len(SELFTEST)} passed")
    return fails


def apply_opts(bot, opts):
    """NAME=VALUE strings -> module constants, converted like tools/uci_bot.py does."""
    for o in opts:
        name, text = o.split("=", 1)
        old = getattr(bot, name)
        if type(old) is bool:
            value = text.strip().lower() in ("1", "true", "yes", "on")
        elif type(old) is int:
            value = int(round(float(text)))
        else:
            value = float(text)
        setattr(bot, name, value)
    hook = getattr(bot, "on_options_changed", None)
    if opts and callable(hook):
        hook()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bot", default="my_bot", help="bot folder or .py file (default: my_bot)")
    ap.add_argument("--depth", type=int, default=5)
    ap.add_argument("--eval", action="store_true", help="also time evaluate() (microseconds per call)")
    ap.add_argument("--quiet", action="store_true", help="only the summary line")
    ap.add_argument("--selftest", action="store_true", help="only the behaviour cases; exit 1 on a miss")
    ap.add_argument("--opt", action="append", default=[], metavar="NAME=VALUE",
                    help="set a bot constant before searching, like a UCI option (repeatable)")
    ap.add_argument("--nps-only", action="store_true", help="print only 'nps: N' (for sprt.py --nps-scale)")
    args = ap.parse_args()

    path = resolve_bot(args.bot)
    if args.selftest:
        sys.exit(1 if selftest(path) else 0)
    if args.nps_only:
        args.quiet = True
    total_nodes, total_time = 0, 0.0
    for name, fen in BENCH:
        bot = load_bot(path)
        apply_opts(bot, args.opt)
        board = chess960_board(fen)
        t = time.perf_counter()
        move, score, nodes = bot.bench_search(board, args.depth)
        dt = time.perf_counter() - t
        total_nodes += nodes
        total_time += dt
        if not args.quiet:
            print(f"  {name:20s} {move.uci():6s} {score:7d} {nodes:9d} nodes {dt:6.2f} s")
    nps = int(total_nodes / total_time) if total_time else 0
    if args.nps_only:
        print(f"nps: {nps}")
        return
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
