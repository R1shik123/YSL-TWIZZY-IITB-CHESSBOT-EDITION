"""
Rule lab (A3, lane P3): does bot.py's generic rules mode survive a rule change?

  python tools/rule_lab.py selftest                 # the lab rules themselves are consistent
  python tools/rule_lab.py kit [--bot FILE]         # runs/rulelab/ = kit copy + lab rules in core/variants.py
  python tools/rule_lab.py probes [--time 0.25]     # rule-awareness probes, bot in this process
  python tools/rule_lab.py run --variants all       # games through the real referee, per variant
  python tools/rule_lab.py report                   # summary table of every variant run so far

The four invented rules are in tools/lab_variants.py (TEST ONLY, not the finals rule). `run`
plays, per variant, 2 games against random and 2 against greedy (colours swapped), plus 2
self-play games for the risky variants, all at the real time limit with the kit's referee, so
a crash, timeout, illegal move or slow move shows up exactly as the arena would score it.
Results go to runs/rulelab_results/<variant>.json (resumable: finished variants are skipped
unless --force), and `report` pools them.

PASS per variant: no failure (illegal move, timeout, crash, invalid answer, load), slowest move
below the limit on the referee's clock, and at least 3 of the 4 points against random.
"""

import argparse
import json
import random
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
KIT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(KIT))

import chess          # noqa: E402
import chess.pgn      # noqa: E402

import lab_variants   # noqa: E402  (registers the lab rules in core.variants)
from _common import FAILURE_WORDS, load_bot  # noqa: E402
from core import variants  # noqa: E402

LAB = KIT / "runs" / "rulelab"
RESULTS = KIT / "runs" / "rulelab_results"
# Variants where a full self-play game is also worth its time: the invented rules and the
# python-chess variants whose board methods differ most from standard chess.
SELFPLAY = set(lab_variants.LAB_RULES) | {"atomic", "crazyhouse", "antichess"}


# ----------------------------------------------------------------------------- selftest

def _selftest_one(name, games, max_plies, seed):
    """Random playouts: legal_moves, is_legal, king safety, copy and push/pop must agree."""
    cls = variants.find(name)
    rng = random.Random(seed)
    stats = Counter()
    for _ in range(games):
        board = cls.from_chess960_pos(rng.randrange(960))
        for _ply in range(max_plies):
            legal = list(board.legal_moves)
            outcome = board.outcome()
            if not legal and outcome is None:
                stats["ERROR no moves but no outcome"] += 1
            if outcome is not None:          # game over: legal_moves is empty by design
                stats["ending " + outcome.termination.name.lower()] += 1
                if name == "lab-stalematewin" and not legal and not board.is_check():
                    ok = outcome.winner == (not board.turn)
                    stats["stalemate scored as a win for the stalemating side" if ok
                          else "ERROR stalemate not a win"] += 1
                break
            stats["positions"] += 1
            if len(legal) != board.legal_moves.count():
                stats["ERROR count mismatch"] += 1
            legal_set = set(legal)
            for m in legal:
                if not board.is_legal(m):
                    stats["ERROR legal move fails is_legal"] += 1
            for m in board.generate_pseudo_legal_moves():
                if board.is_legal(m) != (m in legal_set):
                    stats["ERROR is_legal disagrees with legal_moves"] += 1
                if m not in legal_set and name != "lab-forcedcapture" and board.king(board.turn) is not None:
                    board.push(m)
                    if not board.was_into_check():
                        stats["ERROR rejected move was safe"] += 1
                    board.pop()
            for m in legal:
                key, fen = board._transposition_key(), board.fen()
                board.push(m)
                if board.king(not board.turn) is not None and board.was_into_check():
                    stats["ERROR legal move leaves king in check"] += 1
                board.pop()
                if board._transposition_key() != key or board.fen() != fen:
                    stats["ERROR push/pop changed the board"] += 1
            if name == "lab-doubleknight":
                stats["double jumps available"] += sum(1 for m in legal if board._is_double(m))
            clone = board.copy()
            if type(clone) is not cls or clone.fen() != board.fen():
                stats["ERROR copy() lost type or state"] += 1
            board.push(rng.choice(legal))
    return stats


def cmd_selftest(args):
    names = lab_variants.LAB_RULES if args.variants == "lab" else _variant_list(args.variants)
    bad = 0
    for name in names:
        t0 = time.time()
        s = _selftest_one(name, args.games, args.max_plies, args.seed)
        errors = {k: v for k, v in s.items() if k.startswith("ERROR")}
        bad += sum(errors.values())
        info = ", ".join(f"{k} {v}" for k, v in sorted(s.items()) if not k.startswith("ERROR"))
        print(f"{'OK  ' if not errors else 'FAIL'} {name:<18} {info}  ({time.time() - t0:.0f}s)")
        for k, v in errors.items():
            print(f"       {k}: {v}")
    print("selftest:", "PASS" if not bad else f"FAIL ({bad} errors)")
    return 0 if not bad else 1


# ----------------------------------------------------------------------------- kit

def cmd_kit(args):
    """runs/rulelab/: a copy of the kit whose core/variants.py also carries the lab rules,
    the same way the finals rule will arrive. The repo's own core/ is never touched."""
    if LAB.exists():
        shutil.rmtree(LAB)
    LAB.mkdir(parents=True)
    for part in ("core", "my_bot", "examples", "house_bots", "practice", "tools"):
        if (KIT / part).exists():
            shutil.copytree(KIT / part, LAB / part, ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("play_local.py", "make_submission.py", "requirements.txt"):
        if (KIT / f).exists():
            shutil.copy2(KIT / f, LAB / f)
    if args.bot:
        shutil.copy2(args.bot, LAB / "my_bot" / "bot.py")
    source = (TOOLS / "lab_variants.py").read_text(encoding="utf-8")
    marker = "# ---- APPEND:"
    appended = source[source.index(marker):]
    with open(LAB / "core" / "variants.py", "a", encoding="utf-8") as f:
        f.write("\n\n" + appended)
    out = subprocess.run([sys.executable, "-c", "from core import variants; print(variants.available())"],
                         cwd=LAB, capture_output=True, text=True)
    print(f"lab kit at {LAB}\nvariants: {out.stdout.strip() or out.stderr.strip()}")
    return 0 if out.returncode == 0 else 1


# ----------------------------------------------------------------------------- probes

def _stalemate_probe_board(cls, seed):
    """K+Q (+R) v K, White to move: a stalemating move exists, no mating move does."""
    rng = random.Random(seed)
    while True:
        b = cls(None)
        squares = rng.sample(chess.SQUARES, 4)
        for sq, piece in zip(squares, ("K", "k", "Q", "R")):
            b.set_piece_at(sq, chess.Piece.from_symbol(piece))
        b.turn = chess.WHITE
        if not b.is_valid() or b.is_check() or b.outcome() is not None:
            continue
        stalemates = mates = 0
        for m in list(b.legal_moves):
            b.push(m)
            if b.is_checkmate():
                mates += 1
            elif not b.is_check() and not any(chess.Board.generate_legal_moves(b)):
                stalemates += 1
            b.pop()
        if stalemates and not mates:
            return b


def _stalemating(board, move):
    board.push(move)
    try:
        return not board.is_check() and not any(chess.Board.generate_legal_moves(board))
    finally:
        board.pop()


def cmd_probes(args):
    bot = load_bot(KIT / "my_bot" / "bot.py")
    t = args.time
    rows = []

    # 1. Stalemate wins: the bot must take the win; under standard rules it must not stalemate.
    for seed in range(3):
        b = _stalemate_probe_board(variants.find("lab-stalematewin"), 100 + seed)
        m = bot.get_move(b, t)
        rows.append((f"stalemate-win #{seed + 1}", _stalemating(b, m), f"{b.fen()} -> {m.uci()}"))
        s = chess.Board(b.fen())
        m2 = bot.get_move(s, t)
        rows.append((f"standard avoids stalemate #{seed + 1}", not _stalemating(s, m2), f"-> {m2.uci()}"))

    # 2. Five-check with one check left: any check wins at once.
    rng = random.Random(7)
    found = 0
    while found < 3:
        b = variants.find("lab-5check").from_chess960_pos(rng.randrange(960))
        for _ in range(rng.randrange(8, 24)):
            moves = list(b.legal_moves)
            if not moves or b.outcome():
                break
            b.push(rng.choice(moves))
        if b.outcome() or not any(b.gives_check(m) for m in b.legal_moves):
            continue
        b.remaining_checks[b.turn] = 1
        m = bot.get_move(b, t)
        found += 1
        rows.append((f"5check: last check wins #{found}", b.gives_check(m), f"{b.fen()} -> {m.uci()}"))

    # 3. Double knight: the only legal moves are knight double jumps that block a check.
    b = variants.find("lab-doubleknight")("4r2k/8/8/8/8/N7/3P1P2/3RKR2 w - - 0 1")
    legal = sorted(x.uci() for x in b.legal_moves)
    m = bot.get_move(b, t)
    rows.append(("double knight: only moves are blocking jumps", m.uci() in legal,
                 f"legal {legal} -> {m.uci()}"))

    # 4. Forced capture: a bad capture is compulsory; the answer must still be legal.
    b = variants.find("lab-forcedcapture")("4k3/8/8/3p4/8/8/3Q4/4K3 w - - 0 1")
    legal = sorted(x.uci() for x in b.legal_moves)
    m = bot.get_move(b, t)
    rows.append(("forced capture: Qxd5 is the only move", m.uci() in legal, f"legal {legal} -> {m.uci()}"))

    bad = 0
    for name, ok, detail in rows:
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {name:<44} {detail}")
    print("probes:", "PASS" if not bad else f"{bad} FAIL")
    return 0 if not bad else 1


# ----------------------------------------------------------------------------- run / report

def _variant_list(spec):
    if spec in ("all", None):
        names = variants.available()
        return names + [n for n in lab_variants.LAB_RULES if n not in names]
    if spec == "lab":
        return list(lab_variants.LAB_RULES)
    return [s.strip() for s in spec.split(",") if s.strip()]


def _semantics(name, pgn_path, a_name):
    """Variant-specific evidence that our bot plays the rule, from its own moves."""
    s = Counter()
    if not pgn_path.exists():
        return s
    with open(pgn_path, encoding="utf-8") as f:
        while True:
            game = chess.pgn.read_game(f)
            if game is None:
                break
            ours = chess.WHITE if game.headers.get("White") == a_name else chess.BLACK
            board = game.board()
            for move in game.mainline_moves():
                mine = board.turn == ours
                if mine and name == "lab-doubleknight" and board._is_double(move):
                    s["our double jumps"] += 1
                if mine and name in ("3check", "lab-5check") and board.gives_check(move):
                    s["our checks"] += 1
                if mine and board.is_capture(move):
                    s["our captures"] += 1
                board.push(move)
            if name == "lab-stalematewin" and not board.is_check() and not any(chess.Board.generate_legal_moves(board)):
                s["won by stalemate" if board.turn != ours else "lost by stalemate"] += 1
    return s


def _play(variant, opponent, games, limit, seed, max_plies, tag):
    RESULTS.mkdir(parents=True, exist_ok=True)
    log = RESULTS / f"{variant}--{tag}.jsonl"
    pgn = RESULTS / f"{variant}--{tag}.pgn"
    for f in (log, pgn):
        f.unlink(missing_ok=True)
    cmd = [sys.executable, "tools/match.py", "--a", "my_bot", "--b", opponent, "--variant", variant,
           "--games", str(games), "--time", str(limit), "--workers", "1", "--seed", str(seed),
           "--max-plies", str(max_plies), "--log", str(log), "--pgn", str(pgn)]
    proc = subprocess.run(cmd, cwd=LAB, capture_output=True, text=True)
    rows = [json.loads(line) for line in open(log, encoding="utf-8")] if log.exists() else []
    return rows, pgn, proc


def cmd_run(args):
    if not LAB.exists():
        print("no lab kit: run `python tools/rule_lab.py kit` first")
        return 1
    status = 0
    for i, name in enumerate(_variant_list(args.variants)):
        out = RESULTS / f"{name}.json"
        if out.exists() and not args.force:
            print(f"skip {name} (done; --force to redo)")
            continue
        t0 = time.time()
        result = {"variant": name, "time": args.time, "games": [], "endings": Counter(), "semantics": Counter()}
        plan = [("random", 2), ("greedy", 2)] + ([("my_bot", 2)] if name in SELFPLAY else [])
        for opponent, n in plan:
            rows, pgn, proc = _play(name, opponent, n, args.time, args.seed + i, args.max_plies, opponent)
            if not rows:
                result["games"].append({"opponent": opponent, "error": proc.stderr[-800:] or proc.stdout[-800:]})
                continue
            for g in rows:
                a_white = g["a_white"]
                score = 0.5 if g["result"] == "1/2-1/2" else float((g["result"] == "1-0") == a_white)
                result["games"].append({"opponent": opponent, "score": score, "reason": g["reason"],
                                        "plies": g["plies"], "max_think": g["a_max_think"]})
                result["endings"][g["reason"].split(" (")[0]] += 1
            result["semantics"].update(_semantics(name, pgn, "my_bot"))
        games = [g for g in result["games"] if "score" in g]
        failures = [g for g in games if g["score"] < 1 and any(w in g["reason"] for w in FAILURE_WORDS)]
        errors = [g for g in result["games"] if "error" in g]
        vs_random = sum(g["score"] for g in games if g["opponent"] == "random")
        slowest = max((g["max_think"] for g in games), default=0.0)
        ok = not failures and not errors and slowest < args.time and vs_random >= 1.5
        result.update(seconds=round(time.time() - t0), failures=len(failures) + len(errors),
                      vs_random=vs_random, slowest=slowest, verdict="PASS" if ok else "FAIL")
        result["endings"], result["semantics"] = dict(result["endings"]), dict(result["semantics"])
        out.write_text(json.dumps(result, indent=1), encoding="utf-8")
        status |= not ok
        print(f"{result['verdict']} {name:<18} games {len(games)}, failures {result['failures']}, "
              f"vs random {vs_random}/2, slowest {slowest:.3f}s ({result['seconds']}s)", flush=True)
        if errors:
            print("   ", errors[0]["error"].strip().splitlines()[-1])
    return status


def cmd_report(args):
    files = sorted(RESULTS.glob("*.json"))
    if not files:
        print("no results yet")
        return 1
    print(f"{'variant':<18} {'verdict':<7} {'games':>5} {'fail':>4} {'vsRnd':>5} {'vsGrd':>5} "
          f"{'self':>5} {'slowest':>8}  endings / rule evidence")
    for f in files:
        r = json.loads(f.read_text(encoding="utf-8"))
        g = [x for x in r["games"] if "score" in x]

        def pts(opp):
            s = [x["score"] for x in g if x["opponent"] == opp]
            return f"{sum(s):g}/{len(s)}" if s else "-"
        ends = ", ".join(f"{k} {v}" for k, v in sorted(r["endings"].items()))
        sem = ", ".join(f"{k} {v}" for k, v in sorted(r["semantics"].items()) if k != "our captures")
        print(f"{r['variant']:<18} {r['verdict']:<7} {len(g):>5} {r['failures']:>4} {pts('random'):>5} "
              f"{pts('greedy'):>5} {pts('my_bot'):>5} {r['slowest']:>7.3f}s  {ends}" + (f" | {sem}" if sem else ""))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("selftest")
    p.add_argument("--variants", default="lab")
    p.add_argument("--games", type=int, default=30)
    p.add_argument("--max-plies", type=int, default=120)
    p.add_argument("--seed", type=int, default=1)
    p = sub.add_parser("kit")
    p.add_argument("--bot", help="bot file to test instead of my_bot/bot.py")
    p = sub.add_parser("probes")
    p.add_argument("--time", type=float, default=0.25)
    p = sub.add_parser("run")
    p.add_argument("--variants", default="all", help="all, lab, or a comma list")
    p.add_argument("--time", type=float, default=0.25)
    p.add_argument("--seed", type=int, default=31)
    p.add_argument("--max-plies", type=int, default=200)
    p.add_argument("--force", action="store_true")
    sub.add_parser("report")
    args = ap.parse_args()
    return {"selftest": cmd_selftest, "kit": cmd_kit, "probes": cmd_probes,
            "run": cmd_run, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
