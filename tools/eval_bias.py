"""Compare evaluation families with analysed move scores without writing training labels."""

import argparse
import csv
from datetime import datetime
from pathlib import Path

import chess
import numpy as np

from _common import KIT, load_bot, resolve_bot
from features import MAX_PHASE, NAMES, PASSED, SECTIONS, W, _components, exact_eval, sample_positions, trace
from tune import hanging_capture


def family(name):
    group = name.split("[", 1)[0].rsplit("_", 1)[0]
    if group in ("MAT", "PST", "MOB"):
        return f"{group}_{name.split('[')[1][0]}"
    return {"SHELTER_PAWN": "shelter", "SHELTER_OPEN": "shelter"}.get(group, group.lower())


FAMILY_BY_COL = [family(name) for name in NAMES]
FAMILIES = list(dict.fromkeys((*FAMILY_BY_COL, "king_attack", "mop_up")))
FAMILY_INDEX = {name: i for i, name in enumerate(FAMILIES)}
TEMPO = FAMILY_INDEX["tempo"]
CANDIDATES = ("pawn attacks N", "pawn attacks B", "pawn attacks R", "pawn attacks Q",
              "hanging pieces", "rook on seventh", "knight outposts",
              "same-color bishop pawns", "king distance to passed pawn", "queen near enemy king zone")
PHASES = ("24-17", "16-9", "8-0")
BALANCES = ("equal", "minor up", "exchange up", "pawn up", "other")
PIECES = (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
FILE_A, FILE_H = chess.BB_FILES[0], chess.BB_FILES[-1]


def contributions(board, weights, sections):
    cols, mg, eg, phase, offset, fade, drop = trace(board, sections)
    if drop:
        return None
    sign = 1 if board.turn else -1
    values = np.zeros(len(FAMILIES))
    for i, m, e in zip(cols, mg, eg):
        name = NAMES[i]
        if name != "TEMPO":
            amount = (m * phase + e * (MAX_PHASE - phase)) * weights[name] / MAX_PHASE
            values[FAMILY_INDEX[FAMILY_BY_COL[i]]] += sign * fade * amount
    if offset or {"A5", "A8"} <= sections:
        _, _, _, attack, mop_up, _ = _components(board, sections)
        values[FAMILY_INDEX["king_attack"]] = sign * fade * attack * phase / MAX_PHASE
        values[FAMILY_INDEX["mop_up"]] = sign * fade * mop_up

    # The taper and fade round separately. Assign their small residual to the largest family.
    exact = exact_eval(board, weights, sections) - weights["TEMPO"]
    delta = exact - values.sum()
    assert abs(delta) <= 1 + abs(fade) + 1e-7, (board.fen(), delta)
    if delta:
        values[np.argmax(np.abs(values))] += delta
    assert abs(values.sum() - exact) <= 1, board.fen()
    values[TEMPO] = weights["TEMPO"]
    return values, phase


def pawn_attacks(pawns, color):
    left, right = pawns & ~FILE_A, pawns & ~FILE_H
    if color:
        return ((left << 7) | (right << 9)) & chess.BB_ALL
    return (left >> 9) | (right >> 7)


def pawn_span(attacks, color):
    if color:
        attacks |= attacks << 8
        attacks |= attacks << 16
        return (attacks | attacks << 32) & chess.BB_ALL
    attacks |= attacks >> 8
    attacks |= attacks >> 16
    return attacks | attacks >> 32


def king_passed_distance(board, color, own_pawns, enemy_pawns):
    king = board.king(color)
    if king is None:
        return 0
    passed = [sq for sq in chess.scan_forward(own_pawns) if not PASSED[color][sq] & enemy_pawns]
    if not passed:
        return 0
    advance = max(sq >> 3 if color else 7 - (sq >> 3) for sq in passed)
    return min(chess.square_distance(king, sq) for sq in passed
               if (sq >> 3 if color else 7 - (sq >> 3)) == advance)


def candidate_terms(board, phase):
    pawn_masks = [board.pieces_mask(chess.PAWN, color) for color in (False, True)]
    pawn_hits = [pawn_attacks(pawn_masks[color], color) for color in (False, True)]
    attacks = [0, 0]
    for color in (False, True):
        for sq in chess.scan_forward(board.occupied_co[color]):
            attacks[color] |= board.attacks_mask(sq)
    values = np.zeros(len(CANDIDATES))
    for color in (False, True):
        own, pawns, own_pawn_hits = board.occupied_co[color], pawn_masks[color], pawn_hits[color]
        enemy_hits = pawn_hits[not color]
        sign = 1 if color == board.turn else -1
        for i, pt in enumerate(PIECES):
            values[i] += sign * (board.pieces_mask(pt, color) & enemy_hits).bit_count()
        values[4] += sign * (own & ~board.kings & attacks[not color] & ~attacks[color]).bit_count()
        seventh = chess.BB_RANK_7 if color else chess.BB_RANK_2
        values[5] += sign * (own & board.rooks & seventh).bit_count()
        outposts = own & board.knights & own_pawn_hits & ~pawn_span(enemy_hits, not color)
        values[6] += sign * outposts.bit_count()
        for shade in (chess.BB_LIGHT_SQUARES, chess.BB_DARK_SQUARES):
            values[7] += sign * (own & board.bishops & shade).bit_count() * (pawns & shade).bit_count()
        if phase <= 8:
            values[8] += sign * king_passed_distance(board, color, pawns, pawn_masks[not color])
        king = board.king(not color)
        if king is not None:
            # The king zone includes its adjacent squares.
            values[9] += sign * sum(chess.square_distance(sq, king) <= 3
                                   for sq in chess.scan_forward(own & board.queens))
    return values


def balance_class(board):
    wp, wn, wb, wr, wq = (
        board.pieces_mask(pt, True).bit_count() - board.pieces_mask(pt, False).bit_count()
        for pt in chess.PIECE_TYPES[:-1]
    )
    minor = wn + wb
    if not (wp or minor or wr or wq):
        return BALANCES[0]
    if not (wp or wr or wq) and abs(minor) == 1:
        return BALANCES[1]
    if not (wp or wq) and abs(wr) == 1 and minor == -wr:
        return BALANCES[2]
    if not (minor or wr or wq) and abs(wp) == 1:
        return BALANCES[3]
    return BALANCES[4]


def read_rows(paths, weights, sections, max_abs):
    x, y, games, candidates, phases, balances = [], [], [], [], [], []
    for file_index, path in enumerate(paths):
        with path.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            if not {"fen", "cp_before", "game", "ply", "result"} <= set(reader.fieldnames or ()):
                raise ValueError(f"{path}: expected analyze_games.py moves.csv columns")
            for row in reader:
                try:
                    score = float(row["cp_before"])
                except (TypeError, ValueError):
                    continue
                # The producer clips mate scores at +/-2000.
                if not np.isfinite(score) or abs(score) >= 2000 or abs(score) > max_abs or int(row["ply"]) < 16:
                    continue
                board = chess.Board(row["fen"], chess960=True)
                if board.is_check() or hanging_capture(board):
                    continue
                measured = contributions(board, weights, sections)
                if measured is None:
                    continue
                values, phase = measured
                x.append(values)
                y.append(score)
                games.append((file_index, row["game"]))
                candidates.append(candidate_terms(board, phase))
                phases.append(PHASES[0 if phase >= 17 else 1 if phase >= 9 else 2])
                balances.append(balance_class(board))
    if len(x) < 2:
        raise ValueError("fewer than two eligible positions")
    return np.asarray(x), np.asarray(y), games, np.asarray(candidates), np.asarray(phases), np.asarray(balances)


def fit(x, y):
    design = np.column_stack((np.ones(len(x)), x))
    weights = np.linalg.lstsq(design, y, rcond=None)[0]
    return weights, y - design @ weights


def statistics(x, y, tempo, candidates, phases, balances):
    coefficients, residual = fit(x, y - tempo)
    tied, _ = fit((x.sum(axis=1) + tempo)[:, None], y)
    dx = candidates - candidates.mean(axis=0)
    dy = residual - residual.mean()
    covariance = dx.T @ dy
    energy = np.sum(dx * dx, axis=0)
    slopes = np.divide(covariance, energy, out=np.full(len(CANDIDATES), np.nan), where=energy > 0)
    variance = float(dy @ dy)
    shares = np.divide(covariance ** 2, energy * variance, out=np.zeros(len(CANDIDATES)),
                       where=(energy > 0) & (variance > np.finfo(float).eps * len(residual)))
    buckets = []
    for group, names in ((phases, PHASES), (balances, BALANCES)):
        for name in names:
            subset = residual[group == name]
            buckets.append(float(subset.mean()) if len(subset) else np.nan)
    return np.r_[tied[1], coefficients, slopes, buckets], shares


def diagnose(data, boot):
    x, y, games, candidates, phases, balances = data
    active = np.any(x != 0, axis=0)
    active[TEMPO] = False  # A constant tempo is collinear with the fitted intercept.
    indices = np.flatnonzero(active)
    x, tempo = x[:, indices], x[:, TEMPO]
    args = (x, y, tempo, candidates, phases, balances)
    point, shares = statistics(*args)
    by_game = {}
    for i, game in enumerate(games):
        by_game.setdefault(game, []).append(i)
    groups = [np.asarray(rows) for rows in by_game.values()]
    rng = np.random.default_rng(1)
    draws = []
    for _ in range(boot):
        sample = np.concatenate([groups[i] for i in rng.integers(len(groups), size=len(groups))])
        draws.append(statistics(*(a[sample] for a in args))[0])
    bootstrapped = np.asarray(draws)
    names = ["global", "intercept", *(FAMILIES[i] for i in indices),
             *CANDIDATES, *PHASES, *BALANCES]
    categories = (["global", "intercept"] + ["family"] * len(indices)
                  + ["candidate"] * len(CANDIDATES) + ["phase"] * len(PHASES) + ["balance"] * len(BALANCES))
    rows = []
    for i, (category, name, estimate) in enumerate(zip(categories, names, point)):
        samples = bootstrapped[:, i]
        samples = samples[np.isfinite(samples)]
        lo, hi = np.quantile(samples, (0.05, 0.95)) if len(samples) else (np.nan, np.nan)
        share = shares[CANDIDATES.index(name)] if category == "candidate" else ""
        rows.append((category, name, estimate, lo, hi, share))
    rows.append(("family_fixed", "tempo", 1.0, 1.0, 1.0, ""))
    return rows, len(groups)


def show(rows, positions, games):
    def fmt(row):
        _, name, estimate, lo, hi, share = row
        if not np.isfinite(estimate):
            return f"{name} n/a"
        interval = f"[{lo:+.2f}, {hi:+.2f}]" if np.isfinite(lo) else "[n/a]"
        result = f"{name} {estimate:+.2f} {interval}"
        return f"{result} ({share:.1%})" if share != "" else result

    def print_rows(title, group):
        print(title)
        for start in range(0, len(group), 3):
            print("  " + " | ".join(map(fmt, group[start:start + 3])))

    output = KIT / "runs" / f"eval_bias-{datetime.now():%Y%m%d-%H%M%S-%f}.csv"
    output.parent.mkdir(exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("kind", "term", "estimate", "low90", "high90", "residual_variance_share"))
        writer.writerows(rows)
    print(f"{games} games / {positions} positions kept; {fmt(rows[0])}; tempo fixed with intercept")
    families = sorted((row for row in rows if row[0] == "family"),
                      key=lambda row: abs(row[2] - 1) / max(row[4] - row[3], 1e-12), reverse=True)
    candidates = sorted((row for row in rows if row[0] == "candidate"), key=lambda row: row[5], reverse=True)
    print_rows("Families (scale, 90% interval)", families)
    print_rows("Missing terms (cp per unit, 90% interval, residual variance)", candidates)
    print_rows("Phase residual mean (cp)", [row for row in rows if row[0] == "phase"])
    print_rows("Material residual mean (cp)", [row for row in rows if row[0] == "balance"])
    print(output)


def selftest():
    perturbed = {name: value * 2 if name.startswith("MOB_") else (
        int(value / 2) if name.startswith(("PST_MG[N]", "PST_EG[N]")) else value
    ) for name, value in W.items()}
    rows, labels = [], []
    for board in sample_positions(3000, 5):
        values = contributions(board, W, SECTIONS)
        if values is not None:
            rows.append(values[0])
            labels.append(exact_eval(board, perturbed, SECTIONS))
    x, y = np.asarray(rows), np.asarray(labels)
    active = np.any(x != 0, axis=0)
    active[TEMPO] = False
    coefficients, _ = fit(x[:, active], y - x[:, TEMPO])
    result = dict(zip(np.asarray(FAMILIES)[active], coefficients[1:]))
    expected = {name: 2.0 if name.startswith("MOB_") else 0.5 if name == "PST_N" else 1.0 for name in result}
    assert {"MOB_N", "MOB_B", "MOB_R", "MOB_Q", "PST_N"} <= result.keys()
    worst = max(abs(value - expected[name]) for name, value in result.items())
    print("Selftest: " + ", ".join(f"{name}={value:.3f}" for name, value in result.items()
                                   if name.startswith("MOB_") or name == "PST_N"))
    print(f"{len(rows)} positions; maximum family error {worst:.3f}")
    if worst > 0.1:
        raise ValueError("selftest exceeded 0.1: " + ", ".join(
            f"{name}={value:.3f}" for name, value in result.items() if abs(value - expected[name]) > 0.1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("moves", nargs="*", type=Path, help="CSV files from tools/analyze_games.py")
    parser.add_argument("--bot", default="my_bot")
    parser.add_argument("--max-abs", type=int, default=400)
    parser.add_argument("--boot", type=int, default=200)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if bool(args.moves) == args.selftest or args.boot < 1 or args.max_abs < 1:
        parser.error("provide CSV files or --selftest, with positive --boot and --max-abs")
    try:
        if args.selftest:
            selftest()
        else:
            bot = load_bot(resolve_bot(args.bot))
            sections = {flag for flag in SECTIONS if getattr(bot, f"USE_EVAL_{flag}", False)}
            data = read_rows(args.moves, W | dict(bot.W), sections, args.max_abs)
            rows, games = diagnose(data, args.boot)
            show(rows, len(data[1]), games)
    except (OSError, AttributeError, ValueError) as error:
        parser.exit(1, f"eval_bias: {error}\n")


if __name__ == "__main__":
    main()
