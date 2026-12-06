"""Generate variant self-play and fit material values from game results."""

import argparse
import importlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch

import chess.pgn
import chess.variant
import numpy as np

from _common import FAILURE_WORDS, KIT, resolve_bot
from tune import sigmoid


PIECES = chess.PIECE_TYPES[:-1]
RESULTS = {"1-0": 1.0, "1/2-1/2": 0.5, "0-1": 0.0}


def generate(args):
    if args.out.exists():
        raise ValueError(f"output already exists: {args.out}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    bot = KIT / "runs" / "fitbot.py"
    bot.parent.mkdir(exist_ok=True)
    source = resolve_bot("my_bot").read_text(encoding="utf-8")
    source, count = re.subn(r"(?m)^HARD_MARGIN = [0-9.]+", "HARD_MARGIN = 0.03", source)
    if count != 1:
        raise ValueError("expected exactly one HARD_MARGIN setting")
    bot.write_text(source, encoding="utf-8", newline="\n")
    log = args.out.with_suffix(".jsonl")
    if log.exists():
        raise ValueError(f"match log already exists: {log}")
    subprocess.run([sys.executable, str(KIT / "tools/match.py"), "--a", str(bot), "--b", str(bot),
                    "--variant", args.name, "--time", str(args.time), "--games", str(args.games),
                    "--workers", str(args.workers), "--pgn", str(args.out), "--log", str(log)], check=True)
    with log.open(encoding="utf-8") as handle:
        failures = sum(any(word in record["reason"].lower() for word in FAILURE_WORDS)
                       for record in map(json.loads, handle))
    if failures:
        raise ValueError(f"{failures} match failure(s); see {log}")


def counts(board, color):
    pocket = board.pockets[color] if hasattr(board, "pockets") else None
    return tuple(board.pieces_mask(piece, color).bit_count() +
                 (pocket.count(piece) if pocket is not None else 0) for piece in PIECES)


def positions(game, board, split):
    previous = (counts(board, chess.WHITE), counts(board, chess.BLACK))
    kept = []
    for ply, node in enumerate(game.mainline(), 1):
        board.push(node.move)
        current = (counts(board, chess.WHITE), counts(board, chess.BLACK))
        if ply > 8 and current == previous and not board.is_check():
            row = tuple(w - b for w, b in zip(*current)) + (1 if board.turn else -1,)
            if split:
                row = row + (0,) * 6 if board.occupied.bit_count() >= 17 else (0,) * 6 + row
            kept.append(row)
        previous = current
    if len(kept) > 20:
        kept = [kept[i] for i in np.linspace(0, len(kept) - 1, 20, dtype=int)]
    return kept


def read_games(paths, split):
    features, labels, game_ids = [], [], []
    games = 0
    for path in paths:
        with path.open(encoding="utf-8-sig") as handle:
            while game := chess.pgn.read_game(handle):
                if game.errors:
                    raise ValueError(f"{path}: invalid PGN at game {games + 1}: {game.errors[0]}")
                label = RESULTS.get(game.headers.get("Result"))
                if label is None:
                    continue
                subset = positions(game, game.board(), split)
                if not subset:
                    continue
                features.extend(subset)
                labels.extend([label] * len(subset))
                game_ids.extend([games] * len(subset))
                games += 1
    if not games:
        raise ValueError("no eligible games")
    return np.array(features), np.array(labels), np.array(game_ids), games


def solve(x, total, positive):
    beta = np.zeros(x.shape[1])
    penalty = 1e-6 * np.eye(len(beta))
    for _ in range(25):
        p = sigmoid(x @ beta)
        gradient = x.T @ (total * p - positive) + penalty @ beta
        hessian = (x.T * (total * p * (1 - p))) @ x + penalty
        change = np.linalg.solve(hessian, gradient)
        beta -= change
        if np.max(np.abs(change)) < 1e-8:
            break
    return beta


def fit(args):
    if args.board:
        module, name = args.board.split(":", 1)
        board_class = getattr(importlib.import_module(module), name)
        # The PGN parser must use the custom class too, to recognise its legal SAN.
        with patch.object(chess.pgn.Headers, "variant", return_value=board_class):
            xs, ys, gs, games = read_games(args.pgn, args.split_phase)
    else:
        xs, ys, gs, games = read_games(args.pgn, args.split_phase)
    x, index = np.unique(xs, axis=0, return_inverse=True)
    index = index.reshape(-1)

    def estimate(weight):
        total = np.bincount(index, weights=weight, minlength=len(x))
        positive = np.bincount(index, weights=weight * ys, minlength=len(x))
        return solve(x, total, positive)

    beta = estimate(np.ones(len(ys)))
    rng = np.random.default_rng(1)
    samples = []
    for _ in range(args.boot):
        counts_by_game = np.bincount(rng.integers(games, size=games), minlength=games)
        samples.append(estimate(counts_by_game[gs]))
    interval = np.quantile(np.array(samples) / args.k, (0.025, 0.975), axis=0) if samples else None
    print(f"{games:,} games / {len(ys):,} positions (K={args.k:g})")
    for phase, offset in (("MG", 0), ("EG", 6)) if args.split_phase else (("MG/EG", 0),):
        values = beta[offset:offset + 6]
        cp = values / args.k
        print(f"{phase} logits " + " ".join(f"{s}={v:+.4f}" for s, v in zip(("P", "N", "B", "R", "Q", "tempo"), values)))
        if abs(values[0]) > 1e-8:
            print(f"{phase} pawn=100 " + " ".join(f"{s}={v:.0f}" for s, v in zip("PNBRQ", 100 * values / values[0])))
        print(f"{phase} coefficient/K " + " ".join(f"{s}={v:.0f}" for s, v in zip(("P", "N", "B", "R", "Q", "tempo"), cp)))
        if interval is not None:
            print(f"{phase} 95% game bootstrap " + " ".join(
                f"{s}=[{lo:.0f},{hi:.0f}]" for s, lo, hi in
                zip(("P", "N", "B", "R", "Q", "tempo"), *interval[:, offset:offset + 6])))
        phases = ("MG", "EG") if phase == "MG/EG" else (phase,)
        print(" | ".join(", ".join(f"'MAT_{p}[{s}]': {v:.0f}" for s, v in zip("PNBRQ", cp)) for p in phases))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    gen = commands.add_parser("gen")
    gen.add_argument("name")
    gen.add_argument("--games", type=int, default=200)
    gen.add_argument("--time", type=float, default=0.1)
    gen.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2 - 1))
    gen.add_argument("--out", type=Path, required=True)
    fit_parser = commands.add_parser("fit")
    fit_parser.add_argument("pgn", type=Path, nargs="+")
    fit_parser.add_argument("--board", help="custom class as module:Class")
    fit_parser.add_argument("--split-phase", action="store_true")
    fit_parser.add_argument("--boot", type=int, default=200)
    fit_parser.add_argument("--k", type=float, default=0.0059)
    args = parser.parse_args()
    try:
        if args.command == "gen":
            if args.games < 2 or args.workers < 1 or not math.isfinite(args.time) or args.time <= 0.03:
                parser.error("require at least two games, positive workers and finite time > 0.03")
            generate(args)
        else:
            if args.boot < 0 or not math.isfinite(args.k) or args.k <= 0:
                parser.error("require --boot >= 0 and finite --k > 0")
            fit(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"fit_values: {error}\n")


if __name__ == "__main__":
    main()
