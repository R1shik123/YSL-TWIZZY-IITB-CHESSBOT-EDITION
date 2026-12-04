"""
Which of our moves actually lost the game? Stockfish replays PGNs and prices every move our bot made.

  python tools/blunder_check.py runs/games.pgn                    # our bot is "my_bot"
  python tools/blunder_check.py lost.pgn --bot my_bot --depth 14 --top 8

For each of our moves, Stockfish scores the position before it (with best play) and the
position after it. The difference is what the move cost, in centipawns from our side.
Swings beyond +/-1500 are capped, since a won position doesn't get "more won". Reported per
game: the costliest moves with Stockfish's preferred move, and the counts of blunders
(>= 300), mistakes (>= 100) and inaccuracies (>= 50). Then a summary over all games.

Use it on losses and draws from tools/match.py --pgn, on games against Stockfish, and on the
published Round 1/2 PGNs before the finals. It says which move lost, which reading the game
by eye often doesn't.

Stockfish is a local tool only: engines are banned inside bot.py, not on your machine.
Install it (Linux: sudo apt install stockfish, Mac: brew install stockfish) or pass
--stockfish PATH. Stockfish only plays normal Chess960 rules, so variant games are skipped.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import KIT  # noqa: E402

import chess  # noqa: E402
import chess.engine  # noqa: E402
import chess.pgn  # noqa: E402

CAP = 1500
STANDARD_VARIANTS = {"", "standard", "chess", "chess960", "chess 960", "fischerandom", "from position"}


def find_stockfish(explicit):
    if explicit:
        return explicit
    sys.path.insert(0, str(KIT / "practice"))
    from _stockfish import find_stockfish as kit_find   # same search the kit's practice bots use
    return kit_find()


def our_score(engine, board, limit):
    """(score from the side to move's view, capped; Stockfish's best move or None)."""
    if board.is_checkmate():
        return -CAP, None
    if board.is_stalemate() or board.is_insufficient_material():
        return 0, None
    info = engine.analyse(board, limit)
    score = info["score"].pov(board.turn).score(mate_score=100_000)
    pv = info.get("pv") or [None]
    return max(-CAP, min(CAP, score)), pv[0]


def audit_game(engine, game, bot, limit, top, number):
    h = game.headers
    if h.get("Variant", "").strip().lower() not in STANDARD_VARIANTS:
        print(f"Game {number}: skipped ({h.get('Variant')} rules; Stockfish plays normal Chess960 only)\n")
        return []
    sides = [c for c in (chess.WHITE, chess.BLACK) if bot in h.get("White" if c else "Black", "")]
    if not sides:
        print(f"Game {number}: skipped ({bot!r} is neither {h.get('White')!r} nor {h.get('Black')!r})\n")
        return []

    board = game.board()
    moves = list(game.mainline_moves())
    scores, bests, sans, numbers, movers = [], [], [], [], []
    for move in moves:
        s, best = our_score(engine, board, limit)
        scores.append(s)
        bests.append(board.san(best) if best is not None and best in board.legal_moves else "?")
        sans.append(board.san(move))
        numbers.append(f"{board.fullmove_number}{'.' if board.turn == chess.WHITE else '...'}")
        movers.append(board.turn)
        board.push(move)
    final, _ = our_score(engine, board, limit)
    scores.append(final)

    costs = []
    for i, mover in enumerate(movers):
        if mover not in sides:
            continue
        before = scores[i]            # our view, best play
        after = -scores[i + 1]        # the opponent's view, flipped
        costs.append((max(0, before - after), i, before, after))

    names = " vs ".join(f"{h.get(k, '?')}" for k in ("White", "Black"))
    print(f"Game {number}: {names}, Chess960 #{h.get('Chess960Position', '?')}, "
          f"{h.get('Result', '?')} ({h.get('Termination', '?')}), {len(moves)} plies")
    if costs:
        avg = sum(c[0] for c in costs) / len(costs)
        n300 = sum(1 for c in costs if c[0] >= 300)
        n100 = sum(1 for c in costs if 100 <= c[0] < 300)
        n50 = sum(1 for c in costs if 50 <= c[0] < 100)
        print(f"   average cost {avg:.0f} cp over {len(costs)} moves: "
              f"{n300} blunders, {n100} mistakes, {n50} inaccuracies")
        for cost, i, before, after in sorted(costs, reverse=True)[:top]:
            if cost < 50:
                break
            print(f"   {numbers[i]:>6} {sans[i]:<8} cost {cost:>5}   ({before:+d} -> {after:+d})   best was {bests[i]}")
    print()
    return [(c[0], number, numbers[c[1]], sans[c[1]], bests[c[1]]) for c in costs]


def main():
    ap = argparse.ArgumentParser(description="Price every move our bot made, with Stockfish.")
    ap.add_argument("pgn", nargs="+", help="PGN file(s)")
    ap.add_argument("--bot", default="my_bot", help="our player's name in the PGN headers (substring match)")
    ap.add_argument("--depth", type=int, default=12, help="Stockfish depth per position (default 12)")
    ap.add_argument("--nodes", type=int, help="use a node budget instead of a depth")
    ap.add_argument("--top", type=int, default=5, help="costliest moves to list per game (default 5)")
    ap.add_argument("--stockfish", help="path to Stockfish if it isn't found automatically")
    args = ap.parse_args()

    limit = chess.engine.Limit(nodes=args.nodes) if args.nodes else chess.engine.Limit(depth=args.depth)
    engine = chess.engine.SimpleEngine.popen_uci(find_stockfish(args.stockfish))
    if "Threads" in engine.options:
        engine.configure({"Threads": 1})
    all_costs, number = [], 0
    try:
        for path in args.pgn:
            with open(path, encoding="utf-8") as f:
                while True:
                    game = chess.pgn.read_game(f)
                    if game is None:
                        break
                    number += 1
                    all_costs += audit_game(engine, game, args.bot, limit, args.top, number)
    finally:
        engine.quit()

    if all_costs:
        print("=" * 72)
        print(f" {number} game(s), {len(all_costs)} of our moves: average cost "
              f"{sum(c[0] for c in all_costs) / len(all_costs):.0f} cp, "
              f"{sum(1 for c in all_costs if c[0] >= 300)} blunders, "
              f"{sum(1 for c in all_costs if 100 <= c[0] < 300)} mistakes")
        print(" costliest moves overall:")
        for cost, g, num, san, best in sorted(all_costs, reverse=True)[:10]:
            if cost < 100:
                break
            print(f"   game {g:>3}  {num:>6} {san:<8} cost {cost:>5}   best was {best}")
        print("=" * 72)


if __name__ == "__main__":
    main()
