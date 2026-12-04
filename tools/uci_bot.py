#!/usr/bin/env python3
"""
Run any of our bots as a UCI engine, so fastchess / cutechess-cli can play it.

  python tools/uci_bot.py my_bot                  # the bot under development
  python tools/uci_bot.py versions/v3.py          # a frozen snapshot
  python tools/uci_bot.py house_bots/level2.py    # anything with get_move(board, time_limit)

It mimics the arena's worker (core/worker.py): the bot is imported fresh for every
game (on `ucinewgame`), the board is rebuilt from the start position and the full
move list for every move (chess960=True), `go movetime N` becomes
get_move(board, N / 1000), and the bot's own prints go to stderr so they can never
corrupt the protocol. A crash or a non-move answer is sent as `bestmove 0000`,
which the tournament manager scores as a loss, like the arena would.

Used by tools/sprt.py. Local tooling only: never submitted.
"""

import importlib.util
import itertools
import os
import sys
import time
import traceback
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
NAMED = {"my_bot": KIT / "my_bot" / "bot.py",
         "level1": KIT / "house_bots" / "level1.py",
         "level2": KIT / "house_bots" / "level2.py",
         "random": KIT / "examples" / "random_bot.py",
         "greedy": KIT / "examples" / "greedy_bot.py"}
_count = itertools.count()


def resolve(spec):
    p = Path(NAMED.get(spec, spec))
    if not p.is_absolute():
        p = (KIT / p) if (KIT / p).exists() else p.resolve()
    if p.is_dir():
        p = p / "bot.py"
    if not p.is_file():
        sys.exit(f"uci_bot: no bot at {spec}")
    return p


def load(path):
    spec = importlib.util.spec_from_file_location(f"uci_bot_{next(_count)}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: uci_bot.py BOT")
    path = resolve(sys.argv[1])
    name = sys.argv[2] if len(sys.argv) > 2 else (path.parent.name if path.name == "bot.py" else path.stem)

    # Protocol on a private copy of stdout; everything the bot prints goes to stderr.
    proto = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    sys.path.insert(0, str(path.parent))

    import chess

    def send(line):
        proto.write(line + "\n")
        proto.flush()

    bot = load(path)
    start_fen, moves = chess.STARTING_FEN, []

    for raw in sys.stdin:
        tokens = raw.split()
        if not tokens:
            continue
        cmd = tokens[0]
        if cmd == "uci":
            send(f"id name {name}")
            send("id author YSL TWIZZY")
            send("option name UCI_Chess960 type check default true")
            send("uciok")
        elif cmd == "isready":
            send("readyok")
        elif cmd == "ucinewgame":
            bot = load(path)                       # fresh globals, like a fresh arena process
        elif cmd == "position":
            if "moves" in tokens:
                i = tokens.index("moves")
                head, moves = tokens[1:i], tokens[i + 1:]
            else:
                head, moves = tokens[1:], []
            start_fen = chess.STARTING_FEN if head[0] == "startpos" else " ".join(head[1:])
        elif cmd == "go":
            args = dict(zip(tokens[1::2], tokens[2::2]))
            board = chess.Board(start_fen, chess960=True)
            for uci in moves:
                board.push_uci(uci)
            if "movetime" in args:
                limit = int(args["movetime"]) / 1000
            elif "wtime" in args:                  # a clock instead of a fixed time: spend a slice of it
                left = int(args["wtime" if board.turn == chess.WHITE else "btime"]) / 1000
                limit = max(0.05, min(1.0, left / 30))
            else:
                limit = 0.25
            t0 = time.perf_counter()
            try:
                move = bot.get_move(board, limit)
            except Exception:
                traceback.print_exc(file=sys.stderr)
                move = None
            ms = int(1000 * (time.perf_counter() - t0))
            info = getattr(bot, "LAST_INFO", None) or {}
            parts = [f"info time {ms}"]
            if isinstance(info.get("depth"), int):
                parts.append(f"depth {info['depth']}")
            if isinstance(info.get("nodes"), int):
                parts.append(f"nodes {info['nodes']}")
            if isinstance(info.get("score"), int) and abs(info["score"]) < 30000:
                parts.append(f"score cp {info['score']}")
            else:                                  # bots without LAST_INFO (house bots): a neutral
                parts.append("score cp 0")         # score only so fastchess doesn't warn every move
            send(" ".join(parts))
            send(f"bestmove {move.uci() if isinstance(move, chess.Move) else '0000'}")
        elif cmd == "quit":
            break
        # setoption, stop, ponderhit, debug: nothing to do (the bot always plays Chess960 rules)


if __name__ == "__main__":
    main()
