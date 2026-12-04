#!/usr/bin/env python3
"""
Sequential tests with fastchess: the match stops as soon as the result is clear.

  python tools/sprt.py --b versions/v3.py                  # my_bot vs v3 at 0.25 s/move, SPRT [0, 10]
  python tools/sprt.py --b versions/v3.py --elo1 5         # finer test for a smaller change
  python tools/sprt.py --b level2 --games 200 --no-sprt    # fixed-length match, no early stop
  python tools/sprt.py --b versions/v3.py --st 1.0         # finals time limit
  python tools/sprt.py --b stockfish1500 --games 100 --no-sprt   # real Stockfish (Elo-limited), half our time

Why: tools/match.py plays a fixed number of games. An SPRT (sequential probability
ratio test) reads the result after every game pair and stops when it can accept
(H1: "A is at least ELO1 stronger") or reject (H0: "A is at most ELO0 stronger")
with error rates alpha/beta. Big gains get accepted in a few hundred games, duds get
rejected early, and nobody stops a run because the score "looks good".
fastchess also reports pentanomial statistics (game pairs on the same opening), which
are tighter than counting single games.

How it mimics the arena: Chess960 starts (tools/books/chess960.epd, all 960),
st = the per-move limit with a 50 ms margin (the arena's tolerance), draw at 100 moves
(the 200-ply cap), each bot imported fresh per game via tools/uci_bot.py.
It does NOT run rule variants (fastchess only knows standard and Chess960): for those
use tools/match.py --variant NAME, which runs the kit's own referee.

Needs the fastchess binary (MIT licence), from https://github.com/Disservin/fastchess/releases
(v1.8.3-alpha or later): put it at tools/bin/fastchess (fastchess.exe on Windows), point
$FASTCHESS at it, or have it on PATH. Local tooling only: never submitted.
"""

import argparse
import datetime as dt
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
BOOK = KIT / "tools" / "books" / "chess960.epd"
ADAPTER = KIT / "tools" / "uci_bot.py"


def find_fastchess(explicit):
    for candidate in (explicit, os.environ.get("FASTCHESS"),
                      KIT / "tools" / "bin" / "fastchess", KIT / "tools" / "bin" / "fastchess.exe",
                      shutil.which("fastchess")):
        if candidate and Path(candidate).is_file():
            return str(candidate)
    sys.exit("fastchess not found: download it from https://github.com/Disservin/fastchess/releases "
             "into tools/bin/ (or set FASTCHESS)")


def ensure_book():
    if BOOK.is_file():
        return
    import chess
    BOOK.parent.mkdir(parents=True, exist_ok=True)
    BOOK.write_text("".join(chess.Board.from_chess960_pos(i).epd() + "\n" for i in range(960)))


STOCKFISH = {"stockfish-skill0": {"Skill Level": 0}, "stockfish1320": {"UCI_LimitStrength": "true", "UCI_Elo": 1320},
             "stockfish1500": {"UCI_LimitStrength": "true", "UCI_Elo": 1500},
             "stockfish2100": {"UCI_LimitStrength": "true", "UCI_Elo": 2100},
             "stockfish2800": {"UCI_LimitStrength": "true", "UCI_Elo": 2800}}


def engine_args(spec, name, st):
    """fastchess -engine options for a Python bot (via uci_bot.py) or an Elo-limited Stockfish."""
    if spec in STOCKFISH:
        sf = os.environ.get("STOCKFISH_PATH") or shutil.which("stockfish") or "/usr/games/stockfish"
        if not Path(sf).is_file():
            sys.exit("Stockfish not found: install it (apt/brew) or set STOCKFISH_PATH")
        opts = [f"option.{k}={v}" for k, v in {"Threads": 1, "Hash": 16, **STOCKFISH[spec]}.items()]
        # the kit's practice wrappers give Stockfish half the time limit; do the same
        return ["-engine", f"cmd={sf}", f"name={name}", f"st={st * 0.5}", *opts]
    return ["-engine", f"cmd={sys.executable}", f"args={ADAPTER} {spec}", f"name={name}", f"st={st}"]


def label(spec):
    p = Path(spec)
    if p.name == "bot.py":
        return p.parent.name
    return p.stem if p.suffix == ".py" else spec


def main():
    ap = argparse.ArgumentParser(description="SPRT / fixed matches between two bots with fastchess.")
    ap.add_argument("--a", default="my_bot", help="bot under test (default my_bot)")
    ap.add_argument("--b", required=True, help="baseline: versions/vN.py, level2, a .py file or folder")
    ap.add_argument("--st", type=float, default=0.25, help="seconds per move (default 0.25 = Round 1)")
    ap.add_argument("--margin-ms", type=int, default=50, help="time margin before a loss on time (arena: 50)")
    ap.add_argument("--elo0", type=float, default=0.0)
    ap.add_argument("--elo1", type=float, default=10.0)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--beta", type=float, default=0.05)
    ap.add_argument("--no-sprt", action="store_true", help="play exactly --games games")
    ap.add_argument("--games", type=int, default=4000, help="maximum games (default 4000)")
    ap.add_argument("--concurrency", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument("--seed", type=int, help="opening order seed (default: random, printed)")
    ap.add_argument("--affinity", action="store_true", help="pin engines to cores (steadier timing)")
    ap.add_argument("--fastchess", help="path to the fastchess binary")
    ap.add_argument("--verbose", action="store_true", help="also print every game start/finish line")
    args = ap.parse_args()

    fc = find_fastchess(args.fastchess)
    ensure_book()
    seed = args.seed if args.seed is not None else random.randrange(1, 10 ** 6)
    a, b = label(args.a), label(args.b)
    if a == b:
        a, b = a + "-A", b + "-B"
    runs = KIT / "runs"
    runs.mkdir(exist_ok=True)
    stem = runs / f"sprt-{a}-vs-{b}-{dt.datetime.now():%Y%m%d-%H%M%S}"

    cmd = [fc, *engine_args(args.a, a, args.st), *engine_args(args.b, b, args.st),
           "-each", "proto=uci", f"timemargin={args.margin_ms}",
           "-variant", "fischerandom",
           "-openings", f"file={BOOK}", "format=epd", "order=random", "-srand", str(seed),
           "-rounds", str(max(1, args.games // 2)), "-repeat",
           "-concurrency", str(args.concurrency),
           "-maxmoves", "100",
           "-recover",
           "-config", f"outname={stem}.state.json",   # fastchess state file goes to runs/, not the repo root
           "-ratinginterval", "10",
           "-pgnout", f"file={stem}.pgn", "nodes=true",
           "-log", f"file={stem}.log", "level=warn"]
    if not args.no_sprt:
        cmd += ["-sprt", f"elo0={args.elo0}", f"elo1={args.elo1}", f"alpha={args.alpha}",
                f"beta={args.beta}", "model=normalized"]
    if args.affinity:
        cmd += ["-use-affinity"]

    test = "fixed match" if args.no_sprt else f"SPRT [{args.elo0}, {args.elo1}] alpha={args.alpha} beta={args.beta}"
    print(f"{a} vs {b}: {test}, st={args.st}s (+{args.margin_ms} ms), up to {args.games} games, "
          f"concurrency {args.concurrency}, seed {seed}\nPGN: {stem}.pgn\n", flush=True)
    proc = subprocess.Popen(cmd, cwd=KIT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in proc.stdout:          # drop the per-game chatter unless --verbose: summaries stay
        if args.verbose or not line.startswith(("Started game", "Finished game", "Warning; No info line")):
            print(line, end="", flush=True)
    sys.exit(proc.wait())


if __name__ == "__main__":
    main()
