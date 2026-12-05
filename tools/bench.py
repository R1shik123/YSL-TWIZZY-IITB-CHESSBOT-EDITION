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

import chess

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import SCREEN_POSITIONS, chess960_board, load_bot, resolve_bot  # noqa: E402

# Chess960 start #518 (the standard setup) + the 7 fixed middlegame/endgame FENs.
BENCH = [p for p in SCREEN_POSITIONS if p[0] == "960 start #518" or not p[0].startswith("960 start")]

# --selftest: (name, FEN, move the bot must play at 0.25 s). Later bundles add their cases.
SELFTEST = [
    ("mate on the 200th ply", "r5k1/8/8/8/8/8/5PPP/6K1 b - - 0 100", "a8a1"),
    ("mate on the 100th quiet half-move", "6k1/5ppp/8/8/8/8/8/R5K1 w - - 99 120", "a1a8"),
]

# Root draw guard (p1-08): (name, FEN, move, does it end the game in a draw at once?).
DRAW_CASES = [
    ("mate on the 100th half-move is a win, not a draw", "6k1/5ppp/8/8/8/8/8/R5K1 w - - 99 120", "a1a8", False),
    ("the 200th ply is a draw", "8/8/8/4k3/8/8/4K3/4R3 b - - 0 100", "e5d5", True),
]

# SEE cases from BUILD_SPEC Appendix C: (name, FEN with white to move, capture, exact SEE value).
SEE_CASES = [
    ("rook takes an undefended pawn", "4k3/8/8/4p3/8/8/8/4R1K1 w - - 0 1", "e1e5", 100),
    ("rook takes a pawn defended by a pawn", "4k3/8/3p4/4p3/8/8/8/4R1K1 w - - 0 1", "e1e5", -400),
    ("x-ray: a second rook behind recaptures", "4r1k1/8/8/4p3/8/8/4R3/4R1K1 w - - 0 1", "e2e5", 100),
    ("pawn takes a knight defended by a pawn", "4k3/8/5p2/4n3/3P4/8/8/4K3 w - - 0 1", "d4e5", 220),
    ("pawn takes a bishop defended by a pawn", "4k3/8/1p6/2b5/3P4/8/8/4K3 w - - 0 1", "d4c5", 230),
    ("RxR RxR QxR, nothing left to recapture", "3r2k1/3r4/8/8/8/8/3R4/3Q2K1 w - - 0 1", "d2d7", 500),
    ("RxR RxR, queen would then fall to the king", "3rk3/3r4/8/8/8/8/3R4/3Q2K1 w - - 0 1", "d2d7", 0),
    ("en passant, undefended", "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6", 100),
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
    total = len(SELFTEST)
    bot = load_bot(path)
    if hasattr(bot, "_draws_at_once"):
        for name, fen, uci, want in DRAW_CASES:
            got = bot._draws_at_once(chess960_board(fen), chess.Move.from_uci(uci))
            ok = got == want
            fails += not ok
            total += 1
            print(f"  {'OK  ' if ok else 'FAIL'}  draw guard, {name}: {got}, want {want}")
    if hasattr(bot, "see"):
        for name, fen, uci, want in SEE_CASES:
            got = bot.see(chess960_board(fen), chess.Move.from_uci(uci))
            ok = got == want
            fails += not ok
            total += 1
            print(f"  {'OK  ' if ok else 'FAIL'}  SEE {name}: {got}, want {want}")
    print(f"selftest: {total - fails}/{total} passed")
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
