#!/usr/bin/env python3
"""
Accuracy oracle: fit a feature to OUR conditions before spending a single test game on it.

  python tools/oracle.py build runs/*.pgn --positions 1500 --depth 10 --out tools/books/oracle.jsonl
  python tools/oracle.py score --bot my_bot --opt USE_X=1 --time 0.25
  python tools/oracle.py score --bot my_bot --opt USE_X=1 --vs-opt USE_X=0        # paired comparison

build: samples real positions from our games (ply >= 8, game not over) and has Stockfish score
EVERY legal move once (MultiPV = all moves, fixed depth), stored as win% for the mover.
score: plays the bot on every position at the real per-move limit (fresh import per position, the
arena's time policy, Chess960 boards) and looks its move up: loss = best win% - win% of our move.
Reports mean loss, blunders (>= 30 points lost), and with --vs-opt a PAIRED comparison of two
settings on the same positions (mean difference +/- 95%), which needs far fewer samples than games.
Each setting costs positions x 0.25 s of CPU, parallel on all cores: a 1500-position check takes
~1-2 min on 8 cores. Use it to sweep or SPSA-tune a feature's parameters, and only send the best
setting to a timed SPRT. The oracle is a proxy: it ignores what happens between moves of a game, so
the SPRT stays the final judge. Local tooling only (Stockfish is used offline, never in bot.py).
"""

import argparse
import importlib.util
import itertools
import json
import math
import os
import random
import shutil
import sys
from multiprocessing import Pool
from pathlib import Path

import chess
import chess.engine
import chess.pgn

KIT = Path(__file__).resolve().parents[1]
_count = itertools.count()


def winp(cp):
    return 100.0 / (1.0 + math.exp(-0.00368208 * cp))


def _score_all(job):
    fen, depth, sf = job
    board = chess.Board(fen, chess960=True)
    eng = chess.engine.SimpleEngine.popen_uci(sf)
    eng.configure({"Threads": 1, "Hash": 16})
    n = board.legal_moves.count()
    infos = eng.analyse(board, chess.engine.Limit(depth=depth), multipv=n)
    eng.quit()
    scores = {}
    for info in infos:
        if info.get("pv"):
            cp = max(-2000, min(2000, info["score"].pov(board.turn).score(mate_score=10000)))
            scores[info["pv"][0].uci()] = round(winp(cp), 2)
    return {"fen": fen, "w": scores} if len(scores) == n else None


def build(args):
    sf = args.stockfish or os.environ.get("STOCKFISH_PATH") or shutil.which("stockfish") or "/usr/games/stockfish"
    rng = random.Random(args.seed)
    fens = []
    for path in args.pgn:
        with open(path, encoding="utf-8", errors="replace") as f:
            while (g := chess.pgn.read_game(f)) is not None:
                b = g.board()
                for i, mv in enumerate(g.mainline_moves()):
                    if i >= 8 and not b.is_game_over() and b.legal_moves.count() > 1:
                        fens.append(b.fen())
                    b.push(mv)
    rng.shuffle(fens)
    fens = list(dict.fromkeys(fens))[:args.positions]
    with Pool(args.workers) as pool:
        rows = [r for r in pool.imap_unordered(_score_all, [(f, args.depth, sf) for f in fens]) if r]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"oracle: {len(rows)} positions, every legal move scored at depth {args.depth} -> {args.out}")


def _load(path, opts, tag):
    spec = importlib.util.spec_from_file_location(f"oracle_{tag}_{os.getpid()}_{next(_count)}", path)
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)
    for k, v in opts.items():
        cur = getattr(bot, k)
        setattr(bot, k, (v.lower() in ("1", "true")) if isinstance(cur, bool) else type(cur)(float(v)))
    if opts and hasattr(bot, "on_options_changed"):
        bot.on_options_changed()
    return bot


def node_budget(path, opts, seconds, rows):
    """Nodes this setting searches in its real search time (its own nodes/s, measured on this machine)."""
    import time as _t
    bot = _load(path, opts, "nps")
    search = min(getattr(bot, "HARD_STOP", 0.7) * seconds, seconds - getattr(bot, "HARD_MARGIN", 0.0))
    nodes = 0
    t0 = _t.perf_counter()
    for r in rows[:24]:
        nodes += bot.bench_search(chess.Board(r["fen"], chess960=True), 4)[2]
    return max(200, int(nodes / (_t.perf_counter() - t0) * search))


def _play(job):
    fen, path, opts, seconds = job[:4]
    budget = job[4] if len(job) > 4 else None
    if budget:
        bot = _load(path, opts, "det")
        bot.NODE_LIMIT = budget
        return bot.get_move(chess.Board(fen, chess960=True), 60.0).uci()
    spec = importlib.util.spec_from_file_location(f"oracle_bot_{os.getpid()}_{next(_count)}", path)
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)
    for k, v in opts.items():
        cur = getattr(bot, k)
        setattr(bot, k, (v.lower() in ("1", "true")) if isinstance(cur, bool) else type(cur)(float(v)))
    if opts and hasattr(bot, "on_options_changed"):
        bot.on_options_changed()
    return bot.get_move(chess.Board(fen, chess960=True), seconds).uci()


def evaluate_setting(rows, path, opts, seconds, workers, budget=None):
    with Pool(workers) as pool:
        moves = pool.map(_play, [(r["fen"], path, opts, seconds, budget) for r in rows], chunksize=4)
    return [max(r["w"].values()) - r["w"].get(m, 0.0) for r, m in zip(rows, moves)]


def score(args):
    rows = [json.loads(x) for x in open(args.oracle) if x.strip()]
    if args.min_spread:
        rows = [r for r in rows if len(r["w"]) > 1 and
                sorted(r["w"].values())[-1] - sorted(r["w"].values())[-2] >= args.min_spread]
    rows = rows[:args.limit] if args.limit else rows
    p = Path(args.bot)
    p = (KIT / p) if not p.is_absolute() else p
    path = str(p / "bot.py" if p.is_dir() else p)
    # Accept 'A=1 B=2', 'A=1,B=2' or repeated flags alike (shells differ in how they split quoted groups).
    parse = lambda items: dict(t.split("=", 1) for o in items for t in o.replace(",", " ").split() if "=" in t)
    oa, ob = parse(args.opt), (parse(args.vs_opt) if args.vs_opt is not None else None)
    ba = node_budget(path, oa, args.time, rows) if args.deterministic else None
    bb = node_budget(path, ob, args.time, rows) if (args.deterministic and ob is not None) else None
    if args.deterministic:
        print(f"deterministic, time-fair: node budgets A {ba}" + (f", B {bb}" if bb else ""))
    a = evaluate_setting(rows, path, oa, args.time, args.workers, ba)
    n = len(a)
    print(f"A {args.opt or '[defaults]'}: mean loss {sum(a) / n:.2f} win% per move, "
          f"blunders {sum(x >= 30 for x in a)}, mistakes {sum(20 <= x < 30 for x in a)}  ({n} positions)")
    if args.vs_opt is not None:
        b = evaluate_setting(rows, path, ob, args.time, args.workers, bb)
        d = [x - y for x, y in zip(a, b)]
        mean = sum(d) / n
        sd = math.sqrt(sum((x - mean) ** 2 for x in d) / max(1, n - 1))
        half = 1.96 * sd / math.sqrt(n)
        print(f"B {args.vs_opt or '[defaults]'}: mean loss {sum(b) / n:.2f}, blunders {sum(x >= 30 for x in b)}")
        verdict = "A better" if mean + half < 0 else "B better" if mean - half > 0 else "no clear difference"
        print(f"A - B: {mean:+.2f} +/- {half:.2f} win% per move -> {verdict}")


def main():
    ap = argparse.ArgumentParser(description="Accuracy oracle for fitting features before testing.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("pgn", nargs="+")
    b.add_argument("--positions", type=int, default=1500)
    b.add_argument("--depth", type=int, default=10)
    b.add_argument("--out", default=str(KIT / "tools" / "books" / "oracle.jsonl"))
    b.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    b.add_argument("--seed", type=int, default=1)
    b.add_argument("--stockfish")
    s = sub.add_parser("score")
    s.add_argument("--oracle", default=str(KIT / "tools" / "books" / "oracle.jsonl"))
    s.add_argument("--bot", default="my_bot")
    s.add_argument("--opt", action="append", default=[], metavar="NAME=VALUE")
    s.add_argument("--vs-opt", action="append", default=None, metavar="NAME=VALUE",
                   help="second setting on the same positions (repeat; give 'NONE=0' for plain defaults)")
    s.add_argument("--time", type=float, default=0.25, help="per-move limit (arena time policy applies)")
    s.add_argument("--limit", type=int)
    s.add_argument("--deterministic", action="store_true",
                   help="node budget = the setting's own nodes/s x its real search time: no timing noise")
    s.add_argument("--min-spread", type=float, default=0.0,
                   help="keep positions where best beats second-best by this many win%% (decisions that matter)")
    s.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = ap.parse_args()
    if args.cmd == "score" and args.vs_opt is not None:
        args.vs_opt = [o for o in args.vs_opt if not o.startswith("NONE=")]
    build(args) if args.cmd == "build" else score(args)


if __name__ == "__main__":
    main()
