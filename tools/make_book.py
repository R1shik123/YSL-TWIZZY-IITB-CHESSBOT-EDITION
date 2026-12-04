#!/usr/bin/env python3
"""
Opening books with many distinct Chess960 positions, for node-limited games.

    python tools/make_book.py --plies 6 --per-start 12 --out tools/books/chess960_r6.epd
    python tools/make_book.py --plies 8 --per-start 100 --seed 2 --out data/book_datagen.epd

Why: our bot is deterministic under a node limit (fresh import per game, NODE_LIMIT), and so is
Stockfish with Threads=1. Two node-limited games from the same opening with the same colours are
the SAME game, move for move (tested 4 Dec, A2). tools/books/chess960.epd has 960 positions, so a
node-limited run has at most 1920 distinct games (960 openings x 2 colours); every game after
that repeats one exactly, which inflates SPRT statistics and duplicates training data.
Self-play is worse: with -repeat both games of a pair are identical.

Each output position: a random 960 start, then --plies uniformly random legal moves that are not
captures and do not give check (material stays equal, no forcing starts), ending in a position
that is not check and has legal moves. Duplicates are removed. Deterministic for a given --seed.
Local tooling only: never submitted.
"""

import argparse
import random
from pathlib import Path

import chess

KIT = Path(__file__).resolve().parents[1]
BASE = KIT / "tools" / "books" / "chess960.epd"


def starts(path):
    with open(path) as f:
        return [line.split(";")[0].strip() for line in f if line.strip()]


def random_line(rng, start, plies, tries=20):
    """start + `plies` random quiet, non-checking moves, or None if no such line was found."""
    for _ in range(tries):
        board = chess.Board(start, chess960=True)
        for _ in range(plies):
            moves = [m for m in board.legal_moves
                     if not board.is_capture(m) and not board.gives_check(m)]
            if not moves:
                break
            board.push(rng.choice(moves))
        else:
            if not board.is_check() and any(board.legal_moves):
                return board.epd()
    return None


def build(plies, per_start, seed, base=BASE):
    """Distinct balanced positions: per_start per 960 start, shuffled. Deterministic for a seed."""
    rng = random.Random(seed)
    seen, out = set(), []
    for start in starts(base):
        made = 0
        for _ in range(per_start * 3):          # a few spare attempts for duplicates
            epd = random_line(rng, start, plies)
            if epd and epd not in seen:
                seen.add(epd)
                out.append(epd)
                made += 1
                if made == per_start:
                    break
    rng.shuffle(out)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plies", type=int, default=6, help="random plies after the start position")
    ap.add_argument("--per-start", type=int, default=12, help="positions per 960 start")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--base", default=str(BASE), help="EPD of start positions")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    out = build(args.plies, args.per_start, args.seed, args.base)
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n")
    print(f"{len(out)} distinct positions ({args.plies} random plies, seed {args.seed}) -> {path}")


if __name__ == "__main__":
    main()
