#!/usr/bin/env python3
"""
Sequential tests with fastchess: the match stops as soon as the result is clear.

  python tools/sprt.py --b versions/v3.py                  # my_bot vs v3 at 0.25 s/move, SPRT [0, 10]
  python tools/sprt.py --b versions/v3.py --elo1 5         # finer test for a smaller change
  python tools/sprt.py --b level2 --games 200 --no-sprt    # fixed-length match, no early stop
  python tools/sprt.py --b versions/v3.py --st 1.0         # finals time limit
  python tools/sprt.py --b stockfish1500 --games 100 --no-sprt   # real Stockfish (Elo-limited), half our time
  python tools/sprt.py --b my_bot --a-opt USE_NMP=1 --b-opt USE_NMP=0  # A/B a feature flag, same file
  python tools/sprt.py --b versions/v3.py --nodes 3000 --adjudicate    # fast screen: node-limited, all cores

Node-limited games (--nodes N, needs NODE_LIMIT support in the bot) don't depend on CPU speed
or load, so they can use every hyperthread (and any cloud machine) and stay comparable.
Use them to screen evaluation and pruning ideas fast; confirm with --st 0.25 before merging,
because time-based play is what the arena measures. --adjudicate ends decided or dead games
early (resign at 600 cp for 4 moves both ways, draw after move 40 within 15 cp for 10 moves):
for screening only, never for final confirmation (it hides conversion and endgame bugs).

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
# Node-limited games are deterministic: the same opening and colours replay the same game. 960 starts
# give at most 1920 distinct games, so node-limited runs use 11,520 randomised starts (make_book.py).
NODE_BOOK = KIT / "tools" / "books" / "chess960_r6.epd"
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
# p1-14 Elo ladder: any stockfishNNNN in Stockfish's UCI_Elo range (1320-3190), 100-point steps
STOCKFISH.update({f"stockfish{e}": {"UCI_LimitStrength": "true", "UCI_Elo": e} for e in range(1400, 3200, 100)})


DOCKER_RUN = ("run -i --rm --cpus=1 --memory=256m --network=none -e UCI_MEMLOG=runs/docker-mem.log"
              " -e UCI_TIMELOG=runs/docker-time")


def engine_args(spec, name, st, nodes=None, opts=(), docker=None):
    """fastchess -engine options for a Python bot (via uci_bot.py) or an Elo-limited Stockfish.
    docker=IMAGE runs the bot like the arena (p1-12): its own container per game, 1 CPU, 256 MB, no network."""
    if spec in STOCKFISH:
        sf = os.environ.get("STOCKFISH_PATH") or shutil.which("stockfish") or "/usr/games/stockfish"
        if not Path(sf).is_file():
            sys.exit("Stockfish not found: install it (apt/brew) or set STOCKFISH_PATH")
        opts = [f"option.{k}={v}" for k, v in {"Threads": 1, "Hash": 16, **STOCKFISH[spec]}.items()]
        # the kit's practice wrappers give Stockfish half the time limit; do the same
        limit = [f"nodes={nodes}"] if nodes else [f"st={st * 0.5}"]
        return ["-engine", f"cmd={sf}", f"name={name}", *limit, *opts]
    limit = [f"nodes={nodes}"] if nodes else [f"st={st}"]
    if docker:
        run = ["-engine", "cmd=docker", f"args={DOCKER_RUN} -v {KIT}:/r -w /r {docker} python tools/uci_bot.py {spec} {name}",
               "restart=on"]
    else:
        run = ["-engine", f"cmd={sys.executable}", f"args={ADAPTER} {spec}"]
    return [*run, f"name={name}", *limit, *[f"option.{o}" for o in opts]]


def measure_nps(spec, opts):
    """Bench nodes/s of one engine with its options (fresh imports, 8 fixed positions, depth 5)."""
    cmd = [sys.executable, str(KIT / "tools" / "bench.py"), "--bot", spec, "--nps-only"]
    for o in opts:
        cmd += ["--opt", o]
    out = subprocess.run(cmd, cwd=KIT, capture_output=True, text=True).stdout
    if not out.startswith("nps: "):
        sys.exit(f"--nps-scale: could not bench {spec} (it needs bench_search): {out.strip()[-200:]}")
    return int(out.split()[1])


def nps_budgets(a, a_opt, b, b_opt, nodes):
    """Node budgets for equal thinking time: the faster engine gets `nodes`, the slower one
    nodes x (its nps / the faster nps). Measured twice, alternating, best of each (load noise)."""
    na = max(measure_nps(a, a_opt), 0)
    nb = measure_nps(b, b_opt)
    na = max(na, measure_nps(a, a_opt))
    nb = max(nb, measure_nps(b, b_opt))
    fast = max(na, nb)
    budgets = (round(nodes * na / fast), round(nodes * nb / fast))
    print(f"nps-scale: {a} {na} nodes/s -> {budgets[0]} nodes, {b} {nb} nodes/s -> {budgets[1]} nodes", flush=True)
    return budgets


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
    ap.add_argument("--a-opt", action="append", default=[], metavar="NAME=VALUE",
                    help="set a bot constant for engine A (repeatable), e.g. USE_NMP=0")
    ap.add_argument("--b-opt", action="append", default=[], metavar="NAME=VALUE")
    ap.add_argument("--docker", metavar="IMAGE", help="run each bot in its own container per game like the arena "
                    "(1 CPU, 256 MB, no network; IMAGE has python 3.11 + requirements.txt); Stockfish stays native")
    ap.add_argument("--nodes", type=int, help="node-limited games (bot needs NODE_LIMIT) instead of --st")
    ap.add_argument("--book", help="EPD openings (default: chess960_r6.epd with --nodes, else chess960.epd)")
    ap.add_argument("--adjudicate", action="store_true", help="resign/draw adjudication (screening only)")
    ap.add_argument("--nps-scale", action="store_true",
                    help="with --nodes: measure both engines' nodes/s here (tools/bench.py) and give the slower one "
                         "proportionally fewer nodes, so both think for the same time per move")
    ap.add_argument("--budgets", metavar="NA:NB", help="explicit per-engine node budgets (farm.py passes them)")
    ap.add_argument("--start", type=int, help="play the book in order from line START (1-based) instead of "
                    "randomly: tools/farm/farm.py gives each batch its own disjoint slice")
    args = ap.parse_args()

    fc = find_fastchess(args.fastchess)
    nodes_a = nodes_b = args.nodes
    if args.budgets:
        nodes_a, nodes_b = (int(x) for x in args.budgets.split(":"))
    elif args.nps_scale:
        if not args.nodes:
            sys.exit("--nps-scale needs --nodes")
        nodes_a, nodes_b = nps_budgets(args.a, args.a_opt, args.b, args.b_opt, args.nodes)
    ensure_book()
    seed = args.seed if args.seed is not None else random.randrange(1, 10 ** 6)
    a, b = label(args.a), label(args.b)
    if a == b and not (args.a_opt or args.b_opt):
        a, b = a + "-A", b + "-B"
    runs = KIT / "runs"
    runs.mkdir(exist_ok=True)
    stem = runs / f"sprt-{a}-vs-{b}-{dt.datetime.now():%Y%m%d-%H%M%S}"

    if args.a == args.b and (args.a_opt or args.b_opt):
        a, b = f"{a}[{','.join(args.a_opt) or 'default'}]", f"{b}[{','.join(args.b_opt) or 'default'}]"
    cmd = [fc, *engine_args(args.a, a, args.st, nodes_a, args.a_opt, args.docker),
           *engine_args(args.b, b, args.st, nodes_b, args.b_opt, args.docker),
           "-each", "proto=uci", f"timemargin={args.margin_ms}",
           "-variant", "fischerandom",
           "-openings", f"file={args.book or (NODE_BOOK if args.nodes else BOOK)}", "format=epd", *(["order=sequential", f"start={args.start}"] if args.start else ["order=random"]), "-srand", str(seed),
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
    if args.adjudicate:
        cmd += ["-resign", "movecount=4", "score=600", "twosided=true",
                "-draw", "movenumber=40", "movecount=10", "score=15"]

    test = "fixed match" if args.no_sprt else f"SPRT [{args.elo0}, {args.elo1}] alpha={args.alpha} beta={args.beta}"
    pace = (f"nodes={nodes_a}" if nodes_a == nodes_b else f"nodes {a}={nodes_a} {b}={nodes_b}") if args.nodes else f"st={args.st}s (+{args.margin_ms} ms)"
    print(f"{a} vs {b}: {test}, {pace}, up to {args.games} games, "
          f"concurrency {args.concurrency}, seed {seed}\nPGN: {stem}.pgn\n", flush=True)
    proc = subprocess.Popen(cmd, cwd=KIT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in proc.stdout:          # drop the per-game chatter unless --verbose: summaries stay
        if args.verbose or not line.startswith(("Started game", "Finished game", "Warning; No info line")):
            print(line, end="", flush=True)
    sys.exit(proc.wait())


if __name__ == "__main__":
    main()
