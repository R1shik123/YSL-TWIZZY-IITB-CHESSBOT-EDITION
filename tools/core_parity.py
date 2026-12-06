#!/usr/bin/env python3
"""
Gate for an internal board ("Track R", A1 6 Dec): proves a fast board class behaves exactly like python-chess.
Organisers confirmed 6 Dec: our own board / move generator / make-unmake inside the search is allowed, as long
as the returned move is verified against board.legal_moves (and python-chess is used for variants).

  python tools/core_parity.py --impl my_bot/bot.py --cls FastBoard            # quick gate (~1-2 min)
  python tools/core_parity.py --impl my_bot/bot.py --cls FastBoard --full     # release gate (long)
  python tools/core_parity.py --selftest                                      # harness checks itself

The class must accept the python-chess construction `Cls(fen, chess960=True)` or offer a classmethod
`from_board(chess_board)`, and implement the subset of the chess.Board API the search uses: legal_moves (iterable
of chess.Move), push, pop, is_check, gives_check, is_capture, is_castling, is_en_passant, fen. Moves are compared
as chess.Move. Checks, in order (stops at the first failure and prints a reproducible case):
  1. perft node counts equal to python-chess (Chess960 starts + positions reached in random games)
  2. random playouts: at every ply the legal-move SET, is_check, and for every legal move is_capture /
     gives_check / is_castling / is_en_passant are equal; after push the FEN is equal; after pop the FEN is
     restored exactly (castling rights, en passant, clocks included)
"""

import argparse
import importlib.util
import random
import sys
import time

import chess


def load_cls(path, name):
    spec = importlib.util.spec_from_file_location("impl_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, name)


def make(cls, board):
    if hasattr(cls, "from_board"):
        return cls.from_board(board)
    return cls(board.fen(), chess960=True)


def perft(b, depth):
    if depth == 0:
        return 1
    moves = list(b.legal_moves)
    if depth == 1:
        return len(moves)
    n = 0
    for m in moves:
        b.push(m)
        n += perft(b, depth - 1)
        b.pop()
    return n


def positions(seed, n_starts, n_games, plies):
    rng = random.Random(seed)
    starts = rng.sample(range(960), n_starts)
    out = [chess.Board.from_chess960_pos(i) for i in starts]
    for g in range(n_games):                       # positions reached in random games (castling rights lost, ep, ...)
        b = chess.Board.from_chess960_pos(rng.randrange(960))
        for _ in range(rng.randrange(4, plies)):
            moves = list(b.legal_moves)
            if not moves:
                break
            b.push(rng.choice(moves))
        out.append(b)
    return out


def fail(msg, board, extra=""):
    print(f"FAIL: {msg}\n  fen: {board.fen()}\n  {extra}")
    sys.exit(1)


def check_perft(cls, boards, depth):
    t = time.time()
    total = 0
    for b in boards:
        ref = perft(b.copy(), depth)
        got = perft(make(cls, b), depth)
        if ref != got:
            fail(f"perft({depth}) {got} != python-chess {ref}", b)
        total += ref
    print(f"  OK perft depth {depth}: {len(boards)} positions, {total} nodes equal ({time.time() - t:.0f}s)")


def check_playouts(cls, games, seed):
    rng = random.Random(seed)
    plies = 0
    t = time.time()
    for g in range(games):
        ref = chess.Board.from_chess960_pos(rng.randrange(960))
        fb = make(cls, ref)
        path = []
        while not ref.is_game_over(claim_draw=False) and len(path) < 300:
            want = set(ref.legal_moves)
            got = set(fb.legal_moves)
            if want != got:
                fail("legal-move set differs", ref, f"missing {sorted(m.uci() for m in want - got)} "
                     f"extra {sorted(m.uci() for m in got - want)} after {[m.uci() for m in path]}")
            if ref.is_check() != fb.is_check():
                fail("is_check differs", ref)
            for m in want:
                for name in ("is_capture", "gives_check", "is_castling", "is_en_passant"):
                    if getattr(ref, name)(m) != getattr(fb, name)(m):
                        fail(f"{name}({m.uci()}) differs", ref)
            m = rng.choice(sorted(want, key=lambda x: x.uci()))
            before = ref.fen()
            fb.push(m)
            if fb.fen() != _after(ref, m):
                fail(f"FEN after push {m.uci()} differs", ref, f"got {fb.fen()}")
            fb.pop()
            if fb.fen() != before:
                fail(f"pop after {m.uci()} did not restore the position", ref, f"got {fb.fen()}")
            fb.push(m)
            ref.push(m)
            path.append(m)
            plies += 1
    print(f"  OK playouts: {games} games, {plies} plies, every legal set / flag / push / pop equal "
          f"({time.time() - t:.0f}s)")


def _after(ref, m):
    ref.push(m)
    fen = ref.fen()
    ref.pop()
    return fen


def run(cls, full, seed):
    n_starts, n_games, d_start, d_game, playouts = (300, 2000, 4, 3, 3500) if full else (40, 150, 3, 2, 120)
    boards = positions(seed, n_starts, 0, 0)
    games = positions(seed + 1, 0, n_games, 120)
    print(f"core_parity: {cls.__name__}, {'full' if full else 'quick'} gate")
    check_perft(cls, boards, d_start)
    check_perft(cls, games, d_game)
    check_playouts(cls, playouts, seed)
    print("PASS")


def selftest():
    print("selftest 1: python-chess against itself must pass")
    run(chess.Board, False, 1)

    class NoCastling(chess.Board):                  # a broken implementation must be caught
        def generate_legal_moves(self, *a, **k):
            return (m for m in super().generate_legal_moves(*a, **k) if not self.is_castling(m))

    print("selftest 2: a board that drops castling moves must fail")
    try:
        run(NoCastling, False, 1)
    except SystemExit as exc:
        if exc.code == 1:
            print("selftest OK: the harness caught the broken board")
            return
    print("selftest FAILED: broken board passed")
    sys.exit(2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--impl", help="python file that defines the board class")
    ap.add_argument("--cls", default="FastBoard")
    ap.add_argument("--full", action="store_true", help="release gate: 300 starts to depth 4, 2,000 game "
                                                        "positions to depth 3, 3,500 random games")
    ap.add_argument("--seed", type=int, default=960)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
        return
    if not args.impl:
        ap.error("--impl is required (or --selftest)")
    run(load_cls(args.impl, args.cls), args.full, args.seed)


if __name__ == "__main__":
    main()
