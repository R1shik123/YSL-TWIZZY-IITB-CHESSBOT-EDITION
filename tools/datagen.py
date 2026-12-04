#!/usr/bin/env python3
"""
Training data for tuning: fast Chess960 games, then quiet positions with labels.

  python tools/datagen.py gen --engine stockfish --nodes 5000 --games 4000 --out data/sf.pgn
  python tools/datagen.py gen --engine my_bot --nodes 3000 --games 2000 --out data/self.pgn
  python tools/datagen.py extract data/*.pgn --out data/positions.csv

gen: self-play through fastchess from all 960 starts (random order), node-limited so it runs
on every core at full speed, with resign/draw adjudication (Ethereal's recipe for tuning
data: as many fast games as possible, heavily adjudicated). Every move carries the engine's
score in the PGN. Stockfish data needs the organisers' OK for "labels from an engine";
our own engine's games (--engine my_bot) need nobody's OK.

extract: keeps quiet positions only (side to move not in check, the move played from it is
not a capture or promotion, and the move before it was not a capture), skips the first
--skip-plies, samples at most --per-game per game, and writes CSV rows:
    fen, result (White's view: 1, 0.5, 0), score (White's view, centipawns; empty if none),
    game (one-based index across inputs), ply (zero-based position index in the game)
Train on result alone, on score alone (through a sigmoid), or a blend of both.
Local tooling only: never submitted.
"""

import argparse
import csv
import os
import random
import re
import subprocess
import sys
from pathlib import Path

import chess
import chess.pgn

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "tools"))
from sprt import engine_args, ensure_book, find_fastchess   # noqa: E402

SCORE = re.compile(r"^\s*([+-]?)(M?)(\d+(?:\.\d+)?)/\d+")


def gen(args):
    fc = find_fastchess(args.fastchess)
    ensure_book()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.engine == "stockfish":
        sf = os.environ.get("STOCKFISH_PATH") or "stockfish"
        eng = lambda n: ["-engine", f"cmd={sf}", f"name={n}", f"nodes={args.nodes}",
                         "option.Threads=1", "option.Hash=16"]
        engines = eng("sfA") + eng("sfB")
    else:
        engines = engine_args(args.engine, "A", 0.25, args.nodes) + engine_args(args.engine, "B", 0.25, args.nodes)
    seed = args.seed or random.randrange(1, 10 ** 9)   # one seed for the book and fastchess's order
    book = args.book
    if not book:
        # Node-limited self-play is deterministic: an opening played twice gives the same game twice. Build a
        # book with more distinct openings than games (8 random quiet plies, seeded) next to the output.
        from make_book import build
        per_start = max(12, -(-args.games * 5 // 4 // 960))
        book = f"{out}.book.epd"
        Path(book).write_text("\n".join(build(8, per_start, seed)) + "\n")
    cmd = [fc, *engines, "-each", "proto=uci", "-variant", "fischerandom",
           "-openings", f"file={book}", "format=epd", "order=random",
           "-srand", str(seed),
           "-rounds", str(max(1, args.games)), "-games", "1",   # self-play: a colour-swapped pair would be the same game
           "-concurrency", str(args.concurrency),
           "-maxmoves", "100", "-recover", "-config", f"outname={out}.fc.json",
           "-resign", "movecount=4", "score=800", "twosided=true",
           "-draw", "movenumber=40", "movecount=10", "score=10",
           "-pgnout", f"file={out}", "-ratinginterval", "0"]
    print(f"generating {args.games} games ({args.engine}, nodes={args.nodes}, concurrency {args.concurrency}) -> {out}",
          flush=True)
    proc = subprocess.Popen(cmd, cwd=KIT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    done = 0
    for line in proc.stdout:
        if line.startswith("Finished game"):
            done += 1
            if done % 100 == 0:
                print(f"  {done} games", flush=True)
    sys.exit(proc.wait())


def comment_score(comment):
    m = SCORE.match(comment or "")
    if not m or m.group(2):                 # no score, or a mate score: skip as a label
        return None
    return round(float(m.group(3)) * 100) * (-1 if m.group(1) == "-" else 1)


def extract(args):
    rng = random.Random(args.seed or 1)
    rows, games = [], 0
    seen_games, duplicates = set(), 0
    for path in args.pgn:
        with open(path, encoding="utf-8", errors="replace") as f:
            while (game := chess.pgn.read_game(f)) is not None:
                result = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(game.headers.get("Result"))
                if result is None:
                    continue
                # Node-limited self-play replays the same game whenever an opening repeats: keep one copy.
                ident = hash((game.headers.get("FEN", ""), " ".join(m.uci() for m in game.mainline_moves())))
                if ident in seen_games:
                    duplicates += 1
                    continue
                seen_games.add(ident)
                games += 1
                board = game.board()
                prev_capture, candidates = False, []
                for ply, node in enumerate(game.mainline()):
                    move = node.move
                    quiet = (ply >= args.skip_plies and not board.is_check() and not prev_capture
                             and not board.is_capture(move) and not move.promotion)
                    if quiet:
                        s = comment_score(node.comment)       # the mover's view of this position
                        if s is not None and board.turn == chess.BLACK:
                            s = -s
                        if s is None or abs(s) <= args.max_score:
                            candidates.append((board.fen(), result, s, games, ply))
                    prev_capture = board.is_capture(move)
                    board.push(move)
                rows += rng.sample(candidates, min(args.per_game, len(candidates)))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["fen", "result", "score", "game", "ply"])
        for fen, r, s, game, ply in rows:
            w.writerow([fen, r, "" if s is None else s, game, ply])
    wins = sum(r == 1.0 for _, r, *_ in rows)
    draws = sum(r == 0.5 for _, r, *_ in rows)
    print(f"{games} games ({duplicates} duplicates skipped) -> {len(rows)} quiet positions ({wins} white wins, {draws} draws, "
          f"{len(rows) - wins - draws} black wins) -> {out}")


def main():
    ap = argparse.ArgumentParser(description="Generate tuning data.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen")
    g.add_argument("--engine", default="stockfish", help="stockfish, my_bot, or a bot path")
    g.add_argument("--nodes", type=int, default=5000)
    g.add_argument("--games", type=int, default=2000)
    g.add_argument("--concurrency", type=int, default=os.cpu_count() or 1)
    g.add_argument("--out", required=True)
    g.add_argument("--seed", type=int)
    g.add_argument("--book", help="EPD openings (default: a fresh book with 1.25 x games distinct openings)")
    g.add_argument("--fastchess")
    e = sub.add_parser("extract")
    e.add_argument("pgn", nargs="+")
    e.add_argument("--out", required=True)
    e.add_argument("--per-game", type=int, default=12)
    e.add_argument("--skip-plies", type=int, default=8)
    e.add_argument("--max-score", type=int, default=2000)
    e.add_argument("--seed", type=int)
    args = ap.parse_args()
    gen(args) if args.cmd == "gen" else extract(args)


if __name__ == "__main__":
    main()
