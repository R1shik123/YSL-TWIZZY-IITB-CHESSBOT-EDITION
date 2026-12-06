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

Tuning and fast tests:
  * Every module-level UPPERCASE int/float/bool in the bot (search margins, feature flags,
    eval weights) is announced as a UCI option and can be set with `setoption name X value Y`
    (fastchess: `option.X=Y`). If the bot defines on_options_changed(), it is called after a
    change so derived tables can be rebuilt. This is how tools/spsa.py and A/B tests of a
    feature flag work without copying files.
  * `go nodes N` sets the bot's NODE_LIMIT = N (if it has one) and gives it a generous time
    limit: node-limited games do not depend on CPU speed or load, so they can run on every
    hyperthread and on any cloud machine and still compare versions fairly.

Used by tools/sprt.py, tools/spsa.py, tools/datagen.py. Local tooling only: never submitted.
"""

import importlib.util
import itertools
import json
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


def tunables(bot):
    """Module-level UPPERCASE ints/floats/bools: the knobs a tuner or an A/B test may turn."""
    out = {}
    for name, value in vars(bot).items():
        if name.isupper() and not name.startswith("_") and type(value) in (int, float, bool):
            out[name] = value
    return out


def parse_value(old, text):
    if type(old) is bool:
        return text.strip().lower() in ("1", "true", "yes", "on")
    if type(old) is int:
        return int(round(float(text)))
    return float(text)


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
    engine_name = name                             # (the option loop below reuses `name`)
    used = False                                   # has this module searched a move yet?
    timelog = [] if os.environ.get("UCI_TIMELOG") else None   # sprt.py --docker: per-move times, kept in
    timelog_path = (f"{os.environ['UCI_TIMELOG']}-{os.getpid()}-{os.urandom(4).hex()}.jsonl"  # memory and
                    if timelog is not None else None)                                       # written after the game
    ff_tag = f"{os.getpid()}-{os.urandom(4).hex()}"

    def flush_timelog():
        """Write the buffered per-move times. Called only between games and at exit, never inside a
        move's clock (p1-16: no disk I/O between `go` and `bestmove`)."""
        if timelog:
            with open(timelog_path, "a") as f:
                f.write("".join(timelog))
            timelog.clear()
        # FastBoard probation (A1, D1-082): one line per game a FastBoard bot played, saying whether any
        # move fell back to the reference board (bot.LAST_INFO["fast_fallback"] is sticky for the game).
        # The farm uploads runs/docker-time-*.jsonl from every batch, Docker or not.
        if used and getattr(bot, "USE_FASTBOARD", False):
            path = Path(__file__).resolve().parent.parent / "runs" / f"docker-time-ff-{ff_tag}.jsonl"
            path.parent.mkdir(exist_ok=True)
            with open(path, "a") as f:
                f.write(json.dumps({"name": engine_name, "fen": start_fen, "moves": len(moves),
                                    "fast_fallback": bool(getattr(bot, "LAST_INFO", {}).get("fast_fallback"))}) + "\n")
    start_fen, moves = chess.STARTING_FEN, []
    options = {}                                   # survive the per-game reload

    def apply_options(module):
        known = tunables(module)
        for name, text in options.items():
            if name in known:
                setattr(module, name, parse_value(known[name], text))
        hook = getattr(module, "on_options_changed", None)
        if options and callable(hook):
            hook()

    for raw in sys.stdin:
        tokens = raw.split()
        if not tokens:
            continue
        cmd = tokens[0]
        if cmd == "uci":
            send(f"id name {name}")
            send("id author YSL TWIZZY")
            send("option name UCI_Chess960 type check default true")
            for name, value in tunables(bot).items():
                send(f"option name {name} type string default {value}")
            send("uciok")
        elif cmd == "isready":
            send("readyok")
        elif cmd == "setoption" and "name" in tokens and "value" in tokens:
            name = " ".join(tokens[tokens.index("name") + 1:tokens.index("value")])
            if name != "UCI_Chess960":
                options[name] = " ".join(tokens[tokens.index("value") + 1:])
                apply_options(bot)
        elif cmd == "ucinewgame":
            flush_timelog()                        # the previous game is over
            if used:                               # fresh globals, like a fresh arena process; a module that
                bot = load(path)                   # hasn't searched yet is already fresh (p1-16: no second
                apply_options(bot)                 # import that could land inside move 1's clock)
                used = False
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
            if hasattr(bot, "NODE_LIMIT"):
                bot.NODE_LIMIT = int(args["nodes"]) if "nodes" in args else None
            if "nodes" in args:
                limit = 10.0                       # node-limited: the bot stops on NODE_LIMIT
            elif "movetime" in args:
                limit = int(args["movetime"]) / 1000
            elif "wtime" in args:                  # a game clock (lichess): play the arena's fixed per-move time
                left = int(args["wtime" if board.turn == chess.WHITE else "btime"]) / 1000
                fixed = float(os.environ.get("UCI_FIXED_TIME", "0.25"))
                limit = max(0.05, min(fixed, left / 10))   # never flag: at most a tenth of what is left
            else:
                limit = 0.25
            used = True
            t0 = time.perf_counter()
            try:
                move = bot.get_move(board, limit)
            except Exception:
                traceback.print_exc(file=sys.stderr)
                move = None
            ms = int(1000 * (time.perf_counter() - t0))
            if timelog is not None:                # p1-16: time inside get_move, matched later to fastchess's PGN
                timelog.append(json.dumps({"name": engine_name, "fen": start_fen, "moves": len(moves),
                                           "legal": board.legal_moves.count(),
                                           "ms": round(1000 * (time.perf_counter() - t0), 2)}) + "\n")
            info = getattr(bot, "LAST_INFO", None) or {}
            parts = [f"info time {ms}"]
            if isinstance(info.get("depth"), int):
                parts.append(f"depth {info['depth']}")
            if isinstance(info.get("nodes"), int):
                parts.append(f"nodes {info['nodes']}")
            score = info.get("score")
            if isinstance(score, int):
                if abs(score) >= getattr(bot, "MATE_BOUND", 30000):
                    sign = 1 if score > 0 else -1
                    mate = getattr(bot, "MATE", None)
                    distance = (mate - abs(score) + 1) // 2 if isinstance(mate, int) else 1
                    parts.append(f"score mate {sign * distance}")
                else:
                    parts.append(f"score cp {score}")
            send(" ".join(parts))
            send(f"bestmove {move.uci() if isinstance(move, chess.Move) else '0000'}")
        elif cmd == "quit":
            break
    flush_timelog()
    memlog = os.environ.get("UCI_MEMLOG")   # sprt.py --docker: peak memory per game (p1-12)
    if memlog:
        peak = 0
        try:
            import resource   # tools only: bot.py must not import it
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        except ImportError:
            pass
        try:   # the container's own cgroup peak (cgroup v2), what the arena's 256 MB limit counts
            peak = max(peak, int(open("/sys/fs/cgroup/memory.peak").read()))
        except (OSError, ValueError):
            pass
        with open(memlog, "a") as f:
            f.write(f"{peak}\n")
        # setoption, stop, ponderhit, debug: nothing to do (the bot always plays Chess960 rules)


if __name__ == "__main__":
    main()
