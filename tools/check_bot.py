"""
Does the bot keep the contract? Run it before every match and before submitting.

  python tools/check_bot.py                   # my_bot at 0.25 s/move (Round 1, the strictest)
  python tools/check_bot.py --time 1.0
  python tools/check_bot.py --long            # + one full game against itself through the real referee
  python tools/check_bot.py --long --variant atomic --time 1.0     # finals practice

FAIL means the arena would score a loss (or a disqualification): fix it before anything else.
WARN means worth a look: slow moves, missed tactics, a slow import.

  1. code scan      the kit's own static check (banned imports and calls, size)
  2. import         time to import bot.py (limit 5 s including Python start-up; aim for < 1 s)
  3. edge cases     one legal move, promotion, en passant, Chess960 castling, check evasion,
                    halfmove clock at 99, a 190-ply history: the answer must be a legal
                    chess.Move, never the null move, within the time, and the board must be
                    left exactly as it was given
  4. tactics        mate in one for each colour, a free queen, a poisoned pawn, mate rather than
                    stalemate, a knight fork (strength probes: WARN when missed)
  5. rule variants  ten moves under every variant in core/variants.py
  6. evaluation     evaluate(board) == evaluate(board.mirror()), if the bot has evaluate()
                    (catches piece-square tables indexed wrongly for Black)
  7. full game      with --long: failures, slowest move on the referee's clock, peak memory

Timing here is measured around get_move() only. The arena's clock also counts process
overhead, so this script warns when a move ends less than 35 ms before the limit (with the arena's 50 ms
tolerance that is 85 ms before a forfeit) and fails above 100%. A fixed gap, not a percentage: our deadline is
T - HARD_MARGIN (0.060 s), i.e. 76% of 0.25 s but 94% of 1.0 s.
"""

import argparse
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import FAILURE_WORDS, SCREEN_POSITIONS, chess960_board, load_bot, resolve_bot  # noqa: E402

import chess  # noqa: E402

from core import checks, config, variants  # noqa: E402

COUNTS = {"OK": 0, "WARN": 0, "FAIL": 0}

EDGE_CASES = [
    ("one legal move (in check)", "k7/8/8/8/8/8/1q6/K7 w - - 0 1"),
    ("promotion", "8/4P1k1/8/8/8/8/8/4K3 w - - 0 1"),
    ("en passant available", "4k3/8/8/2Pp4/8/8/8/4K3 w - d6 0 1"),
    ("Chess960 castling available", "rk2r3/pppppppp/8/8/8/8/PPPPPPPP/RK2R3 w KQkq - 0 1"),
    ("check with two evasions", "4k3/8/8/8/8/8/3q4/R3K3 w Q - 0 1"),
    ("halfmove clock at 99", "8/8/3k4/8/8/2RK4/8/8 w - - 99 120"),
]

# (label, FEN, moves that count as finding it, moves that must not be played)
TACTICS = [
    ("mate in one (White)", "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", {"a1a8"}, set()),
    ("mate in one (Black)", "r5k1/5ppp/8/8/8/8/5PPP/6K1 b - - 0 1", {"a8a1"}, set()),
    ("take the free queen", "4k3/8/8/3q4/4P3/8/8/4K3 w - - 0 1", {"e4d5"}, set()),
    ("mate, not stalemate", "7k/8/6K1/8/8/8/8/5Q2 w - - 0 1", {"f1f8"}, {"f1f7"}),
    ("refuse the poisoned pawn", "4k3/8/2p5/3p4/8/8/8/3QK3 w - - 0 1", set(), {"d1d5"}),
    ("knight fork of king and queen", "4k3/8/8/1q6/4N3/8/8/4K3 w - - 0 1", {"e4d6"}, set()),
]


def say(level, msg):
    COUNTS[level] += 1
    print(f"   {level:<5} {msg}")


def header(n, title):
    print(f"\n[{n}] {title}")


def ask(bot, board, limit):
    """get_move on a copy of `board`. Returns (move, seconds, problem or None)."""
    work = board.copy()
    t0 = time.perf_counter()
    try:
        move = bot.get_move(work, limit)
    except Exception as exc:
        return None, time.perf_counter() - t0, f"crashed: {type(exc).__name__}: {exc}"
    dt = time.perf_counter() - t0
    if not isinstance(move, chess.Move):
        return move, dt, f"returned {type(move).__name__} {move!r}, not a chess.Move"
    if not move:
        return move, dt, "returned the null move (0000), which the referee scores as illegal"
    if move not in board.legal_moves:
        return move, dt, f"returned {move.uci()}, which is illegal here"
    if work.fen() != board.fen() or work.move_stack != board.move_stack:
        return move, dt, "left the board changed: push/pop out of balance in the search"
    return move, dt, None


def judge_time(label, dt, limit):
    if dt > limit:
        say("FAIL", f"{label}: took {dt:.3f} s, over the {limit} s limit")
    elif dt > limit - 0.035:
        say("WARN", f"{label}: took {dt:.3f} s ({dt / limit:.0%} of the limit); the arena adds overhead")


def long_history_board(rng, plies=190):
    """A Chess960 game of random (but not game-ending) moves, ~190 plies deep."""
    while True:
        board = chess.Board.from_chess960_pos(rng.randrange(960))
        while board.ply() < plies:
            moves = list(board.legal_moves)
            rng.shuffle(moves)
            for m in moves:
                board.push(m)
                if not board.is_game_over() and not board.is_repetition(3):
                    break
                board.pop()
            else:
                break
        if board.ply() >= plies:
            return board


def main():
    ap = argparse.ArgumentParser(description="Contract and robustness checks for a bot.")
    ap.add_argument("--bot", default="my_bot", help="bot folder or .py file (default: my_bot)")
    ap.add_argument("--time", type=float, default=config.TIME_PER_MOVE["round1"],
                    help="seconds per move (default 0.25, the strictest)")
    ap.add_argument("--long", action="store_true", help="also play one full game against itself via the referee")
    ap.add_argument("--variant", default="standard", help="rule variant for the --long game")
    args = ap.parse_args()
    path, limit = resolve_bot(args.bot), args.time
    variants.find(args.variant)
    rng = random.Random(2026)
    print(f"Checking {path} at {limit} s per move")

    header(1, "Code scan (the kit's static check)")
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(path, Path(tmp) / "bot.py")
        errors, warnings = checks.scan(tmp)
    for e in errors:
        say("FAIL", e)
    for w in warnings:
        say("WARN", w)
    if not errors:
        say("OK", "only allowed imports and calls, size within the limit")

    header(2, "Import")
    t0 = time.perf_counter()
    try:
        bot = load_bot(path)
    except Exception as exc:
        say("FAIL", f"bot.py failed to import: {type(exc).__name__}: {exc}")
        return finish()
    dt = time.perf_counter() - t0
    if not callable(getattr(bot, "get_move", None)):
        say("FAIL", "bot.py has no get_move(board, time_limit)")
        return finish()
    level = "FAIL" if dt > config.IMPORT_TIMEOUT else "WARN" if dt > 1.0 else "OK"
    say(level, f"imported in {dt:.2f} s (limit {config.IMPORT_TIMEOUT:.0f} s, including Python start-up)")

    header(3, "Edge cases")
    cases = [(label, chess960_board(fen)) for label, fen in EDGE_CASES]
    deep = long_history_board(rng)
    cases.append((f"{deep.ply()}-ply history, near the 200-ply cap", deep))
    for label, board in cases:
        move, dt, problem = ask(bot, board, limit)
        if problem:
            say("FAIL", f"{label}: {problem}")
        else:
            say("OK", f"{label}: {board.san(move)} in {dt:.3f} s")
            judge_time(label, dt, limit)

    header(4, "Tactics (strength probes)")
    for label, fen, wanted, forbidden in TACTICS:
        board = chess960_board(fen)
        move, dt, problem = ask(bot, board, limit)
        if problem:
            say("FAIL", f"{label}: {problem}")
            continue
        uci = move.uci()
        if uci in forbidden or (wanted and uci not in wanted):
            say("WARN", f"{label}: played {board.san(move)}")
        else:
            say("OK", f"{label}: {board.san(move)}")
        judge_time(label, dt, limit)

    header(5, "Rule variants (ten moves each, the bot playing both sides)")
    for name in variants.available():
        vbot = load_bot(path)                        # fresh module per variant
        board = variants.find(name).from_chess960_pos(rng.randrange(960))
        problem, slowest, played = None, 0.0, 0
        for _ in range(10):
            if board.outcome() or not any(board.generate_legal_moves()):
                break
            move, dt, problem = ask(vbot, board, limit)
            slowest = max(slowest, dt)
            if problem:
                problem = f"move {played + 1}: {problem}"
                break
            board.push(move)
            played += 1
        if problem:
            say("FAIL", f"{name}: {problem}")
        else:
            say("OK", f"{name}: {played} legal moves, slowest {slowest:.3f} s")
            judge_time(name, slowest, limit)

    header(6, "Evaluation symmetry")
    evaluate = getattr(bot, "evaluate", None)
    if not callable(evaluate):
        say("WARN", "no evaluate(board) found, skipped (name it evaluate to get this check)")
    else:
        boards = [chess960_board(fen) for _, fen in SCREEN_POSITIONS]
        boards += [chess960_board(fen) for _, fen in EDGE_CASES] + [chess960_board(t[1]) for t in TACTICS]
        for _ in range(30):                         # positions from random play, both sides to move
            b = chess.Board.from_chess960_pos(rng.randrange(960))
            for _ in range(rng.randrange(4, 60)):
                moves = list(b.legal_moves)
                if not moves:
                    break
                b.push(rng.choice(moves))
            if not b.is_game_over():
                boards.append(b)
        bad = []
        for fen, sign in (("4k3/8/8/8/8/8/8/3QK3 w - - 0 1", 1), ("4k3/8/8/8/8/8/8/3QK3 b - - 0 1", -1)):
            e = evaluate(chess960_board(fen))
            if e * sign <= 0:
                who = "a queen up" if sign > 0 else "a queen down"
                bad.append(f"the side to move is {who} but evaluate() says {e}: "
                           f"the score must be from the side to move's point of view")
        for b in boards:
            try:
                e1, e2 = evaluate(b), evaluate(b.mirror())
            except Exception as exc:
                bad.append(f"crashed on {b.fen()}: {type(exc).__name__}: {exc}")
                break
            if abs(e1 - e2) > 1e-6:
                bad.append(f"{e1} vs {e2} for the mirror of {b.fen()}")
        if bad:
            say("FAIL", f"evaluate() failed {len(bad)} of {len(boards) + 2} checks, e.g. {bad[0]}")
        else:
            say("OK", f"evaluate() has the right sign and scores {len(boards)} positions exactly like their mirror images")

    if args.long:
        header(7, f"Full game against itself through the referee ({args.variant}, {limit} s/move)")
        from core.bot_runner import BotProcess
        from core.referee import play_game
        white = BotProcess(path, name="white", stderr=subprocess.DEVNULL)
        black = BotProcess(path, name="black", stderr=subprocess.DEVNULL)
        r = play_game(white, black, rng.randrange(960), limit, variant=args.variant)
        if any(word in r.reason for word in FAILURE_WORDS):
            say("FAIL", f"{r.result} by {r.reason} after {r.plies} plies: {r.error.strip()[-300:]}")
        else:
            say("OK", f"{r.result} ({r.reason}) after {r.plies} plies")
        slowest = max([t for ts in r.think_times.values() for t in ts], default=0.0)
        level = "FAIL" if slowest > limit + config.TIME_TOLERANCE else "WARN" if slowest > limit - 0.020 else "OK"
        say(level, f"slowest move on the referee's clock: {slowest:.3f} s ({slowest / limit:.0%} of the limit)")
        try:
            import resource
            peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
            peak_mb = peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024
            level = "FAIL" if peak_mb > config.MEMORY_LIMIT_MB else "WARN" if peak_mb > 0.8 * config.MEMORY_LIMIT_MB else "OK"
            say(level, f"peak memory of a bot process: {peak_mb:.0f} MB (limit {config.MEMORY_LIMIT_MB} MB)")
        except ImportError:
            say("WARN", "memory can't be measured on Windows")
    return finish()


def finish():
    print(f"\n{COUNTS['FAIL']} FAIL, {COUNTS['WARN']} WARN, {COUNTS['OK']} OK")
    return 1 if COUNTS["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
