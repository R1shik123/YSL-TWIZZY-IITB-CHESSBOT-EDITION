#!/usr/bin/env python3
"""
Stockfish analysis of our games: where do we lose, and what kind of mistakes are they?

  python tools/analyze_games.py runs/*.pgn --bot my_bot                  # depth 12, all cores
  python tools/analyze_games.py games.pgn --bot my_bot --depth 16 --workers 8

For every move our bot made, Stockfish scores the position before it (and its best move) and
the position after it. The loss is measured in win chance, with lichess's formula
Win% = 100 / (1 + exp(-0.00368208 * cp)), so 300 cp matters in an equal position and hardly at
all in a won one. Classes follow lichess: inaccuracy >= 10, mistake >= 20, blunder >= 30 points.

Each costly move gets features: game phase, material balance, what we played (piece, capture,
check, quiet), what Stockfish wanted, whether our move left material hanging (SEE, using the
bot's own see()), whether we missed a winning capture or a mate or allowed one, a fork motif,
our king's pawn shelter, and our own search score/depth from the PGN comment vs Stockfish's
score (eval blind spot vs search horizon). The report ranks every category by TOTAL win chance
lost, which is what tells us what to fix first.

Outputs in runs/analysis/<timestamp>/: report.md, moves.csv (every analysed move), and
mistakes.epd (each mistake/blunder as "bm <Stockfish move>; am <our move>") - a regression
suite for tools/epd_test.py: a fix should solve more of OUR OWN past mistakes.

Local tooling only (engines are banned inside bot.py, not on our machines). Needs Stockfish
(--stockfish PATH, $STOCKFISH_PATH, or on PATH). Standard Chess960 games only.
"""

import argparse
import csv
import datetime as dt
import importlib.util
import math
import os
import re
import shutil
import sys
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import chess
import chess.engine
import chess.pgn

KIT = Path(__file__).resolve().parents[1]
COMMENT = re.compile(r"([+-]?)(M?)(\d+(?:\.\d+)?)/(\d+)")
VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
_bot = None


def load_bot():
    """The bot's own see() is reused so 'hanging' means the same thing as in our search."""
    global _bot
    if _bot is None:
        spec = importlib.util.spec_from_file_location("analysis_bot", KIT / "my_bot" / "bot.py")
        _bot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_bot)
    return _bot


def winp(cp):
    return 100.0 / (1.0 + math.exp(-0.00368208 * cp))


def cp_of(score, pov):
    return max(-2000, min(2000, score.pov(pov).score(mate_score=10000)))


def phase_of(board):
    p = (len(board.pieces(chess.KNIGHT, True)) + len(board.pieces(chess.KNIGHT, False))
         + len(board.pieces(chess.BISHOP, True)) + len(board.pieces(chess.BISHOP, False))
         + 2 * (len(board.pieces(chess.ROOK, True)) + len(board.pieces(chess.ROOK, False)))
         + 4 * (len(board.pieces(chess.QUEEN, True)) + len(board.pieces(chess.QUEEN, False))))
    if board.ply() < 16:
        return "opening"
    return "endgame" if p <= 6 else "middlegame"


def material(board, color):
    return sum(VAL[pt] * len(board.pieces(pt, color)) for pt in VAL)


def move_kind(board, m):
    if board.is_castling(m):
        return "castle"
    if m.promotion:
        return "promotion"
    cap, chk = board.is_capture(m), board.gives_check(m)
    return "capture+check" if cap and chk else "capture" if cap else "check" if chk else "quiet"


def worst_hanging(board):
    """Best SEE gain the side to move has by a capture (material left hanging by the other side)."""
    bot = load_bot()
    best = 0
    for m in board.generate_legal_captures():
        try:
            best = max(best, bot.see(board, m))
        except Exception:
            pass
    return best


def forks(board, m):
    """After m, does the moved piece attack two enemy pieces worth at least its own value (or the king)?"""
    piece = board.piece_at(m.from_square)
    if piece is None:
        return False
    b = board.copy(stack=False)
    b.push(m)
    targets = 0
    for sq in chess.SquareSet(b.attacks_mask(m.to_square) & b.occupied_co[not piece.color]):
        victim = b.piece_type_at(sq)
        if victim == chess.KING or VAL[victim] >= max(VAL[piece.piece_type], 1) + (victim == chess.PAWN):
            targets += 1
    return targets >= 2


def shelter(board, color):
    k = board.king(color)
    if k is None:
        return -1
    f, r = chess.square_file(k), chess.square_rank(k)
    step = 1 if color == chess.WHITE else -1
    n = 0
    for df in (-1, 0, 1):
        for dr in (1, 2):
            ff, rr = f + df, r + step * dr
            if 0 <= ff < 8 and 0 <= rr < 8:
                p = board.piece_at(chess.square(ff, rr))
                n += bool(p and p.piece_type == chess.PAWN and p.color == color)
    return n


def analyse_game(job):
    gi, game_text, bot_name, depth, nodes, sf_path = job
    import io
    game = chess.pgn.read_game(io.StringIO(game_text))
    names = {chess.WHITE: game.headers.get("White", ""), chess.BLACK: game.headers.get("Black", "")}
    ours = {c for c, n in names.items() if bot_name.lower() in n.lower()}
    if not ours or game.headers.get("Variant", "Chess960").lower() not in ("chess960", "standard", "fischerandom"):
        return []
    engine = chess.engine.SimpleEngine.popen_uci(sf_path)
    engine.configure({"Threads": 1, "Hash": 32})
    limit = chess.engine.Limit(nodes=nodes) if nodes else chess.engine.Limit(depth=depth)
    board = game.board()
    nodes_list = list(game.mainline())
    infos = []
    b = board.copy()
    for i in range(len(nodes_list) + 1):
        if b.is_game_over():
            infos.append(None)
        else:
            infos.append(engine.analyse(b, limit))
        if i < len(nodes_list):
            b.push(nodes_list[i].move)
    engine.quit()

    rows = []
    b = board.copy()
    result = game.headers.get("Result", "*")
    for i, node in enumerate(nodes_list):
        m, mover = node.move, b.turn
        if mover in ours and infos[i] is not None:
            before_cp = cp_of(infos[i]["score"], mover)
            best = infos[i]["pv"][0] if infos[i].get("pv") else None
            after = b.copy()
            after.push(m)
            if infos[i + 1] is None:
                o = after.outcome()
                after_cp = 2000 if o and o.winner == mover else -2000 if o and o.winner is not None else 0
                after_mate_against = False
            else:
                after_cp = cp_of(infos[i + 1]["score"], mover)
                sc = infos[i + 1]["score"].pov(mover)
                after_mate_against = sc.is_mate() and sc.mate() < 0
            before_mate_for = infos[i]["score"].pov(mover).is_mate() and infos[i]["score"].pov(mover).mate() > 0
            loss = max(0.0, winp(before_cp) - winp(after_cp))
            cls = "blunder" if loss >= 30 else "mistake" if loss >= 20 else "inaccuracy" if loss >= 10 else "ok"
            mc = COMMENT.search(node.comment or "")
            our_cp = our_depth = None
            if mc and not mc.group(2):
                our_cp = round(float(mc.group(3)) * 100) * (-1 if mc.group(1) == "-" else 1)
                our_depth = int(mc.group(4))
            # Material left hanging NET of what our move just captured (a recapture after our
            # capture is an exchange, not a blunder).
            gained = 0
            if b.is_capture(m):
                try:
                    gained = max(0, load_bot().see(b, m))
                except Exception:
                    gained = 0
            hanging = (worst_hanging(after) - gained) if not after.is_game_over() else 0
            best_cap_see = 0
            if best is not None and b.is_capture(best):
                try:
                    best_cap_see = load_bot().see(b, best)
                except Exception:
                    pass
            balance = material(b, mover) - material(b, not mover)
            rows.append({
                "game": gi, "ply": b.ply(), "color": "white" if mover else "black", "fen": b.fen(),
                "played": b.san(m), "best": b.san(best) if best else "", "best_uci": best.uci() if best else "",
                "played_uci": m.uci(), "cp_before": before_cp, "cp_after": after_cp, "loss": round(loss, 1),
                "class": cls, "phase": phase_of(b),
                "balance": "<=-3" if balance <= -3 else "-1..-2" if balance < 0 else "0" if balance == 0
                           else "+1..+2" if balance < 3 else ">=+3",
                "piece": chess.piece_name(b.piece_type_at(m.from_square) or chess.PAWN),
                "kind": move_kind(b, m), "best_kind": move_kind(b, best) if best else "",
                "left_hanging": hanging >= 100, "hanging_value": hanging,
                "missed_capture": best is not None and best != m and best_cap_see >= 100,
                "missed_mate": before_mate_for and not (infos[i + 1] is not None
                                                       and infos[i + 1]["score"].pov(mover).is_mate()
                                                       and infos[i + 1]["score"].pov(mover).mate() > 0),
                "allowed_mate": after_mate_against,
                "missed_fork": best is not None and best != m and forks(b, best),
                "shelter": shelter(b, mover),
                "our_cp": our_cp, "our_depth": our_depth,
                "eval_gap": None if our_cp is None else our_cp - before_cp,
                "result": result,
            })
        b.push(m)
    return rows


def table(rows, key, title, top=12):
    groups = defaultdict(lambda: [0, 0, 0.0])
    for r in rows:
        g = groups[key(r)]
        g[0] += 1
        g[1] += r["class"] in ("mistake", "blunder")
        g[2] += r["loss"]
    total = sum(g[2] for g in groups.values()) or 1.0
    out = [f"\n### {title}\n", "| category | moves | mistakes+blunders | win% lost | share of all loss |",
           "|---|---|---|---|---|"]
    for k, (n, mb, lost) in sorted(groups.items(), key=lambda kv: -kv[1][2])[:top]:
        out.append(f"| {k} | {n} | {mb} | {lost:.0f} | {100 * lost / total:.0f}% |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Stockfish analysis of our bot's games.")
    ap.add_argument("pgn", nargs="+")
    ap.add_argument("--bot", default="my_bot", help="part of our player name in the PGN headers")
    ap.add_argument("--depth", type=int, default=12)
    ap.add_argument("--nodes", type=int, help="Stockfish nodes per position instead of --depth")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--stockfish")
    ap.add_argument("--out", help="output folder (default runs/analysis/<timestamp>)")
    args = ap.parse_args()
    sf = args.stockfish or os.environ.get("STOCKFISH_PATH") or shutil.which("stockfish") or "/usr/games/stockfish"
    if not Path(sf).exists():
        sys.exit("Stockfish not found: --stockfish PATH or STOCKFISH_PATH")

    jobs, gi = [], 0
    for path in args.pgn:
        with open(path, encoding="utf-8", errors="replace") as f:
            while (game := chess.pgn.read_game(f)) is not None:
                gi += 1
                exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
                jobs.append((gi, game.accept(exporter), args.bot, args.depth, args.nodes, sf))
    with Pool(args.workers) as pool:
        rows = [r for rs in pool.imap(analyse_game, jobs) for r in rs]
    if not rows:
        sys.exit("No moves of the bot found (check --bot against the PGN player names).")

    out = Path(args.out) if args.out else KIT / "runs" / "analysis" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "moves.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if r["class"] in ("mistake", "blunder")]
    with open(out / "mistakes.epd", "w") as f:
        for r in sorted(bad, key=lambda r: -r["loss"]):
            if r["best_uci"] and r["best_uci"] != r["played_uci"]:
                b = chess.Board(r["fen"], chess960=True)
                f.write(b.epd(bm=chess.Move.from_uci(r["best_uci"]), am=chess.Move.from_uci(r["played_uci"]),
                              id=f"g{r['game']}-ply{r['ply']}") + "\n")

    n = len(rows)
    counts = {c: sum(r["class"] == c for r in rows) for c in ("inaccuracy", "mistake", "blunder")}
    gaps = [abs(r["eval_gap"]) for r in bad if r["eval_gap"] is not None]
    lines = [f"# Game analysis: {gi} games, {n} of our moves, Stockfish {'nodes ' + str(args.nodes) if args.nodes else 'depth ' + str(args.depth)}",
             "", f"Average win% lost per move: {sum(r['loss'] for r in rows) / n:.2f}. "
             f"Per 100 moves: {100 * counts['inaccuracy'] / n:.1f} inaccuracies, {100 * counts['mistake'] / n:.1f} mistakes, "
             f"{100 * counts['blunder'] / n:.1f} blunders.",
             f"Of the {len(bad)} mistakes+blunders: left material hanging {sum(r['left_hanging'] for r in bad)}, "
             f"missed a winning capture {sum(r['missed_capture'] for r in bad)}, missed a fork {sum(r['missed_fork'] for r in bad)}, "
             f"allowed a mate {sum(r['allowed_mate'] for r in bad)}, missed a mate {sum(r['missed_mate'] for r in bad)}.",
             f"Our own score vs Stockfish's at those moves: median gap {sorted(gaps)[len(gaps) // 2] if gaps else 'n/a'} cp "
             "(large = evaluation blind spot; small = we saw it but the search was too shallow or pruned it)."]
    lines.append(table(rows, lambda r: r["phase"], "By game phase"))
    lines.append(table(rows, lambda r: r["kind"], "By the kind of move we played"))
    lines.append(table(rows, lambda r: r["piece"], "By the piece we moved"))
    lines.append(table(rows, lambda r: f"best was {r['best_kind']}", "By the kind of move Stockfish wanted"))
    lines.append(table(rows, lambda r: r["balance"], "By material balance before the move (our view)"))
    lines.append(table(rows, lambda r: "hanging" if r["left_hanging"] else "missed capture" if r["missed_capture"]
                       else "allowed mate" if r["allowed_mate"] else "missed fork" if r["missed_fork"] else "other",
                       "By tactical pattern (first that applies)"))
    lines.append(table(rows, lambda r: f"shelter {r['shelter']}", "By our king's pawn shelter (0-3 pawns ahead)"))
    lines.append(table(rows, lambda r: "n/a" if r["our_depth"] is None else f"depth {r['our_depth']}",
                       "By the depth our search reached"))
    lines.append("\n### Costliest moves\n\n| game | ply | played | best | win% lost | pattern | FEN |\n|---|---|---|---|---|---|---|")
    for r in sorted(rows, key=lambda r: -r["loss"])[:15]:
        pat = ",".join(k for k in ("left_hanging", "missed_capture", "missed_fork", "allowed_mate", "missed_mate") if r[k]) or "-"
        lines.append(f"| {r['game']} | {r['ply']} | {r['played']} | {r['best']} | {r['loss']:.0f} | {pat} | `{r['fen']}` |")
    (out / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:5]))
    print(f"\nreport: {out / 'report.md'}\nmoves:  {out / 'moves.csv'}\nsuite:  {out / 'mistakes.epd'} "
          f"({len(bad)} positions; python tools/epd_test.py --epd {out / 'mistakes.epd'})")


if __name__ == "__main__":
    main()
