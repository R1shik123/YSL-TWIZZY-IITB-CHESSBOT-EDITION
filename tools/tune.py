"""Fit Appendix A weights to datagen CSVs or check an evaluator against the trace."""

import argparse
import csv
import hashlib
import math
import re
import sys
import tempfile
from array import array
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

import chess
import numpy as np

from _common import KIT, load_bot, resolve_bot
from features import INDEX, MATERIAL_NAMES, MAX_PHASE, NAMES, SECTIONS, W, exact_eval, sample_positions, trace


TEMPO = INDEX["TEMPO"]
PIECE_VALUES = (0, 1, 3, 3, 5, 9, 0)
CACHE_VERSION = b"p2-02/2"
PST_SQUARE = re.compile(r"^(PST_(?:MG|EG)\[[PNBQ]\])\[([a-h][1-8])\]$")
MIRROR = np.arange(len(NAMES))
for index, name in enumerate(NAMES):
    match = PST_SQUARE.fullmatch(name)
    if match:
        prefix, square = match.groups()
        MIRROR[index] = INDEX[f"{prefix}[{chess.square_name(chess.parse_square(square) ^ 7)}]"]


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -60, 60)))


class Matrix:
    """White-view coordinate matrix. The nonlinear terms enter as fixed offsets."""

    def __init__(self, rows, cols, values, offsets):
        self.rows = np.asarray(rows, dtype=np.intp)
        self.cols = np.asarray(cols, dtype=np.intp)
        self.values = np.asarray(values, dtype=np.float64)
        self.offsets = np.asarray(offsets, dtype=np.float64)

    def scores(self, weights, cols):
        return self.offsets + np.bincount(
            self.rows, self.values * weights[cols], minlength=len(self.offsets)
        )

    def gradient(self, error, cols):
        return np.bincount(
            cols, self.values * error[self.rows], minlength=len(NAMES)
        )


class MatrixBuilder:
    def __init__(self):
        self.rows, self.cols, self.values = array("i"), array("i"), array("d")
        self.offsets = []

    def append(self, position):
        cols, mg, eg, phase, offset, fade, _ = position
        fraction = phase / MAX_PHASE
        for col, m, e in zip(cols, mg, eg):
            value = m if col == TEMPO else (m * fraction + e * (1 - fraction)) * fade
            if value:
                self.rows.append(len(self.offsets))
                self.cols.append(col)
                self.values.append(value)
        self.offsets.append(offset)

    def matrix(self):
        return Matrix(self.rows, self.cols, self.values, self.offsets)


def hanging_capture(board):
    for move in board.generate_legal_captures():
        target = board.piece_type_at(move.to_square) or chess.PAWN  # En passant.
        attacker = board.piece_type_at(move.from_square)
        if (PIECE_VALUES[target] > PIECE_VALUES[attacker]
                or not board.is_attacked_by(not board.turn, move.to_square)):
            return True
    return False


def read_csv(paths, drop_hanging, sections):
    builder = MatrixBuilder()
    results, scores, groups = [], [], []
    legacy = False
    for file_index, path in enumerate(paths):
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            fields = set(reader.fieldnames or ())
            if not {"fen", "result", "score"} <= fields:
                raise ValueError(f"{path}: expected fen,result,score columns")
            legacy |= "game" not in fields
            for record in reader:
                try:
                    board = chess.Board(record["fen"], chess960=True)
                    result = float(record["result"])
                    raw_score = record["score"].strip()
                    score = float(raw_score) if raw_score else math.nan
                    if result not in (0.0, 0.5, 1.0) or (raw_score and not math.isfinite(score)):
                        raise ValueError("invalid result or score")
                    game = record.get("game")
                    if "game" in fields and not game:
                        raise ValueError("missing game ID")
                except (ValueError, TypeError, AttributeError) as error:
                    raise ValueError(f"{path}:{reader.line_num}: {error}") from error
                if board.is_check() or (drop_hanging and hanging_capture(board)):
                    continue
                position = trace(board, sections)
                if position[-1]:
                    continue
                builder.append(position)
                results.append(result)
                scores.append(score)
                groups.append(f"{file_index}:{game or reader.line_num}")
    if len(results) < 2:
        raise ValueError("need at least two eligible positions for training and holdout")
    return builder.matrix(), np.array(results), np.array(scores), np.array(groups), legacy


def load_csv(paths, drop_hanging, sections=SECTIONS):
    digest = hashlib.sha1(CACHE_VERSION + bytes([drop_hanging]))
    for section in sorted(sections):
        digest.update(section.encode("ascii"))
    for path in paths:
        digest.update(b"\0file\0")
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    runs = KIT / "runs"
    runs.mkdir(exist_ok=True)
    cache = runs / f"coef-{digest.hexdigest()}.npz"
    if cache.exists():
        with np.load(cache, allow_pickle=False) as data:
            matrix = Matrix(data["rows"], data["cols"], data["values"], data["offsets"])
            return matrix, data["results"], data["scores"], data["groups"], data["legacy"].item()
    matrix, results, scores, groups, legacy = read_csv(paths, drop_hanging, sections)
    # Publish a complete archive so simultaneous runs never read a partial matrix.
    with tempfile.NamedTemporaryFile(dir=runs, suffix=".npz", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        np.savez_compressed(temporary, rows=matrix.rows, cols=matrix.cols, values=matrix.values,
                            offsets=matrix.offsets, results=results, scores=scores, groups=groups, legacy=legacy)
        temporary.replace(cache)
    finally:
        temporary.unlink(missing_ok=True)
    return matrix, results, scores, groups, legacy


def split(groups, seed):
    games, inverse = np.unique(groups, return_inverse=True)
    if len(games) < 2:
        raise ValueError("need at least two eligible games for a game-level holdout")
    n = min(len(games) - 1, max(1, round(0.1 * len(games))))
    order = sorted(range(len(games)), key=lambda i: hashlib.blake2b(
        f"{seed}:{games[i]}".encode(), digest_size=8
    ).digest())
    holdout = np.isin(inverse, order[:n])
    return ~holdout, holdout


def fit_k(scores, results):
    """Calibrate the sigmoid on training results before blending in engine scores."""
    if not np.any(scores):
        return 0.01
    low, high = 0.0, 0.05
    for _ in range(10):
        slopes = np.linspace(low, high, 11)
        losses = [np.mean((sigmoid(k * scores) - results) ** 2) for k in slopes]
        best = int(np.argmin(losses))
        low, high = slopes[max(0, best - 1)], slopes[min(10, best + 1)]
    return float(slopes[best])


def optimize(matrix, results, labels, train, holdout, initial, mapping, k, args, baseline=None):
    cols = mapping[matrix.cols]
    weights = initial.copy()
    frozen = [INDEX[name] for name in MATERIAL_NAMES] if args.freeze == "mat" else []
    # --freeze-prefix: these terms stay in the model at their starting values (leaving a section out of
    # --sections instead drops its terms from the fitted evaluation, which biases every other weight)
    frozen += [INDEX[name] for name in NAMES if any(name.startswith(p) for p in getattr(args, "freeze_prefix", []))]
    first, second = np.zeros_like(weights), np.zeros_like(weights)
    residual = np.zeros(len(labels))
    scale = 2 * k / np.count_nonzero(train)

    def probabilities(params):
        return sigmoid(k * matrix.scores(params, cols))

    best = weights.copy()
    probability = probabilities(weights)
    before = best_loss = float(np.mean((probability[holdout] - labels[holdout]) ** 2))
    best_epoch = 0
    for epoch in range(1, args.epochs + 1):
        error = probability - labels
        residual[train] = scale * error[train] * probability[train] * (1 - probability[train])
        gradient = matrix.gradient(residual, cols)
        gradient[frozen] = 0
        first = 0.9 * first + 0.1 * gradient
        second = 0.999 * second + 0.001 * gradient ** 2
        weights -= args.lr * (first / (1 - 0.9 ** epoch)) / (np.sqrt(second / (1 - 0.999 ** epoch)) + 1e-8)
        probability = probabilities(weights)
        error = probability - labels
        candidate_loss = float(np.mean(error[holdout] ** 2))
        if candidate_loss < best_loss:
            best, best_loss, best_epoch = weights.copy(), candidate_loss, epoch
        if epoch % 100 == 0:
            result_loss = np.mean((probability[holdout] - results[holdout]) ** 2)
            print(f"epoch {epoch}: train {np.mean(error[train] ** 2):.6f}, "
                  f"holdout {candidate_loss:.6f}, vs result {result_loss:.6f}", flush=True)
        if epoch - best_epoch >= 300:
            break
    if baseline is None:
        baseline = initial
    final = baseline + getattr(args, "step", 1.0) * (best[mapping] - baseline)
    cap = getattr(args, "max_change", None)
    if cap is not None:
        final = np.clip(final, baseline - cap, baseline + cap)
    rounded = np.rint(final).astype(np.int64)
    before = float(np.mean((sigmoid(k * matrix.scores(baseline, matrix.cols))[holdout] - labels[holdout]) ** 2))
    after = float(np.mean((sigmoid(k * matrix.scores(rounded, matrix.cols))[holdout] - labels[holdout]) ** 2))
    return rounded, before, after


def initial_weights(tie, source=W):
    mapping = np.minimum(np.arange(len(NAMES)), MIRROR) if tie else np.arange(len(NAMES))
    weights = np.array([source[name] for name in NAMES], dtype=np.float64)
    if tie:
        weights = np.rint((weights + weights[MIRROR]) / 2)
    return weights, mapping


def tune(paths, args):
    matrix, results, scores, groups, legacy = load_csv(paths, args.drop_hanging, args.sections)
    if legacy:
        print("Warning: legacy CSV rows without game IDs use a position-level split.", file=sys.stderr)
    train, holdout = split(groups, args.seed)
    source = bot_weights(args.init) if args.init else W
    baseline, _ = initial_weights(False, source)
    initial, mapping = initial_weights(args.pst_sym, source)
    k = fit_k(matrix.scores(baseline, matrix.cols)[train], results[train])
    labels = results.copy()
    scored = np.isfinite(scores)
    labels[scored] = args.lam * results[scored] + (1 - args.lam) * sigmoid(k * scores[scored])
    weights, before, after = optimize(matrix, results, labels, train, holdout, initial, mapping, k, args, baseline)
    result_before, result_after = [
        float(np.mean((sigmoid(k * matrix.scores(vector, matrix.cols))[holdout] - results[holdout]) ** 2))
        for vector in (baseline, weights)
    ]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output = KIT / "runs" / f"tune-{stamp}.py"
    with output.open("x", encoding="ascii") as handle:
        print("W = {", file=handle)
        for name, value in zip(NAMES, weights):
            print(f"    {name!r}: {value},", file=handle)
        print("}", file=handle)
    changes = weights - baseline
    largest = np.argsort(np.abs(changes))[-8:][::-1]
    print(f"K={k:.8g}, train={train.sum()}, holdout={holdout.sum()}, holdout MSE {before:.6f} -> {after:.6f}")
    print(f"Holdout vs result MSE {result_before:.6f} -> {result_after:.6f}")
    print("Largest changes: " + ", ".join(f"{NAMES[i]} {changes[i]:+.0f}" for i in largest))
    print(f"Python weights: {output}")
    return output, k, before, after, result_before, result_after


def bot_weights(spec):
    return read_bot_weights(load_bot(resolve_bot(spec)))


def read_bot_weights(bot):
    weights = getattr(bot, "W", {})
    if not isinstance(weights, Mapping) or any(
        name not in INDEX or type(value) is not int for name, value in weights.items()
    ):
        raise ValueError("bot.W must map canonical names from features.NAMES to integer weights")
    return W | dict(weights)


def check(spec, requested):
    path = resolve_bot(spec)
    bot = load_bot(path)
    weights = read_bot_weights(bot)
    for section in SECTIONS:
        setattr(bot, f"USE_EVAL_{section}", section in requested)
    mismatches = 0
    for board in sample_positions(2000, 1):
        expected, actual = exact_eval(board, weights, requested), bot.evaluate(board)
        if expected != actual:
            mismatches += 1
            if mismatches <= 5:
                print(f"trace={expected}, bot={actual}, FEN={board.fen()}", file=sys.stderr)
    print(f"{2000 - mismatches}/2000 positions matched {path}")
    return bool(mismatches)


def selftest(args):
    args.freeze, args.pst_sym = "mat", True
    initial, mapping = initial_weights(True)
    delta = np.zeros_like(initial)
    rng = np.random.default_rng(2)
    for index, name in enumerate(NAMES):
        if name.startswith("PST_") and mapping[index] == index:
            delta[index] = rng.integers(-20, 21)
        elif name.startswith("MOB_"):
            delta[index] = initial[index] * 0.5
        elif name.startswith(("DOUBLED_", "ISOLATED_", "PASSED_")):
            delta[index] = initial[index] * -0.5
    builder = MatrixBuilder()
    for board in sample_positions(30000, 2):
        position = trace(board, args.sections)
        if not position[-1]:
            builder.append(position)
    matrix = builder.matrix()
    train, holdout = split(np.arange(len(matrix.offsets)), 2)
    cols = mapping[matrix.cols]
    k = 0.01
    labels = sigmoid(k * matrix.scores(initial + delta, cols))
    recovered, before, after = optimize(matrix, labels, labels, train, holdout, initial, mapping, k, args)
    # Fold file-mirror aliases before counting nonzero rows for each shared weight.
    cells, inverse = np.unique(matrix.rows * len(NAMES) + cols, return_inverse=True)
    nonzero = np.bincount(inverse, matrix.values) != 0
    frequency = np.bincount(cells[nonzero] % len(NAMES), minlength=len(NAMES))
    active = frequency >= 500
    correlation = np.corrcoef(delta[active], (recovered - initial)[active])[0, 1]
    print(f"Selftest K={k}, holdout MSE {before:.6f} -> {after:.6f}, "
          f"correlation {correlation:.3f} across {active.sum()} weights")
    return not (after < before and correlation >= 0.9)


def parse_sections(value):
    sections = frozenset(part.strip().upper() for part in value.split(",") if part.strip())
    if not sections <= SECTIONS:
        raise argparse.ArgumentTypeError("expected comma-separated sections A4 through A8")
    return sections


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="*", help="one or more datagen CSVs")
    parser.add_argument("--check", metavar="BOT", help="check exact parity on 2000 Chess960 positions")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--sections", type=parse_sections, default=SECTIONS,
                        help='enabled terms, e.g. A4,A5 (default: all); "" for A1-A3 only')
    parser.add_argument("--lam", type=float, default=0.5, help="game-result proportion (0-1)")
    parser.add_argument("--freeze", nargs="?", const="mat", choices=("mat", "none"), default="mat")
    parser.add_argument("--freeze-prefix", action="append", default=[], metavar="PREFIX",
                        help="also keep every weight whose name starts with PREFIX fixed (repeatable), e.g. PASSED_")
    parser.add_argument("--drop-hanging", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--pst-sym", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--epochs", "--steps", type=int, default=3000)
    parser.add_argument("--lr", type=float, default=1.0, help="Adam learning rate in centipawns")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--init", metavar="BOT", help="warm-start with this bot's weights")
    parser.add_argument("--step", type=float, default=1.0, help="apply this fraction of the fitted change")
    parser.add_argument("--max-change", type=int, help="cap each weight change in centipawns")
    args = parser.parse_args()
    if sum((bool(args.check), bool(args.csv), args.selftest)) != 1:
        parser.error("provide CSV files, --check BOT or --selftest")
    if not 0 <= args.lam <= 1 or args.epochs < 1 or not math.isfinite(args.lr) or args.lr <= 0:
        parser.error("require 0 <= --lam <= 1, --epochs >= 1 and finite --lr > 0")
    if not math.isfinite(args.step) or (args.max_change is not None and args.max_change < 0):
        parser.error("require a finite --step and --max-change >= 0")
    try:
        if args.check:
            return check(args.check, args.sections)
        if args.selftest:
            return selftest(args)
        tune(args.csv, args)
        return 0
    except (OSError, ValueError) as error:
        parser.exit(1, f"tune: {error}\n")


if __name__ == "__main__":
    sys.exit(main())
