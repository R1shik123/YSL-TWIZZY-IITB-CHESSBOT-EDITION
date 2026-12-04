"""
How deep does the bot search, and how much of its time does it use?

  python tools/depth_screen.py                        # my_bot at 0.25, 0.5 and 1.0 s
  python tools/depth_screen.py --time 0.25            # one limit
  python tools/depth_screen.py --bot versions/v3.py

Calls get_move() in this process on a fixed set of positions (Chess960 starts,
middlegames, endgames), importing the bot afresh for every position so each search
starts from an empty transposition table. Results are comparable between versions
only that way: a warm table makes a short search look deep by reusing an older
search's work.

Depth, nodes and score come from the bot's LAST_INFO dict if it fills one
(my_bot/bot.py does). Time here is measured around get_move() only; the arena's
clock also includes process overhead, so keep the worst case under ~75%.
A quick mechanical check before spending a night on a match, not a substitute for one.
"""

import argparse
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import SCREEN_POSITIONS, chess960_board, load_bot, resolve_bot  # noqa: E402

import chess  # noqa: E402

from core import config  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Time used and depth reached per position.")
    ap.add_argument("--bot", default="my_bot", help="bot folder or .py file (default: my_bot)")
    ap.add_argument("--time", type=float, nargs="+",
                    default=[config.TIME_PER_MOVE[r] for r in ("round1", "round2", "round3")])
    args = ap.parse_args()
    path = resolve_bot(args.bot)
    print(f"{path}\n")

    for limit in args.time:
        print(f"--- {limit} s per move " + "-" * 52)
        print(f"{'position':<22}{'move':<8}{'used':>8}{'of limit':>10}{'depth':>7}{'nodes':>9}{'nodes/s':>10}")
        used, depths = [], []
        for name, fen in SCREEN_POSITIONS:
            bot = load_bot(path)                        # fresh module: empty tables
            board = chess960_board(fen)
            t0 = time.perf_counter()
            move = bot.get_move(board.copy(), limit)
            dt = time.perf_counter() - t0
            info = getattr(bot, "LAST_INFO", {}) or {}
            ok = isinstance(move, chess.Move) and move in board.legal_moves
            shown = board.uci(move) if ok else repr(move)
            depth, nodes = info.get("depth"), info.get("nodes")
            nps = f"{nodes / dt:,.0f}" if nodes and dt > 0 else "-"
            print(f"{name:<22}{shown:<8}{dt * 1000:>6.0f}ms{dt / limit:>10.0%}"
                  f"{depth if depth is not None else '-':>7}{nodes if nodes is not None else '-':>9}{nps:>10}"
                  f"{'' if ok else '  ILLEGAL!'}")
            used.append(dt / limit)
            if depth is not None:
                depths.append(depth)
        summary = f"worst {max(used):.0%} of the limit, mean {statistics.mean(used):.0%}"
        if depths:
            summary += f"; depth median {statistics.median(depths):g}, min {min(depths)}, max {max(depths)}"
        flag = "   <-- too close to the limit" if max(used) > 0.75 else ""
        print(f"{summary}{flag}\n")


if __name__ == "__main__":
    main()
