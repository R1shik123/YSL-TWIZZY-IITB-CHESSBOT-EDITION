"""
YSL TWIZZY: Chessbot League 2026 bot (v3 + p1-08 fixes).

STATUS (each switch is an UPPERCASE flag; ON only after a timed SPRT accepted it):
  Search, ON: iterative deepening fail-soft alpha-beta, quiescence (captures, queen
    promotions, all evasions in check, delta pruning), transposition table (2^18 entries,
    int moves, kept for the game), ordering (TT move, MVV-LVA, 2 killers, history),
    check extension, mate-distance pruning, repetition / 50-move / 200-ply draws with
    contempt, null move (USE_NMP), reverse futility (USE_RFP), futility (USE_FUT).
    v3 = v2 + those three: +12.8 +/- 7.9 Elo at 0.25 s (5952 games).
  Search, OFF: late move pruning (USE_LMP: collapses, it prunes real quiet refutations at
    our depth 4-6); PVS (USE_PVS: -13.8 +/- 10.6 Elo); LMR + IIR, SEE, aspiration windows
    (USE_LMR, USE_IIR, USE_SEE, USE_ASP: in the timed test queue).
  Evaluation, ON: tapered material + piece-square tables built from formulas at import,
    tempo. OFF: pawn structure, mobility and king attack, king shelter, bishop pair / rook
    files / development, endgame rules: mop-up and "can't win" scaling (USE_EVAL_A4..A8:
    rejected in tests the harness audit voided; being re-tested).
  Safety: stop at limit - 0.076 s (p1-16: one absolute margin, measured in the Docker arena emulation); root draw guard (don't throw a
    win away with a move that draws at once); forced moves search the reply instead;
    generic rules mode (board.outcome() at every node) when the board isn't standard.

What this file must respect (problem statement + starter kit):
  * get_move(board, time_limit) returns a chess.Move from board.legal_moves.
  * board is a python-chess board in Chess960 mode with the full move history.
    In the finals it may be a subclass with different rules, so never rebuild
    it from a FEN and never hard-code the rules: ask the board (legal_moves,
    push/pop, outcome).
  * time_limit is for this move only (0.25 / 0.5 / 1.0 s). The referee starts
    its clock before our process has even rebuilt the board, so we stop well
    short of it.
  * Only this file is submitted: standard library, chess and numpy only; no
    threads, no files, no prints in the final version.

File layout (docs/PLAN.md), one job per section:
  CONSTANTS: SEARCH (B1)  limits, search tunables and feature flags (all UCI options in tests)
  CONSTANTS: EVAL (B2)    evaluation weights and flags
  EVALUATION (B2)         evaluate(board): side to move's view, colour-symmetric
  SEARCH (B1)             tables, ordering, SEE, qsearch, negamax, root, iterative deepening
  ENTRY POINT (B1)        get_move(): deadline, draw guard, forced moves, safe fallback
"""

import gc
import math
import time
from operator import itemgetter

import chess

# Python's cyclic garbage collector paused for 40-80 ms in tests once a big
# table existed, which alone can lose a 0.25 s move. Reference counting still
# frees almost everything; just don't build reference cycles.
gc.disable()


# ===== CONSTANTS: SEARCH =====
# Every UPPERCASE int/float/bool here is a UCI option in tools/uci_bot.py (A/B tests, SPSA).
# Anything derived from them at import is rebuilt by on_options_changed().

# Fractions of time_limit, measured from the moment get_move() is called.
HARD_STOP = 1.0    # share of the limit the search may use; 1.0 since p1-16 (the deadline is time_limit - HARD_MARGIN)
SOFT_STOP = 0.45   # unused since Phase 1 (time can't be banked, so we search up to HARD_STOP); name kept
WARM_UP = 0.15     # seconds of throwaway search at import (p1-16): the arena times import separately (5 s),
                   # so the first real move no longer pays for cold code paths
HARD_MARGIN = 0.076  # seconds the search stops before time_limit (p1-16). The time outside the bot is a fixed
                     # number of ms, not a share of the limit: over 116k Docker-emulated moves it was 0.9 ms at
                     # p50, 4.9 ms at p99.9 and 101 ms at worst (one stall); 101 - 25 ms keeps even that stall
                     # 25 ms inside the referee's 50 ms tolerance. 0.174 / 0.424 / 0.924 s at 0.25 / 0.5 / 1.0 s.

MATE = 100_000     # mate in `ply` plies scores MATE - ply
DRAW = 0           # neutral draw score (the search uses draw_score(ply), which adds contempt)
MAX_PLY = 64
INF = 1_000_000
MATE_BOUND = MATE - 1000   # scores beyond this are mates
CONTEMPT = 10      # a draw scores -CONTEMPT for the side that was to move at the root

# Transposition table: 2^18 slots, about 55 MB when full. MUST NOT go above 19 (256 MB limit).
TT_BITS = 18
TT_SIZE = 1 << TT_BITS
TT_MASK = TT_SIZE - 1
EXACT, LOWER, UPPER = 0, 1, 2

# Piece values by type (-, P, N, B, R, Q, K) for move ordering (MVV-LVA), delta pruning and SEE.
SEE_VAL = (0, 100, 320, 330, 500, 900, 20000)

# Test hook: when an int, the search stops after this many nodes (node-limited games in
# tools/sprt.py --nodes, independent of CPU speed). The arena never sets it.
NODE_LIMIT = None

# Search tunables (Appendix B's numbers). Most are used by the Phase 2 bundles.
RFP_DEPTH = 6
RFP_MARGIN = 90
RFP_IMPROVING = 40
NMP_MIN_DEPTH = 3
NMP_BASE = 2       # R = 2 below depth 8 (Heinz 1999: adaptive null-move R)
NMP_DIV = 4
LMR_MIN_DEPTH = 3
LMR_BASE = 0.75
LMR_DIV = 2.25
LMR_SHALLOW = 6     # below this depth a late move is reduced by at most one ply (p1-07)
LMP_DEPTH = 4
LMP_BASE = 3
FUT_DEPTH = 3
FUT_MARGIN = 120
DELTA_MARGIN = 200   # quiescence: skip a capture that can't lift the score to alpha even with this bonus
ASP_WINDOW = 81
IIR_DEPTH = 4
# p1-11: margins calibrated on our own search (A1, ProbCut method: spread of deep minus static eval
# over 174 positions from our games, recalibrated on the A4-A8 evaluation). Per depth, because
# that spread barely grows with depth.
RFP_M1, RFP_M2, RFP_M3, RFP_M4, RFP_M5, RFP_M6 = 90, 120, 130, 140, 150, 160
FUT_M1, FUT_M2, FUT_M3 = 220, 300, 310
RAZOR_M1, RAZOR_M2 = 220, 300

# Phase 2 feature flags: each bundle sets its flag to True when its SPRT accepts it (A/B via UCI).
USE_PVS = False
USE_ASP = True
USE_NMP = True
USE_LMR = True
USE_LMP = False
USE_TT_KEEP = False  # an UPPER-bound store keeps the slot's old move for the same position (D1, night 2)
USE_RFP = True
USE_FUT = True
USE_SEE = True
USE_IIR = True
USE_CM = False      # countermove heuristic (p1-07)
USE_RFP_TABLE = False     # p1-11: RFP margin from RFP_M1..6, no "improving" term
USE_FUT_TABLE = False     # p1-11: futility margin from FUT_M1..3
USE_RAZOR = False         # p1-11: razoring at depth 1-2
USE_THREAT_ORDER = False  # p1-11: quiet moves onto squares a cheaper enemy piece attacks go last
USE_CONT_HIST = False     # p1-11: 1-ply continuation history in quiet ordering
DEBUG_TT_EVAL = False     # tools only (D1-057): check every static eval reused from the TT against evaluate()
USE_QS_CHECKS = True      # p1-14: quiet checking moves in the first ply of quiescence (standard chess only)
QS_CHECK_SEE = True       # ... skipping checks whose piece is simply lost (SEE < 0)
QS_CHECK_MARGIN = 453     # ... and only when stand-pat + this margin reaches alpha (10000 = always)

# Root draw guard (BUILD_SPEC 4a): when winning by at least GUARD_SCORE, don't play a move that
# draws at once if another root move scored within GUARD_LOSS of the best.
GUARD_SCORE = 800
GUARD_LOSS = 250


# ===== CONSTANTS: EVAL =====
USE_EVAL_A4 = True
USE_EVAL_A5 = True
USE_EVAL_A6 = True
USE_EVAL_A7 = True
USE_EVAL_A8 = True
PAWN_HASH_MAX = 1 << 15

_SYMBOLS = "-PNBRQK"
_FULL = chess.BB_ALL
_FILE_A, _FILE_H = chess.BB_FILES[0], chess.BB_FILES[7]
_NA, _KA, _SQ = chess.BB_KNIGHT_ATTACKS, chess.BB_KING_ATTACKS, chess.BB_SQUARES
_DA, _DM = chess.BB_DIAG_ATTACKS, chess.BB_DIAG_MASKS
_RA, _RM = chess.BB_RANK_ATTACKS, chess.BB_RANK_MASKS
_FA, _FM = chess.BB_FILE_ATTACKS, chess.BB_FILE_MASKS

def _pst(pt, sq, endgame):
    """Piece-square bonus for a WHITE piece of type pt on sq (Appendix A2 formulas).

    cd is the distance from the centre (0 in the middle four squares, 6 in a corner):
    most pieces like the centre, pawns like to advance, the king hides in the middlegame
    and centralises in the endgame."""
    f, r = sq & 7, sq >> 3
    cd = max(3 - f, f - 4) + max(3 - r, r - 4)
    if pt == chess.PAWN:
        if endgame:
            return (0, 0, 8, 16, 30, 55, 95, 0)[r]
        v = (0, 0, 4, 8, 16, 30, 55, 0)[r]
        if r in (3, 4):
            v += 10 if f in (3, 4) else 5 if f in (2, 5) else 0
        return v
    if pt == chess.KNIGHT:
        return 24 - 8 * cd
    if pt == chess.BISHOP:
        if endgame:
            return 10 - 3 * cd
        return 12 - 4 * cd + (8 if f == r or f + r == 7 else 0)   # long diagonals
    if pt == chess.ROOK:
        if endgame:
            return 10 if r == 6 else 0
        return (16 if r == 6 else 0) + (6 if f in (3, 4) else 0)
    if pt == chess.QUEEN:
        if endgame:
            return 12 - 4 * cd
        return 0 if r == 0 else 4 - 2 * cd
    if endgame:                                                     # king
        return 30 - 10 * cd
    if r == 0:
        return 20 if f in (0, 1, 2, 6, 7) else 0
    return -10 if r == 1 else -30 - 12 * (r - 2)


def _seed_weights():
    """Seed our Appendix A weights under the canonical tracing names."""
    weights = {
        "TEMPO": 10, "SHELTER_PAWN_MG": 10, "SHELTER_OPEN_MG": -15,
        "CASTLE_RIGHTS_MG": 10, "UNDEVELOPED_MG": -10,
    }
    phase_seeds = (
        ("MG", (90, 320, 335, 470, 950), (-10, -10, 30, 25, 12), (5, 10, 15, 25, 40, 60), (4, 4, 2, 1)),
        ("EG", (115, 305, 325, 520, 960), (-20, -15, 50, 10, 6), (10, 20, 35, 55, 85, 130), (4, 5, 4, 2)),
    )
    for phase, material, structure, passed, mobility in phase_seeds:
        for symbol, value in zip(_SYMBOLS[1:6], material):
            weights[f"MAT_{phase}[{symbol}]"] = value
        for pt in chess.PIECE_TYPES:
            for sq, name in enumerate(chess.SQUARE_NAMES):
                weights[f"PST_{phase}[{_SYMBOLS[pt]}][{name}]"] = _pst(pt, sq, phase == "EG")
        for name, value in zip(("DOUBLED", "ISOLATED", "BISHOP_PAIR", "ROOK_OPEN", "ROOK_SEMI"), structure):
            weights[f"{name}_{phase}"] = value
        for rank, value in enumerate(passed, 1):
            weights[f"PASSED_{phase}[{rank}]"] = value
        for symbol, value in zip("NBRQ", mobility):
            weights[f"MOB_{phase}[{symbol}]"] = value
    return weights


W = {
    'MAT_MG[P]': 90,
    'MAT_MG[N]': 320,
    'MAT_MG[B]': 335,
    'MAT_MG[R]': 470,
    'MAT_MG[Q]': 950,
    'PST_MG[P][a1]': 0,
    'PST_MG[P][b1]': 0,
    'PST_MG[P][c1]': 0,
    'PST_MG[P][d1]': 0,
    'PST_MG[P][e1]': 0,
    'PST_MG[P][f1]': 0,
    'PST_MG[P][g1]': 0,
    'PST_MG[P][h1]': 0,
    'PST_MG[P][a2]': -7,
    'PST_MG[P][b2]': -2,
    'PST_MG[P][c2]': -3,
    'PST_MG[P][d2]': -1,
    'PST_MG[P][e2]': -1,
    'PST_MG[P][f2]': -3,
    'PST_MG[P][g2]': -2,
    'PST_MG[P][h2]': -7,
    'PST_MG[P][a3]': -3,
    'PST_MG[P][b3]': 4,
    'PST_MG[P][c3]': 0,
    'PST_MG[P][d3]': 6,
    'PST_MG[P][e3]': 6,
    'PST_MG[P][f3]': 0,
    'PST_MG[P][g3]': 4,
    'PST_MG[P][h3]': -3,
    'PST_MG[P][a4]': -1,
    'PST_MG[P][b4]': 2,
    'PST_MG[P][c4]': 10,
    'PST_MG[P][d4]': 18,
    'PST_MG[P][e4]': 18,
    'PST_MG[P][f4]': 10,
    'PST_MG[P][g4]': 2,
    'PST_MG[P][h4]': -1,
    'PST_MG[P][a5]': 15,
    'PST_MG[P][b5]': 7,
    'PST_MG[P][c5]': 17,
    'PST_MG[P][d5]': 17,
    'PST_MG[P][e5]': 17,
    'PST_MG[P][f5]': 17,
    'PST_MG[P][g5]': 7,
    'PST_MG[P][h5]': 15,
    'PST_MG[P][a6]': 21,
    'PST_MG[P][b6]': 34,
    'PST_MG[P][c6]': 22,
    'PST_MG[P][d6]': 37,
    'PST_MG[P][e6]': 37,
    'PST_MG[P][f6]': 22,
    'PST_MG[P][g6]': 34,
    'PST_MG[P][h6]': 21,
    'PST_MG[P][a7]': 50,
    'PST_MG[P][b7]': 57,
    'PST_MG[P][c7]': 62,
    'PST_MG[P][d7]': 47,
    'PST_MG[P][e7]': 47,
    'PST_MG[P][f7]': 62,
    'PST_MG[P][g7]': 57,
    'PST_MG[P][h7]': 50,
    'PST_MG[P][a8]': 0,
    'PST_MG[P][b8]': 0,
    'PST_MG[P][c8]': 0,
    'PST_MG[P][d8]': 0,
    'PST_MG[P][e8]': 0,
    'PST_MG[P][f8]': 0,
    'PST_MG[P][g8]': 0,
    'PST_MG[P][h8]': 0,
    'PST_MG[N][a1]': -16,
    'PST_MG[N][b1]': -7,
    'PST_MG[N][c1]': -12,
    'PST_MG[N][d1]': -8,
    'PST_MG[N][e1]': -8,
    'PST_MG[N][f1]': -12,
    'PST_MG[N][g1]': -7,
    'PST_MG[N][h1]': -16,
    'PST_MG[N][a2]': -24,
    'PST_MG[N][b2]': -5,
    'PST_MG[N][c2]': 7,
    'PST_MG[N][d2]': 12,
    'PST_MG[N][e2]': 12,
    'PST_MG[N][f2]': 7,
    'PST_MG[N][g2]': -5,
    'PST_MG[N][h2]': -24,
    'PST_MG[N][a3]': -14,
    'PST_MG[N][b3]': -8,
    'PST_MG[N][c3]': 0,
    'PST_MG[N][d3]': 20,
    'PST_MG[N][e3]': 20,
    'PST_MG[N][f3]': 0,
    'PST_MG[N][g3]': -8,
    'PST_MG[N][h3]': -14,
    'PST_MG[N][a4]': -7,
    'PST_MG[N][b4]': 0,
    'PST_MG[N][c4]': 24,
    'PST_MG[N][d4]': 30,
    'PST_MG[N][e4]': 30,
    'PST_MG[N][f4]': 24,
    'PST_MG[N][g4]': 0,
    'PST_MG[N][h4]': -7,
    'PST_MG[N][a5]': -6,
    'PST_MG[N][b5]': 16,
    'PST_MG[N][c5]': 12,
    'PST_MG[N][d5]': 32,
    'PST_MG[N][e5]': 32,
    'PST_MG[N][f5]': 12,
    'PST_MG[N][g5]': 16,
    'PST_MG[N][h5]': -6,
    'PST_MG[N][a6]': 1,
    'PST_MG[N][b6]': 9,
    'PST_MG[N][c6]': 16,
    'PST_MG[N][d6]': 24,
    'PST_MG[N][e6]': 24,
    'PST_MG[N][f6]': 16,
    'PST_MG[N][g6]': 9,
    'PST_MG[N][h6]': 1,
    'PST_MG[N][a7]': -24,
    'PST_MG[N][b7]': -16,
    'PST_MG[N][c7]': 8,
    'PST_MG[N][d7]': 0,
    'PST_MG[N][e7]': 0,
    'PST_MG[N][f7]': 8,
    'PST_MG[N][g7]': -16,
    'PST_MG[N][h7]': -24,
    'PST_MG[N][a8]': -32,
    'PST_MG[N][b8]': -21,
    'PST_MG[N][c8]': -16,
    'PST_MG[N][d8]': -7,
    'PST_MG[N][e8]': -7,
    'PST_MG[N][f8]': -16,
    'PST_MG[N][g8]': -21,
    'PST_MG[N][h8]': -32,
    'PST_MG[B][a1]': -1,
    'PST_MG[B][b1]': -16,
    'PST_MG[B][c1]': 5,
    'PST_MG[B][d1]': 7,
    'PST_MG[B][e1]': 7,
    'PST_MG[B][f1]': 5,
    'PST_MG[B][g1]': -16,
    'PST_MG[B][h1]': -1,
    'PST_MG[B][a2]': -17,
    'PST_MG[B][b2]': 12,
    'PST_MG[B][c2]': 8,
    'PST_MG[B][d2]': 13,
    'PST_MG[B][e2]': 13,
    'PST_MG[B][f2]': 8,
    'PST_MG[B][g2]': 12,
    'PST_MG[B][h2]': -17,
    'PST_MG[B][a3]': -2,
    'PST_MG[B][b3]': 2,
    'PST_MG[B][c3]': 7,
    'PST_MG[B][d3]': 7,
    'PST_MG[B][e3]': 7,
    'PST_MG[B][f3]': 7,
    'PST_MG[B][g3]': 2,
    'PST_MG[B][h3]': -2,
    'PST_MG[B][a4]': 8,
    'PST_MG[B][b4]': -3,
    'PST_MG[B][c4]': 10,
    'PST_MG[B][d4]': 18,
    'PST_MG[B][e4]': 18,
    'PST_MG[B][f4]': 10,
    'PST_MG[B][g4]': -3,
    'PST_MG[B][h4]': 8,
    'PST_MG[B][a5]': -9,
    'PST_MG[B][b5]': 12,
    'PST_MG[B][c5]': 15,
    'PST_MG[B][d5]': 25,
    'PST_MG[B][e5]': 25,
    'PST_MG[B][f5]': 15,
    'PST_MG[B][g5]': 12,
    'PST_MG[B][h5]': -9,
    'PST_MG[B][a6]': 4,
    'PST_MG[B][b6]': -9,
    'PST_MG[B][c6]': 18,
    'PST_MG[B][d6]': 15,
    'PST_MG[B][e6]': 15,
    'PST_MG[B][f6]': 18,
    'PST_MG[B][g6]': -9,
    'PST_MG[B][h6]': 4,
    'PST_MG[B][a7]': -16,
    'PST_MG[B][b7]': -5,
    'PST_MG[B][c7]': -8,
    'PST_MG[B][d7]': -4,
    'PST_MG[B][e7]': -4,
    'PST_MG[B][f7]': -8,
    'PST_MG[B][g7]': -5,
    'PST_MG[B][h7]': -16,
    'PST_MG[B][a8]': -10,
    'PST_MG[B][b8]': 0,
    'PST_MG[B][c8]': -4,
    'PST_MG[B][d8]': -8,
    'PST_MG[B][e8]': -8,
    'PST_MG[B][f8]': -4,
    'PST_MG[B][g8]': 0,
    'PST_MG[B][h8]': -10,
    'PST_MG[R][a1]': -8,
    'PST_MG[R][b1]': 6,
    'PST_MG[R][c1]': -1,
    'PST_MG[R][d1]': 14,
    'PST_MG[R][e1]': 12,
    'PST_MG[R][f1]': 0,
    'PST_MG[R][g1]': -6,
    'PST_MG[R][h1]': -8,
    'PST_MG[R][a2]': -9,
    'PST_MG[R][b2]': -8,
    'PST_MG[R][c2]': 8,
    'PST_MG[R][d2]': -2,
    'PST_MG[R][e2]': 14,
    'PST_MG[R][f2]': -8,
    'PST_MG[R][g2]': 9,
    'PST_MG[R][h2]': -8,
    'PST_MG[R][a3]': -8,
    'PST_MG[R][b3]': 8,
    'PST_MG[R][c3]': 8,
    'PST_MG[R][d3]': 14,
    'PST_MG[R][e3]': -3,
    'PST_MG[R][f3]': 4,
    'PST_MG[R][g3]': 8,
    'PST_MG[R][h3]': -8,
    'PST_MG[R][a4]': 5,
    'PST_MG[R][b4]': -8,
    'PST_MG[R][c4]': -7,
    'PST_MG[R][d4]': -3,
    'PST_MG[R][e4]': -2,
    'PST_MG[R][f4]': -1,
    'PST_MG[R][g4]': -8,
    'PST_MG[R][h4]': 9,
    'PST_MG[R][a5]': 8,
    'PST_MG[R][b5]': 8,
    'PST_MG[R][c5]': -8,
    'PST_MG[R][d5]': 2,
    'PST_MG[R][e5]': -2,
    'PST_MG[R][f5]': 9,
    'PST_MG[R][g5]': -9,
    'PST_MG[R][h5]': 8,
    'PST_MG[R][a6]': 7,
    'PST_MG[R][b6]': 9,
    'PST_MG[R][c6]': 8,
    'PST_MG[R][d6]': 14,
    'PST_MG[R][e6]': 13,
    'PST_MG[R][f6]': 6,
    'PST_MG[R][g6]': 8,
    'PST_MG[R][h6]': 8,
    'PST_MG[R][a7]': 23,
    'PST_MG[R][b7]': 23,
    'PST_MG[R][c7]': 21,
    'PST_MG[R][d7]': 28,
    'PST_MG[R][e7]': 29,
    'PST_MG[R][f7]': 18,
    'PST_MG[R][g7]': 8,
    'PST_MG[R][h7]': 17,
    'PST_MG[R][a8]': 5,
    'PST_MG[R][b8]': 8,
    'PST_MG[R][c8]': -7,
    'PST_MG[R][d8]': 14,
    'PST_MG[R][e8]': 0,
    'PST_MG[R][f8]': 5,
    'PST_MG[R][g8]': 4,
    'PST_MG[R][h8]': -7,
    'PST_MG[Q][a1]': -7,
    'PST_MG[Q][b1]': -4,
    'PST_MG[Q][c1]': 3,
    'PST_MG[Q][d1]': 9,
    'PST_MG[Q][e1]': 9,
    'PST_MG[Q][f1]': 3,
    'PST_MG[Q][g1]': -4,
    'PST_MG[Q][h1]': -7,
    'PST_MG[Q][a2]': -14,
    'PST_MG[Q][b2]': -4,
    'PST_MG[Q][c2]': 6,
    'PST_MG[Q][d2]': 7,
    'PST_MG[Q][e2]': 7,
    'PST_MG[Q][f2]': 6,
    'PST_MG[Q][g2]': -4,
    'PST_MG[Q][h2]': -14,
    'PST_MG[Q][a3]': 3,
    'PST_MG[Q][b3]': 1,
    'PST_MG[Q][c3]': -9,
    'PST_MG[Q][d3]': -7,
    'PST_MG[Q][e3]': -7,
    'PST_MG[Q][f3]': -9,
    'PST_MG[Q][g3]': 1,
    'PST_MG[Q][h3]': 3,
    'PST_MG[Q][a4]': -7,
    'PST_MG[Q][b4]': -7,
    'PST_MG[Q][c4]': 7,
    'PST_MG[Q][d4]': 1,
    'PST_MG[Q][e4]': 1,
    'PST_MG[Q][f4]': 7,
    'PST_MG[Q][g4]': -7,
    'PST_MG[Q][h4]': -7,
    'PST_MG[Q][a5]': -11,
    'PST_MG[Q][b5]': 5,
    'PST_MG[Q][c5]': 4,
    'PST_MG[Q][d5]': -3,
    'PST_MG[Q][e5]': -3,
    'PST_MG[Q][f5]': 4,
    'PST_MG[Q][g5]': 5,
    'PST_MG[Q][h5]': -11,
    'PST_MG[Q][a6]': 4,
    'PST_MG[Q][b6]': 6,
    'PST_MG[Q][c6]': 8,
    'PST_MG[Q][d6]': 10,
    'PST_MG[Q][e6]': 10,
    'PST_MG[Q][f6]': 8,
    'PST_MG[Q][g6]': 6,
    'PST_MG[Q][h6]': 4,
    'PST_MG[Q][a7]': -15,
    'PST_MG[Q][b7]': 2,
    'PST_MG[Q][c7]': -9,
    'PST_MG[Q][d7]': 8,
    'PST_MG[Q][e7]': 8,
    'PST_MG[Q][f7]': -9,
    'PST_MG[Q][g7]': 2,
    'PST_MG[Q][h7]': -15,
    'PST_MG[Q][a8]': -1,
    'PST_MG[Q][b8]': 0,
    'PST_MG[Q][c8]': 5,
    'PST_MG[Q][d8]': 6,
    'PST_MG[Q][e8]': 6,
    'PST_MG[Q][f8]': 5,
    'PST_MG[Q][g8]': 0,
    'PST_MG[Q][h8]': -1,
    'PST_MG[K][a1]': 27,
    'PST_MG[K][b1]': 24,
    'PST_MG[K][c1]': 18,
    'PST_MG[K][d1]': -5,
    'PST_MG[K][e1]': -7,
    'PST_MG[K][f1]': 9,
    'PST_MG[K][g1]': 27,
    'PST_MG[K][h1]': 21,
    'PST_MG[K][a2]': -18,
    'PST_MG[K][b2]': -1,
    'PST_MG[K][c2]': -18,
    'PST_MG[K][d2]': -18,
    'PST_MG[K][e2]': -9,
    'PST_MG[K][f2]': -19,
    'PST_MG[K][g2]': -2,
    'PST_MG[K][h2]': -2,
    'PST_MG[K][a3]': -37,
    'PST_MG[K][b3]': -38,
    'PST_MG[K][c3]': -38,
    'PST_MG[K][d3]': -38,
    'PST_MG[K][e3]': -39,
    'PST_MG[K][f3]': -34,
    'PST_MG[K][g3]': -23,
    'PST_MG[K][h3]': -37,
    'PST_MG[K][a4]': -41,
    'PST_MG[K][b4]': -49,
    'PST_MG[K][c4]': -35,
    'PST_MG[K][d4]': -50,
    'PST_MG[K][e4]': -49,
    'PST_MG[K][f4]': -34,
    'PST_MG[K][g4]': -37,
    'PST_MG[K][h4]': -37,
    'PST_MG[K][a5]': -50,
    'PST_MG[K][b5]': -48,
    'PST_MG[K][c5]': -53,
    'PST_MG[K][d5]': -50,
    'PST_MG[K][e5]': -61,
    'PST_MG[K][f5]': -51,
    'PST_MG[K][g5]': -49,
    'PST_MG[K][h5]': -56,
    'PST_MG[K][a6]': -61,
    'PST_MG[K][b6]': -62,
    'PST_MG[K][c6]': -60,
    'PST_MG[K][d6]': -61,
    'PST_MG[K][e6]': -71,
    'PST_MG[K][f6]': -62,
    'PST_MG[K][g6]': -60,
    'PST_MG[K][h6]': -61,
    'PST_MG[K][a7]': -82,
    'PST_MG[K][b7]': -81,
    'PST_MG[K][c7]': -81,
    'PST_MG[K][d7]': -76,
    'PST_MG[K][e7]': -75,
    'PST_MG[K][f7]': -75,
    'PST_MG[K][g7]': -73,
    'PST_MG[K][h7]': -77,
    'PST_MG[K][a8]': -90,
    'PST_MG[K][b8]': -89,
    'PST_MG[K][c8]': -94,
    'PST_MG[K][d8]': -93,
    'PST_MG[K][e8]': -91,
    'PST_MG[K][f8]': -86,
    'PST_MG[K][g8]': -89,
    'PST_MG[K][h8]': -89,
    'MOB_MG[N]': 7,
    'MOB_MG[B]': 7,
    'MOB_MG[R]': 6,
    'MOB_MG[Q]': 5,
    'DOUBLED_MG': -13,
    'ISOLATED_MG': -4,
    'BISHOP_PAIR_MG': 38,
    'ROOK_OPEN_MG': 30,
    'ROOK_SEMI_MG': 20,
    'PASSED_MG[1]': -4,
    'PASSED_MG[2]': 1,
    'PASSED_MG[3]': 6,
    'PASSED_MG[4]': 17,
    'PASSED_MG[5]': 31,
    'PASSED_MG[6]': 55,
    'SHELTER_PAWN_MG': 12,
    'SHELTER_OPEN_MG': -9,
    'CASTLE_RIGHTS_MG': 6,
    'UNDEVELOPED_MG': -5,
    'MAT_EG[P]': 115,
    'MAT_EG[N]': 305,
    'MAT_EG[B]': 325,
    'MAT_EG[R]': 520,
    'MAT_EG[Q]': 960,
    'PST_EG[P][a1]': 0,
    'PST_EG[P][b1]': 0,
    'PST_EG[P][c1]': 0,
    'PST_EG[P][d1]': 0,
    'PST_EG[P][e1]': 0,
    'PST_EG[P][f1]': 0,
    'PST_EG[P][g1]': 0,
    'PST_EG[P][h1]': 0,
    'PST_EG[P][a2]': 8,
    'PST_EG[P][b2]': 5,
    'PST_EG[P][c2]': 5,
    'PST_EG[P][d2]': 9,
    'PST_EG[P][e2]': 9,
    'PST_EG[P][f2]': 5,
    'PST_EG[P][g2]': 5,
    'PST_EG[P][h2]': 8,
    'PST_EG[P][a3]': 14,
    'PST_EG[P][b3]': 0,
    'PST_EG[P][c3]': 4,
    'PST_EG[P][d3]': 6,
    'PST_EG[P][e3]': 6,
    'PST_EG[P][f3]': 4,
    'PST_EG[P][g3]': 0,
    'PST_EG[P][h3]': 14,
    'PST_EG[P][a4]': 10,
    'PST_EG[P][b4]': 10,
    'PST_EG[P][c4]': 7,
    'PST_EG[P][d4]': 7,
    'PST_EG[P][e4]': 7,
    'PST_EG[P][f4]': 7,
    'PST_EG[P][g4]': 10,
    'PST_EG[P][h4]': 10,
    'PST_EG[P][a5]': 38,
    'PST_EG[P][b5]': 26,
    'PST_EG[P][c5]': 21,
    'PST_EG[P][d5]': 21,
    'PST_EG[P][e5]': 21,
    'PST_EG[P][f5]': 21,
    'PST_EG[P][g5]': 26,
    'PST_EG[P][h5]': 38,
    'PST_EG[P][a6]': 63,
    'PST_EG[P][b6]': 63,
    'PST_EG[P][c6]': 60,
    'PST_EG[P][d6]': 46,
    'PST_EG[P][e6]': 46,
    'PST_EG[P][f6]': 60,
    'PST_EG[P][g6]': 63,
    'PST_EG[P][h6]': 63,
    'PST_EG[P][a7]': 87,
    'PST_EG[P][b7]': 103,
    'PST_EG[P][c7]': 103,
    'PST_EG[P][d7]': 86,
    'PST_EG[P][e7]': 86,
    'PST_EG[P][f7]': 103,
    'PST_EG[P][g7]': 103,
    'PST_EG[P][h7]': 87,
    'PST_EG[P][a8]': 0,
    'PST_EG[P][b8]': 0,
    'PST_EG[P][c8]': 0,
    'PST_EG[P][d8]': 0,
    'PST_EG[P][e8]': 0,
    'PST_EG[P][f8]': 0,
    'PST_EG[P][g8]': 0,
    'PST_EG[P][h8]': 0,
    'PST_EG[N][a1]': -16,
    'PST_EG[N][b1]': -7,
    'PST_EG[N][c1]': 0,
    'PST_EG[N][d1]': 3,
    'PST_EG[N][e1]': 3,
    'PST_EG[N][f1]': 0,
    'PST_EG[N][g1]': -7,
    'PST_EG[N][h1]': -16,
    'PST_EG[N][a2]': -23,
    'PST_EG[N][b2]': 0,
    'PST_EG[N][c2]': 8,
    'PST_EG[N][d2]': 0,
    'PST_EG[N][e2]': 0,
    'PST_EG[N][f2]': 8,
    'PST_EG[N][g2]': 0,
    'PST_EG[N][h2]': -23,
    'PST_EG[N][a3]': -15,
    'PST_EG[N][b3]': -8,
    'PST_EG[N][c3]': 0,
    'PST_EG[N][d3]': 21,
    'PST_EG[N][e3]': 21,
    'PST_EG[N][f3]': 0,
    'PST_EG[N][g3]': -8,
    'PST_EG[N][h3]': -15,
    'PST_EG[N][a4]': -4,
    'PST_EG[N][b4]': 16,
    'PST_EG[N][c4]': 13,
    'PST_EG[N][d4]': 31,
    'PST_EG[N][e4]': 31,
    'PST_EG[N][f4]': 13,
    'PST_EG[N][g4]': 16,
    'PST_EG[N][h4]': -4,
    'PST_EG[N][a5]': -8,
    'PST_EG[N][b5]': 17,
    'PST_EG[N][c5]': 8,
    'PST_EG[N][d5]': 21,
    'PST_EG[N][e5]': 21,
    'PST_EG[N][f5]': 8,
    'PST_EG[N][g5]': 17,
    'PST_EG[N][h5]': -8,
    'PST_EG[N][a6]': 0,
    'PST_EG[N][b6]': 7,
    'PST_EG[N][c6]': 0,
    'PST_EG[N][d6]': 24,
    'PST_EG[N][e6]': 24,
    'PST_EG[N][f6]': 0,
    'PST_EG[N][g6]': 7,
    'PST_EG[N][h6]': 0,
    'PST_EG[N][a7]': -23,
    'PST_EG[N][b7]': -14,
    'PST_EG[N][c7]': -4,
    'PST_EG[N][d7]': 0,
    'PST_EG[N][e7]': 0,
    'PST_EG[N][f7]': -4,
    'PST_EG[N][g7]': -14,
    'PST_EG[N][h7]': -23,
    'PST_EG[N][a8]': -31,
    'PST_EG[N][b8]': -15,
    'PST_EG[N][c8]': -15,
    'PST_EG[N][d8]': -8,
    'PST_EG[N][e8]': -8,
    'PST_EG[N][f8]': -15,
    'PST_EG[N][g8]': -15,
    'PST_EG[N][h8]': -31,
    'PST_EG[B][a1]': -16,
    'PST_EG[B][b1]': -8,
    'PST_EG[B][c1]': 7,
    'PST_EG[B][d1]': 9,
    'PST_EG[B][e1]': 9,
    'PST_EG[B][f1]': 7,
    'PST_EG[B][g1]': -8,
    'PST_EG[B][h1]': -16,
    'PST_EG[B][a2]': -13,
    'PST_EG[B][b2]': -11,
    'PST_EG[B][c2]': 5,
    'PST_EG[B][d2]': 11,
    'PST_EG[B][e2]': 11,
    'PST_EG[B][f2]': 5,
    'PST_EG[B][g2]': -11,
    'PST_EG[B][h2]': -13,
    'PST_EG[B][a3]': 6,
    'PST_EG[B][b3]': 9,
    'PST_EG[B][c3]': 9,
    'PST_EG[B][d3]': -1,
    'PST_EG[B][e3]': -1,
    'PST_EG[B][f3]': 9,
    'PST_EG[B][g3]': 9,
    'PST_EG[B][h3]': 6,
    'PST_EG[B][a4]': 9,
    'PST_EG[B][b4]': 12,
    'PST_EG[B][c4]': 15,
    'PST_EG[B][d4]': 9,
    'PST_EG[B][e4]': 9,
    'PST_EG[B][f4]': 15,
    'PST_EG[B][g4]': 12,
    'PST_EG[B][h4]': 9,
    'PST_EG[B][a5]': 5,
    'PST_EG[B][b5]': 9,
    'PST_EG[B][c5]': 13,
    'PST_EG[B][d5]': 13,
    'PST_EG[B][e5]': 13,
    'PST_EG[B][f5]': 13,
    'PST_EG[B][g5]': 9,
    'PST_EG[B][h5]': 5,
    'PST_EG[B][a6]': 6,
    'PST_EG[B][b6]': 9,
    'PST_EG[B][c6]': 7,
    'PST_EG[B][d6]': 9,
    'PST_EG[B][e6]': 9,
    'PST_EG[B][f6]': 7,
    'PST_EG[B][g6]': 9,
    'PST_EG[B][h6]': 6,
    'PST_EG[B][a7]': 2,
    'PST_EG[B][b7]': -2,
    'PST_EG[B][c7]': 4,
    'PST_EG[B][d7]': -3,
    'PST_EG[B][e7]': -3,
    'PST_EG[B][f7]': 4,
    'PST_EG[B][g7]': -2,
    'PST_EG[B][h7]': 2,
    'PST_EG[B][a8]': -1,
    'PST_EG[B][b8]': 3,
    'PST_EG[B][c8]': -4,
    'PST_EG[B][d8]': 8,
    'PST_EG[B][e8]': 8,
    'PST_EG[B][f8]': -4,
    'PST_EG[B][g8]': 3,
    'PST_EG[B][h8]': -1,
    'PST_EG[R][a1]': -8,
    'PST_EG[R][b1]': -8,
    'PST_EG[R][c1]': -8,
    'PST_EG[R][d1]': 8,
    'PST_EG[R][e1]': -2,
    'PST_EG[R][f1]': 6,
    'PST_EG[R][g1]': -5,
    'PST_EG[R][h1]': -8,
    'PST_EG[R][a2]': -8,
    'PST_EG[R][b2]': 1,
    'PST_EG[R][c2]': 7,
    'PST_EG[R][d2]': -8,
    'PST_EG[R][e2]': 5,
    'PST_EG[R][f2]': 8,
    'PST_EG[R][g2]': -6,
    'PST_EG[R][h2]': 1,
    'PST_EG[R][a3]': -8,
    'PST_EG[R][b3]': 8,
    'PST_EG[R][c3]': -2,
    'PST_EG[R][d3]': 6,
    'PST_EG[R][e3]': -8,
    'PST_EG[R][f3]': 3,
    'PST_EG[R][g3]': 8,
    'PST_EG[R][h3]': 2,
    'PST_EG[R][a4]': 8,
    'PST_EG[R][b4]': -8,
    'PST_EG[R][c4]': 8,
    'PST_EG[R][d4]': -8,
    'PST_EG[R][e4]': 5,
    'PST_EG[R][f4]': 0,
    'PST_EG[R][g4]': -6,
    'PST_EG[R][h4]': 8,
    'PST_EG[R][a5]': 8,
    'PST_EG[R][b5]': 8,
    'PST_EG[R][c5]': 8,
    'PST_EG[R][d5]': 5,
    'PST_EG[R][e5]': 5,
    'PST_EG[R][f5]': 8,
    'PST_EG[R][g5]': 8,
    'PST_EG[R][h5]': 8,
    'PST_EG[R][a6]': 5,
    'PST_EG[R][b6]': 8,
    'PST_EG[R][c6]': 8,
    'PST_EG[R][d6]': -5,
    'PST_EG[R][e6]': 6,
    'PST_EG[R][f6]': 8,
    'PST_EG[R][g6]': 8,
    'PST_EG[R][h6]': 7,
    'PST_EG[R][a7]': 17,
    'PST_EG[R][b7]': 12,
    'PST_EG[R][c7]': 2,
    'PST_EG[R][d7]': 2,
    'PST_EG[R][e7]': 11,
    'PST_EG[R][f7]': 8,
    'PST_EG[R][g7]': 7,
    'PST_EG[R][h7]': 7,
    'PST_EG[R][a8]': 8,
    'PST_EG[R][b8]': 8,
    'PST_EG[R][c8]': -5,
    'PST_EG[R][d8]': 7,
    'PST_EG[R][e8]': 7,
    'PST_EG[R][f8]': -5,
    'PST_EG[R][g8]': 5,
    'PST_EG[R][h8]': 7,
    'PST_EG[Q][a1]': -19,
    'PST_EG[Q][b1]': -14,
    'PST_EG[Q][c1]': -6,
    'PST_EG[Q][d1]': 0,
    'PST_EG[Q][e1]': 0,
    'PST_EG[Q][f1]': -6,
    'PST_EG[Q][g1]': -14,
    'PST_EG[Q][h1]': -19,
    'PST_EG[Q][a2]': -1,
    'PST_EG[Q][b2]': -1,
    'PST_EG[Q][c2]': -2,
    'PST_EG[Q][d2]': -4,
    'PST_EG[Q][e2]': -4,
    'PST_EG[Q][f2]': -2,
    'PST_EG[Q][g2]': -1,
    'PST_EG[Q][h2]': -1,
    'PST_EG[Q][a3]': -12,
    'PST_EG[Q][b3]': 8,
    'PST_EG[Q][c3]': 10,
    'PST_EG[Q][d3]': 16,
    'PST_EG[Q][e3]': 16,
    'PST_EG[Q][f3]': 10,
    'PST_EG[Q][g3]': 8,
    'PST_EG[Q][h3]': -12,
    'PST_EG[Q][a4]': 8,
    'PST_EG[Q][b4]': 12,
    'PST_EG[Q][c4]': 16,
    'PST_EG[Q][d4]': 17,
    'PST_EG[Q][e4]': 17,
    'PST_EG[Q][f4]': 16,
    'PST_EG[Q][g4]': 12,
    'PST_EG[Q][h4]': 8,
    'PST_EG[Q][a5]': -8,
    'PST_EG[Q][b5]': 11,
    'PST_EG[Q][c5]': 15,
    'PST_EG[Q][d5]': 15,
    'PST_EG[Q][e5]': 15,
    'PST_EG[Q][f5]': 15,
    'PST_EG[Q][g5]': 11,
    'PST_EG[Q][h5]': -8,
    'PST_EG[Q][a6]': 4,
    'PST_EG[Q][b6]': 8,
    'PST_EG[Q][c6]': 11,
    'PST_EG[Q][d6]': 16,
    'PST_EG[Q][e6]': 16,
    'PST_EG[Q][f6]': 11,
    'PST_EG[Q][g6]': 8,
    'PST_EG[Q][h6]': 4,
    'PST_EG[Q][a7]': -15,
    'PST_EG[Q][b7]': 4,
    'PST_EG[Q][c7]': 5,
    'PST_EG[Q][d7]': 12,
    'PST_EG[Q][e7]': 12,
    'PST_EG[Q][f7]': 5,
    'PST_EG[Q][g7]': 4,
    'PST_EG[Q][h7]': -15,
    'PST_EG[Q][a8]': -4,
    'PST_EG[Q][b8]': -1,
    'PST_EG[Q][c8]': 4,
    'PST_EG[Q][d8]': 7,
    'PST_EG[Q][e8]': 7,
    'PST_EG[Q][f8]': 4,
    'PST_EG[Q][g8]': -1,
    'PST_EG[Q][h8]': -4,
    'PST_EG[K][a1]': -35,
    'PST_EG[K][b1]': -27,
    'PST_EG[K][c1]': -18,
    'PST_EG[K][d1]': -7,
    'PST_EG[K][e1]': -8,
    'PST_EG[K][f1]': -11,
    'PST_EG[K][g1]': -13,
    'PST_EG[K][h1]': -38,
    'PST_EG[K][a2]': -14,
    'PST_EG[K][b2]': -2,
    'PST_EG[K][c2]': 8,
    'PST_EG[K][d2]': 9,
    'PST_EG[K][e2]': 2,
    'PST_EG[K][f2]': -3,
    'PST_EG[K][g2]': -2,
    'PST_EG[K][h2]': -12,
    'PST_EG[K][a3]': -11,
    'PST_EG[K][b3]': -7,
    'PST_EG[K][c3]': 10,
    'PST_EG[K][d3]': 11,
    'PST_EG[K][e3]': 11,
    'PST_EG[K][f3]': 18,
    'PST_EG[K][g3]': 8,
    'PST_EG[K][h3]': -17,
    'PST_EG[K][a4]': 2,
    'PST_EG[K][b4]': 17,
    'PST_EG[K][c4]': 21,
    'PST_EG[K][d4]': 22,
    'PST_EG[K][e4]': 21,
    'PST_EG[K][f4]': 26,
    'PST_EG[K][g4]': 18,
    'PST_EG[K][h4]': -1,
    'PST_EG[K][a5]': 8,
    'PST_EG[K][b5]': 18,
    'PST_EG[K][c5]': 27,
    'PST_EG[K][d5]': 28,
    'PST_EG[K][e5]': 21,
    'PST_EG[K][f5]': 28,
    'PST_EG[K][g5]': 18,
    'PST_EG[K][h5]': 7,
    'PST_EG[K][a6]': -2,
    'PST_EG[K][b6]': 8,
    'PST_EG[K][c6]': 18,
    'PST_EG[K][d6]': 28,
    'PST_EG[K][e6]': 13,
    'PST_EG[K][f6]': 18,
    'PST_EG[K][g6]': 9,
    'PST_EG[K][h6]': -2,
    'PST_EG[K][a7]': -14,
    'PST_EG[K][b7]': -5,
    'PST_EG[K][c7]': -2,
    'PST_EG[K][d7]': 15,
    'PST_EG[K][e7]': 15,
    'PST_EG[K][f7]': 5,
    'PST_EG[K][g7]': -2,
    'PST_EG[K][h7]': -13,
    'PST_EG[K][a8]': -33,
    'PST_EG[K][b8]': -15,
    'PST_EG[K][c8]': -15,
    'PST_EG[K][d8]': 6,
    'PST_EG[K][e8]': -6,
    'PST_EG[K][f8]': -3,
    'PST_EG[K][g8]': -15,
    'PST_EG[K][h8]': -26,
    'MOB_EG[N]': -1,
    'MOB_EG[B]': 8,
    'MOB_EG[R]': 5,
    'MOB_EG[Q]': 8,
    'DOUBLED_EG': -22,
    'ISOLATED_EG': -8,
    'BISHOP_PAIR_EG': 57,
    'ROOK_OPEN_EG': 8,
    'ROOK_SEMI_EG': 15,
    'PASSED_EG[1]': 1,
    'PASSED_EG[2]': 11,
    'PASSED_EG[3]': 29,
    'PASSED_EG[4]': 52,
    'PASSED_EG[5]': 91,
    'PASSED_EG[6]': 122,
    'TEMPO': 5,
}

# Percent scales on whole evaluation terms (A1 D1-066), for SPSA #2: 100 = the weights above unchanged.
# TEMPO (the side-to-move bonus) is also a tunable module constant, set from the weights at import.
EVAL_SCALE_MOB = 100       # piece mobility (A5)
EVAL_SCALE_KING = 100      # king attack: pieces hitting the zone around the enemy king (A5)
EVAL_SCALE_PAWNS = 100     # doubled and isolated pawns (A4)
EVAL_SCALE_PASSED = 100    # passed pawns (A4)
EVAL_SCALE_SHELTER = 100   # pawn shelter in front of the king (A6)


# ===== EVALUATION =====

PAWN_HASH = {}


def _build_eval_tables():
    """Fold material into the PSTs and bind phase weights outside the hot loop."""
    global MG_W, EG_W, MG_B, EG_B, TEMPO, _DOUBLED, _ISOLATED, _BISHOP_PAIR
    global _ROOK_OPEN, _ROOK_SEMI, _PASSED_MG, _PASSED_EG, _MOB_MG, _MOB_EG
    global _SHELTER_PAWN, _SHELTER_OPEN, _CASTLE_RIGHTS, _UNDEVELOPED

    def table(phase):
        rows = [None]
        for symbol in _SYMBOLS[1:]:
            material = W.get(f"MAT_{phase}[{symbol}]", 0)
            rows.append(tuple(material + W[f"PST_{phase}[{symbol}][{sq}]"] for sq in chess.SQUARE_NAMES))
        return tuple(rows)

    MG_W, EG_W = table("MG"), table("EG")
    MG_B = (None,) + tuple(tuple(row[sq ^ 56] for sq in chess.SQUARES) for row in MG_W[1:])
    EG_B = (None,) + tuple(tuple(row[sq ^ 56] for sq in chess.SQUARES) for row in EG_W[1:])
    _DOUBLED, _ISOLATED, _BISHOP_PAIR, _ROOK_OPEN, _ROOK_SEMI = (
        (W[f"{name}_MG"], W[f"{name}_EG"])
        for name in ("DOUBLED", "ISOLATED", "BISHOP_PAIR", "ROOK_OPEN", "ROOK_SEMI")
    )
    _PASSED_MG = (0,) + tuple(W[f"PASSED_MG[{r}]"] for r in range(1, 7)) + (0,)
    _PASSED_EG = (0,) + tuple(W[f"PASSED_EG[{r}]"] for r in range(1, 7)) + (0,)
    _MOB_MG = (0, 0) + tuple(W[f"MOB_MG[{symbol}]"] for symbol in "NBRQ")
    _MOB_EG = (0, 0) + tuple(W[f"MOB_EG[{symbol}]"] for symbol in "NBRQ")
    _SHELTER_PAWN, _SHELTER_OPEN = W["SHELTER_PAWN_MG"], W["SHELTER_OPEN_MG"]
    _CASTLE_RIGHTS, _UNDEVELOPED, TEMPO = W["CASTLE_RIGHTS_MG"], W["UNDEVELOPED_MG"], W["TEMPO"]
    PAWN_HASH.clear()


_build_eval_tables()


def _nfill(bits):
    bits |= bits << 8
    bits |= bits << 16
    return (bits | bits << 32) & _FULL


def _sfill(bits):
    bits |= bits >> 8
    bits |= bits >> 16
    return bits | bits >> 32


def _adjacent(bits):
    return ((bits & ~_FILE_H) << 1) | ((bits & ~_FILE_A) >> 1)


def _pawn_terms(wp, bp):
    """Cache structure scores and rook file masks under the two pawn bitboards."""
    key = (wp, bp)
    saved = PAWN_HASH.get(key)
    if saved is not None:
        return saved

    wf, bf = _sfill(_nfill(wp)), _sfill(_nfill(bp))
    wfront, bfront = _nfill(wp << 8), _sfill(bp >> 8)
    doubled = (wp & wfront).bit_count() - (bp & bfront).bit_count()
    isolated = (wp & ~_adjacent(wf)).bit_count() - (bp & ~_adjacent(bf)).bit_count()
    mg = doubled * _DOUBLED[0] + isolated * _ISOLATED[0]
    eg = doubled * _DOUBLED[1] + isolated * _ISOLATED[1]
    pmg = peg = 0                                   # passed pawns, kept apart for EVAL_SCALE_PASSED
    for sq in chess.scan_forward(wp & ~(bfront | _adjacent(bfront))):
        rank = sq >> 3
        pmg += _PASSED_MG[rank]
        peg += _PASSED_EG[rank]
    for sq in chess.scan_forward(bp & ~(wfront | _adjacent(wfront))):
        rank = 7 - (sq >> 3)
        pmg -= _PASSED_MG[rank]
        peg -= _PASSED_EG[rank]
    saved = (mg, eg, pmg, peg, ~(wf | bf) & _FULL, bf & ~wf, wf & ~bf)
    if len(PAWN_HASH) > PAWN_HASH_MAX:
        PAWN_HASH.clear()
    PAWN_HASH[key] = saved
    return saved


def _mobility(board, own, enemy_pawn_attacks, enemy_king):
    """Use a separate bit loop per piece type to keep dispatch outside the hot path."""
    occupied = board.occupied
    safe = ~(own | enemy_pawn_attacks)
    zone = 0 if enemy_king is None else _KA[enemy_king] | _SQ[enemy_king]
    attackers = units = 0

    bb = board.knights & own
    knight = -4 * bb.bit_count()
    while bb:
        bit = bb & -bb
        bb ^= bit
        attacks = _NA[bit.bit_length() - 1]
        knight += (attacks & safe).bit_count()
        hits = attacks & zone
        if hits:
            attackers += 1
            units += 2 * hits.bit_count()

    bb = board.bishops & own
    bishop = -6 * bb.bit_count()
    while bb:
        bit = bb & -bb
        bb ^= bit
        sq = bit.bit_length() - 1
        attacks = _DA[sq][_DM[sq] & occupied]
        bishop += (attacks & safe).bit_count()
        hits = attacks & zone
        if hits:
            attackers += 1
            units += 2 * hits.bit_count()

    bb = board.rooks & own
    rook = -6 * bb.bit_count()
    while bb:
        bit = bb & -bb
        bb ^= bit
        sq = bit.bit_length() - 1
        attacks = _RA[sq][_RM[sq] & occupied] | _FA[sq][_FM[sq] & occupied]
        rook += (attacks & safe).bit_count()
        hits = attacks & zone
        if hits:
            attackers += 1
            units += 3 * hits.bit_count()

    bb = board.queens & own
    queen = -12 * bb.bit_count()
    while bb:
        bit = bb & -bb
        bb ^= bit
        sq = bit.bit_length() - 1
        attacks = _DA[sq][_DM[sq] & occupied] | _RA[sq][_RM[sq] & occupied] | _FA[sq][_FM[sq] & occupied]
        queen += (attacks & safe).bit_count()
        hits = attacks & zone
        if hits:
            attackers += 1
            units += 5 * hits.bit_count()

    mg = _MOB_MG[2] * knight + _MOB_MG[3] * bishop + _MOB_MG[4] * rook + _MOB_MG[5] * queen
    eg = _MOB_EG[2] * knight + _MOB_EG[3] * bishop + _MOB_EG[4] * rook + _MOB_EG[5] * queen
    king = min(500, units * units // 4) if attackers >= 2 else 0
    return mg, eg, king


def _shelter_masks(color, sq):
    """Bind the nearby files and two front ranks for kings close to home."""
    rank, file = sq >> 3, sq & 7
    if not (rank <= 1 if color else rank >= 6):
        return ()
    step = 1 if color else -1
    front = chess.BB_RANKS[rank + step] | chess.BB_RANKS[rank + 2 * step]
    return tuple((front & chess.BB_FILES[f], chess.BB_FILES[f])
                 for f in range(max(0, file - 1), min(8, file + 2)))


_SHELTER_MASKS = tuple(tuple(_shelter_masks(color, sq) for sq in chess.SQUARES)
                       for color in (chess.BLACK, chess.WHITE))


def _shelter(color, king, pawns):
    if king is None:
        return 0
    mg = 0
    for front, file in _SHELTER_MASKS[color][king]:
        if pawns & front:
            mg += _SHELTER_PAWN
        elif not pawns & file:
            mg += _SHELTER_OPEN
    return mg


def _can_win(board, own):
    bishops = (board.bishops & own).bit_count()
    return own & (board.pawns | board.rooks | board.queens) or bishops >= 2 or (bishops and board.knights & own)


def _mop_up(strong, lone):
    file, rank = lone & 7, lone >> 3
    edge = max(3 - file, file - 4) + max(3 - rank, rank - 4)
    return 400 + 22 * edge - 14 * chess.square_distance(strong, lone)


def _endgame(board, score, white, black):
    """Suppress unwinnable advantages, encourage mate and fade near a rule draw."""
    clock = board.halfmove_clock
    if clock <= 20 and board.pawns & white and board.pawns & black:
        return score
    wk, bk = board.king(chess.WHITE), board.king(chess.BLACK)
    if score and not _can_win(board, white if score > 0 else black):
        score = 0
    if wk is not None and bk is not None:
        majors = board.rooks | board.queens
        if black == chess.BB_SQUARES[bk] and white & majors:
            score += _mop_up(wk, bk)
        if white == chess.BB_SQUARES[wk] and black & majors:
            score -= _mop_up(bk, wk)
    if clock > 20:
        s = score * (120 - clock)
        score = s // 100 if s >= 0 else -(-s // 100)
    return score


def evaluate(board):
    """Static score in centipawns, from the side to move's point of view.

    Tapered evaluation: a middlegame and an endgame score are summed separately and
    blended by the phase (how much non-pawn material is left: 24 = all, 0 = none)."""
    occ_w = board.occupied_co[chess.WHITE]
    occ_b = board.occupied_co[chess.BLACK]
    mg = eg = 0
    for pt, bb_all in ((1, board.pawns), (2, board.knights), (3, board.bishops),
                       (4, board.rooks), (5, board.queens), (6, board.kings)):
        tm, te = MG_W[pt], EG_W[pt]
        bb = bb_all & occ_w
        while bb:                               # walk the set bits: lowest bit, square, clear it
            lsb = bb & -bb
            sq = lsb.bit_length() - 1
            mg += tm[sq]
            eg += te[sq]
            bb ^= lsb
        tm, te = MG_B[pt], EG_B[pt]
        bb = bb_all & occ_b
        while bb:
            lsb = bb & -bb
            sq = lsb.bit_length() - 1
            mg -= tm[sq]
            eg -= te[sq]
            bb ^= lsb
    if USE_EVAL_A4 or USE_EVAL_A5 or USE_EVAL_A6 or USE_EVAL_A7:
        wp, bp = board.pawns & occ_w, board.pawns & occ_b
        if USE_EVAL_A4 or USE_EVAL_A7:
            pawn_mg, pawn_eg, pass_mg, pass_eg, open_files, semi_w, semi_b = _pawn_terms(wp, bp)
            if USE_EVAL_A4:
                # x * S // 100 is exactly x at S = 100, so the default scales change nothing
                mg += pawn_mg * EVAL_SCALE_PAWNS // 100 + pass_mg * EVAL_SCALE_PASSED // 100
                eg += pawn_eg * EVAL_SCALE_PAWNS // 100 + pass_eg * EVAL_SCALE_PASSED // 100
            if USE_EVAL_A7:
                bishops = board.bishops
                pair = ((bishops & occ_w).bit_count() >= 2) - ((bishops & occ_b).bit_count() >= 2)
                rooks_w, rooks_b = board.rooks & occ_w, board.rooks & occ_b
                open_count = (rooks_w & open_files).bit_count() - (rooks_b & open_files).bit_count()
                semi_count = (rooks_w & semi_w).bit_count() - (rooks_b & semi_b).bit_count()
                minors = board.knights | bishops
                back = ((minors & occ_w & chess.BB_RANK_1).bit_count()
                        - (minors & occ_b & chess.BB_RANK_8).bit_count())
                mg += pair * _BISHOP_PAIR[0] + open_count * _ROOK_OPEN[0] + semi_count * _ROOK_SEMI[0]
                mg += back * _UNDEVELOPED
                eg += pair * _BISHOP_PAIR[1] + open_count * _ROOK_OPEN[1] + semi_count * _ROOK_SEMI[1]
        if USE_EVAL_A5 or USE_EVAL_A6:
            wk, bk = board.king(chess.WHITE), board.king(chess.BLACK)
            if USE_EVAL_A5:
                wa = (((wp & ~_FILE_A) << 7) | ((wp & ~_FILE_H) << 9)) & _FULL
                ba = ((bp & ~_FILE_A) >> 9) | ((bp & ~_FILE_H) >> 7)
                wm, we, wka = _mobility(board, occ_w, ba, bk)
                bm, be, bka = _mobility(board, occ_b, wa, wk)
                mg += (wm - bm) * EVAL_SCALE_MOB // 100 + (wka - bka) * EVAL_SCALE_KING // 100
                eg += (we - be) * EVAL_SCALE_MOB // 100
            if USE_EVAL_A6:
                mg += (_shelter(chess.WHITE, wk, wp) - _shelter(chess.BLACK, bk, bp)) * EVAL_SCALE_SHELTER // 100
                rights = board.castling_rights
                mg += _CASTLE_RIGHTS * ((rights & chess.BB_RANK_1).bit_count()
                                        - (rights & chess.BB_RANK_8).bit_count())

    phase = (board.knights.bit_count() + board.bishops.bit_count()
             + 2 * board.rooks.bit_count() + 4 * board.queens.bit_count())
    if phase > 24:
        phase = 24
    s = mg * phase + eg * (24 - phase)
    score = s // 24 if s >= 0 else -(-s // 24)  # round toward zero so mirrored positions score exactly opposite
    if USE_EVAL_A8:
        score = _endgame(board, score, occ_w, occ_b)
    return (score if board.turn == chess.WHITE else -score) + TEMPO


# ===== SEARCH =====

# What the last search did (depth, nodes, score, seconds, error), for tools/.
# The arena never reads it.
LAST_INFO = {}


class OutOfTime(Exception):
    """Raised inside the search once the hard deadline (or NODE_LIMIT) has passed."""


_clock = time.perf_counter

# Search state. The TT lives for the whole game (module globals persist between moves).
TT = [None] * TT_SIZE        # entries: (key, depth, flag, score, move_enc, gen, static eval or None)
GEN = 0                      # search generation: entries from older searches may be replaced
NODES = 0
HARD = 0.0                   # hard deadline of the running search (perf_counter seconds)
_CAP = 1 << 62               # node cap of the running search (NODE_LIMIT or "never")
KILLERS = [[0, 0] for _ in range(MAX_PLY)]                       # two quiet cutoff moves per ply
HISTORY = [[[0] * 64 for _ in range(64)] for _ in (0, 1)]        # [turn][from][to] quiet-move scores
COUNTER = [[0] * 64 for _ in range(64)]   # [prev from][prev to] -> the quiet move (enc) that refuted it
REP = set()                  # keys of earlier game positions that can still repeat
PATH = []                    # keys of the positions on the current search path (root first)
ROOT_SCORES = {}             # root move -> score in the last finished iteration (draw guard)
TT_EVAL_CHECKED = [0]        # DEBUG_TT_EVAL: how many reused evals were checked
STATIC = [0] * (MAX_PLY + 1)  # static eval of each node on the path ("improving" compares ply - 2)
LMR = []                     # late-move reduction table, built by on_options_changed()
RFP_M = FUT_M = RAZOR_M = ()  # per-depth margins (index = depth), built by on_options_changed()
# Continuation history (p1-11): CONT[(prev piece, prev to) x (piece, to)], flat, +/-16384 like HISTORY.
CONT = [0] * (6 * 64 * 6 * 64)


def on_options_changed():
    """Rebuild everything derived from the UPPERCASE tunables (tools/uci_bot.py calls this)."""
    global LMR, TT_SIZE, TT_MASK, TT, RFP_M, FUT_M, RAZOR_M
    RFP_M = (0, RFP_M1, RFP_M2, RFP_M3, RFP_M4, RFP_M5, RFP_M6)
    FUT_M = (0, FUT_M1, FUT_M2, FUT_M3)
    RAZOR_M = (0, RAZOR_M1, RAZOR_M2)
    # LMR[d][m]: reduce late moves more at higher depth and later in the move list.
    LMR = [[int(LMR_BASE + math.log(d) * math.log(m) / LMR_DIV) if d and m else 0
            for m in range(64)] for d in range(64)]
    if (1 << TT_BITS) != TT_SIZE:
        TT_SIZE = 1 << TT_BITS
        TT_MASK = TT_SIZE - 1
        TT = [None] * TT_SIZE


on_options_changed()


USE_FASTBOARD = False


class _Undo:
    __slots__ = ("piece", "victim", "occupied", "rights", "ep", "clock", "checks", "memo")

    def __init__(self, board, piece, victim):
        self.piece = piece
        self.victim = victim
        self.occupied = board.occupied
        self.rights = board.castling_rights
        self.ep = board.ep_square
        self.clock = board.halfmove_clock
        self.memo = board._memo
        self.checks = board._checks


class FastBoard(chess.Board):
    """Search-only standard board. Rare special moves retain the library undo record."""
    _checks = None
    _memo = None
    _positions = {}
    _names = (None, "pawns", "knights", "bishops", "rooks", "queens", "kings")

    _types = None
    _types_suspended = False

    def __init__(self, *args, **kwargs):
        self._types_suspended = True
        super().__init__(*args, **kwargs)
        self._types_suspended = False

    def piece_type_at(self, square):
        types = self._types
        if types is None:
            if self._types_suspended:
                return super().piece_type_at(square)
            types = [None] * 64
            for pt, name in enumerate(self._names[1:], 1):
                for sq in chess.scan_forward(getattr(self, name)):
                    types[sq] = pt
            self._types = types
        return types[square]

    @classmethod
    def from_board(cls, board):
        copy = board.copy()
        copy.__class__ = cls
        return copy

    def push(self, move):
        src, dst = move.from_square, move.to_square
        a, b = _SQ[src], _SQ[dst]
        us = self.turn
        if not move:
            self._stack.append(_Undo(self, 0, 0))
            self.move_stack.append(move)
            self.ep_square = None
            self.fullmove_number += not us
            self.halfmove_clock += 1
            self.turn = not us
            self._checks = self._memo = None
            return
        if (src == dst or move.promotion or move.drop or self.promoted & (a | b)
                or self.occupied_co[us] & b or self.ep_square == dst
                or (not self.chess960 and self.kings & a)
                or (not self._stack and self.clean_castling_rights() != self.castling_rights)):
            self._types = None
            self._types_suspended = True
            try:
                super().push(move)
            finally:
                self._types_suspended = False
            self._checks = self._memo = None
            return
        pt = self.piece_type_at(src)
        name = self._names[pt]
        capture = bool(self.occupied & b)
        victim = self._names[self.piece_type_at(dst)] if capture else None
        self._stack.append(_Undo(self, pt, self._types[dst] or 0))
        self._types[src], self._types[dst] = None, pt
        self.move_stack.append(move)
        if capture:
            setattr(self, victim, getattr(self, victim) ^ b)
            self.occupied_co[not us] ^= b
        setattr(self, name, getattr(self, name) ^ (a | b))
        self.occupied_co[us] ^= a | b
        self.occupied = self.occupied_co[0] | self.occupied_co[1]
        self.castling_rights &= ~(a | b)
        if pt == chess.KING:
            self.castling_rights &= ~(chess.BB_RANK_1 if us else chess.BB_RANK_8)
        self.ep_square = (src + dst) // 2 if pt == chess.PAWN and abs(dst - src) == 16 else None
        self.halfmove_clock = 0 if capture or pt == chess.PAWN else self.halfmove_clock + 1
        self.fullmove_number += not us
        self.turn = not us
        self._checks = self._memo = None

    def pop(self):
        undo = self._stack[-1]
        if not isinstance(undo, _Undo):
            self._checks = self._memo = None
            self._types = None
            return super().pop()
        self._stack.pop()
        move = self.move_stack.pop()
        if not undo.piece:
            self.fullmove_number -= self.turn
            self.turn = not self.turn
            self.halfmove_clock, self.ep_square = undo.clock, undo.ep
            self._checks, self._memo = undo.checks, undo.memo
            return move
        if self._types is not None:
            self._types[move.from_square] = undo.piece
            self._types[move.to_square] = undo.victim or None
        b = _SQ[move.to_square]
        changed = _SQ[move.from_square] | b
        name = self._names[undo.piece]
        setattr(self, name, getattr(self, name) ^ changed)
        if undo.victim:
            victim = self._names[undo.victim]
            setattr(self, victim, getattr(self, victim) ^ b)
            self.occupied_co[self.turn] |= b
        self.fullmove_number -= self.turn
        self.turn = not self.turn
        self.occupied_co[self.turn] ^= changed
        self.occupied = undo.occupied
        self.castling_rights, self.ep_square = undo.rights, undo.ep
        self.halfmove_clock, self._checks, self._memo = undo.clock, undo.checks, undo.memo
        return move

    def root(self):
        board = self.copy()
        while board.move_stack:
            board.pop()
        return board

    def king(self, color):
        king = self.kings & self.occupied_co[color] & ~self.promoted
        return king.bit_length() - 1 if king else None

    def checkers_mask(self):
        if self._checks is None:
            memo = self._node()
            cached = memo.get("checkers")
            if cached is not None:
                self._checks = cached
                return cached
            king = self.king(self.turn)
            if king is None:
                self._checks = 0
            else:
                self._checks = self.attackers_mask(not self.turn, king)
            memo["checkers"] = self._checks
        return self._checks

    def attackers_mask(self, color, sq, occupied=None):
        side = self.occupied_co[color]
        if not side & ~self.kings:
            return _KA[sq] & side
        memo = self._node()
        key = (color, sq, occupied)
        result = memo.get(key)
        if result is not None:
            return result
        side = self.occupied_co[color]
        occ = self.occupied if occupied is None else occupied
        result = ((_NA[sq] & self.knights) | (_KA[sq] & self.kings)
                  | (chess.BB_PAWN_ATTACKS[not color][sq] & self.pawns)) & side
        diag = (self.bishops | self.queens) & side
        orth = (self.rooks | self.queens) & side
        if diag:
            result |= _DA[sq][_DM[sq] & occ] & diag
        if orth:
            result |= (_RA[sq][_RM[sq] & occ] | _FA[sq][_FM[sq] & occ]) & orth
        memo[key] = result
        return result

    def is_check(self):
        return bool(self.checkers_mask())

    @property
    def legal_moves(self):
        return list(self.generate_legal_moves())

    def _node(self):
        if self._memo is None:
            key = (self.pawns, self.knights, self.bishops, self.rooks, self.queens,
                   self.kings, self.occupied_co[1], self.turn, self.castling_rights,
                   self.ep_square, self.promoted, self.chess960)
            memo = self._positions.get(key)
            if memo is None:
                if len(self._positions) >= 16384:
                    self._positions.clear()
                self._positions[key] = memo = {}
            self._memo = memo
        return self._memo

    # Search treats Move objects as immutable. Pool ordinary moves to avoid
    # allocating them again at every node; promotion choices are infrequent.
    _moves = [[chess.Move(src, dst) for dst in range(64)] for src in range(64)]

    def _pseudo_list(self, from_mask, to_mask, captures, checks=None):
        us = self.turn
        own, enemy = self.occupied_co[us], self.occupied_co[not us]
        occ = self.occupied
        targets = to_mask & (enemy if captures else ~own)
        result = []
        pieces = own & from_mask & ~self.pawns
        while pieces:
            src = pieces.bit_length() - 1
            bit = _SQ[src]
            pieces ^= bit
            row = self._moves[src]
            if self.knights & bit:
                attacks = _NA[src]
            elif self.kings & bit:
                attacks = _KA[src]
            else:
                attacks = 0
                if not self.rooks & bit:
                    attacks = _DA[src][_DM[src] & occ]
                if not self.bishops & bit:
                    attacks |= _FA[src][_FM[src] & occ] | _RA[src][_RM[src] & occ]
            dests = attacks & targets
            if checks is not None and not checks[2] & bit:
                dests &= checks[1][self.piece_type_at(src)]
            while dests:
                dst = dests.bit_length() - 1
                dests ^= _SQ[dst]
                result.append(row[dst])
        if not captures and self.castling_rights & own and self.kings & own & from_mask:
            result.extend(self.generate_castling_moves(from_mask, to_mask))
        pawns = self.pawns & own & from_mask
        enemy_targets = enemy & to_mask
        # Only scan pawns that have a capture.
        origins = pawns & (((enemy_targets & ~_FILE_A) >> 9 | (enemy_targets & ~_FILE_H) >> 7)
                           if us else ((enemy_targets & ~_FILE_A) << 7 | (enemy_targets & ~_FILE_H) << 9))
        while origins:
            src = origins.bit_length() - 1
            origins ^= _SQ[src]
            dests = chess.BB_PAWN_ATTACKS[us][src] & enemy_targets
            while dests:
                dst = dests.bit_length() - 1
                dests ^= _SQ[dst]
                if 8 <= dst < 56:
                    result.append(self._moves[src][dst])
                else:
                    result.extend(chess.Move(src, dst, pt) for pt in (5, 4, 3, 2))
        if not captures:
            step = 8 if us else -8
            single = ((pawns << 8) if us else (pawns >> 8)) & ~occ & chess.BB_ALL
            double = ((single << 8 & chess.BB_RANK_4) if us else (single >> 8 & chess.BB_RANK_5)) & ~occ
            if checks is not None:
                direct = checks[1][chess.PAWN]
                discovered = pawns & checks[2]
                one = discovered << 8 if us else discovered >> 8
                two = one << 8 if us else one >> 8
                single &= direct | one
                double &= direct | two
            for dests, offset in ((single & to_mask, step), (double & to_mask, 2 * step)):
                while dests:
                    dst = dests.bit_length() - 1
                    dests ^= _SQ[dst]
                    src = dst - offset
                    if 8 <= dst < 56:
                        result.append(self._moves[src][dst])
                    else:
                        result.extend(chess.Move(src, dst, pt) for pt in (5, 4, 3, 2))
        if self.ep_square is not None:
            result.extend(self.generate_pseudo_legal_ep(from_mask, to_mask))
        return result

    def quiet_checks(self):
        if not self.occupied_co[self.turn] & ~self.kings:
            return ()
        memo = self._node()
        key = "quiet checks"
        saved = memo.get(key)
        if saved is not None:
            return saved
        info = check_info(self)
        moves = self._pseudo_list(self.occupied_co[self.turn], ~self.occupied, False, info)
        if moves:
            king = self.king(self.turn)
            pins = self._slider_blockers(king)
            moves = [m for m in moves if not m.promotion and not self.is_en_passant(m)
                     and self._is_safe(king, pins, m) and gives_check(self, m, info)]
        memo[key] = moves
        return moves

    def generate_pseudo_legal_captures(self, from_mask=chess.BB_ALL, to_mask=chess.BB_ALL):
        # All interior positions are reached by legal moves (or a legal
        # null-move probe), so the opposing king is never a capture target.
        if not self.occupied_co[not self.turn] & ~self.kings:
            return iter(())
        memo = self._node()
        key = "captures" if from_mask == to_mask == chess.BB_ALL else ("captures", from_mask, to_mask)
        moves = memo.get(key)
        if moves is None:
            memo[key] = moves = self._pseudo_list(from_mask, to_mask, True)
        return iter(moves)

    def generate_legal_moves(self, from_mask=chess.BB_ALL, to_mask=chess.BB_ALL):
        memo = self._node()
        key = "legal" if from_mask == to_mask == chess.BB_ALL else ("legal", from_mask, to_mask)
        moves = memo.get(key)
        if moves is None:
            memo[key] = moves = self._legal_list(from_mask, to_mask)
        return iter(moves)

    def _king_only_moves(self, king, from_mask, to_mask):
        """A lone king can only step. Compute enemy coverage once for all its targets."""
        if not from_mask & _SQ[king]:
            return []
        us = self.turn
        enemy = self.occupied_co[not us]
        targets = _KA[king] & to_mask
        occ = self.occupied ^ _SQ[king]
        enemy_king = self.king(not us)
        if enemy_king is not None:
            targets &= ~_KA[enemy_king]
        pawns = enemy & self.pawns
        if pawns:
            attacks = (((pawns & ~_FILE_A) >> 9 | (pawns & ~_FILE_H) >> 7) if us else
                       ((pawns & ~_FILE_A) << 7 | (pawns & ~_FILE_H) << 9))
            targets &= ~attacks
        others = enemy & ~(self.kings | self.pawns)
        while others and targets:
            sq = others.bit_length() - 1
            bit = _SQ[sq]
            others ^= bit
            if self.knights & bit:
                targets &= ~_NA[sq]
            else:
                if not self.rooks & bit:
                    targets &= ~_DA[sq][_DM[sq] & occ]
                if not self.bishops & bit:
                    targets &= ~(_RA[sq][_RM[sq] & occ] | _FA[sq][_FM[sq] & occ])
        row = self._moves[king]
        return [row[sq] for sq in chess.scan_reversed(targets)]

    def _legal_list(self, from_mask, to_mask):
        king = self.king(self.turn)
        if king is None:
            return list(self.generate_pseudo_legal_moves(from_mask, to_mask))
        if self.occupied_co[self.turn] == _SQ[king]:
            return self._king_only_moves(king, from_mask, to_mask)
        checkers = self.checkers_mask()
        blockers = self._slider_blockers(king)
        moves = (self._generate_evasions(king, checkers, from_mask, to_mask) if checkers
                 else self._pseudo_list(from_mask, to_mask, False))
        danger = blockers | _SQ[king]
        ep = self.ep_square
        return [m for m in moves if (not danger & _SQ[m.from_square] and m.to_square != ep)
                or self._is_safe(king, blockers, m)]

    def is_legal(self, move):
        # TT hits often revisit a node whose legal list was generated already.
        memo = self._node()
        key = "legal"
        moves = memo.get(key)
        return move in moves if moves is not None else super().is_legal(move)

    def is_en_passant(self, move):
        return self.ep_square == move.to_square and super().is_en_passant(move)

    def _slider_blockers(self, king):
        memo = self._node()
        cached = memo.get(("pins", king))
        if cached is not None:
            return cached
        own = self.occupied_co[self.turn]
        enemy = self.occupied_co[not self.turn]
        if own == _SQ[king]:
            return 0
        snipers = ((_DA[king][0] & (self.bishops | self.queens))
                   | ((_RA[king][0] | _FA[king][0]) & (self.rooks | self.queens))) & enemy
        pins = 0
        while snipers:
            sq = snipers.bit_length() - 1
            snipers ^= _SQ[sq]
            between = chess.between(king, sq) & self.occupied
            if between & own and not between & (between - 1):
                pins |= between
        memo[("pins", king)] = pins
        return pins

    def _is_safe(self, king, pins, move):
        src, dst = move.from_square, move.to_square
        if src == king:
            if self.occupied_co[self.turn] & _SQ[dst] or (not self.chess960 and self.is_castling(move)):
                return True
            return not self.attackers_mask(not self.turn, dst)
        if dst == self.ep_square and self.is_en_passant(move):
            return super()._is_safe(king, pins, move)
        return not pins & _SQ[src] or bool(chess.BB_RAYS[src][dst] & _SQ[king])

    def is_capture(self, move):
        return bool(self.occupied_co[not self.turn] & _SQ[move.to_square]
                    or (move.to_square == self.ep_square and self.is_en_passant(move)))

    def gives_check(self, move):
        src, dst = move.from_square, move.to_square
        if (move.promotion or not move or self.king(not self.turn) is None
                or (self.kings & _SQ[src] and self.is_castling(move))
                or (self.ep_square == dst and self.pawns & _SQ[src])):
            return super().gives_check(move)
        return self._direct_check(move, check_info(self))

    def _direct_check(self, move, info):
        king, checks, blockers = info
        src, dst = move.from_square, move.to_square
        pt = self.piece_type_at(src)
        return bool(checks[pt] & _SQ[dst] or
                    (blockers & _SQ[src] and not chess.BB_RAYS[king][src] & _SQ[dst]))



def _key_std(b):
    """Position key for standard boards: the same fields as python-chess's
    _transposition_key(), but "no en passant" is 64 instead of None, because on Python 3.11
    hash(None) depends on the memory address and would make bench node counts vary by run.
    Python hashes an int modulo 2^61 - 1, so bits 61-63 of a bitboard (f8, g8, h8) would hash
    like bits 0-2 (a1, b1, c1): a rook on h8 and one on c1 gave the same key. The top three
    bits of every bitboard therefore go in as one extra number (black's pieces are implied)."""
    p, n, bi, r, q, k, w = b.pawns, b.knights, b.bishops, b.rooks, b.queens, b.kings, b.occupied_co[chess.WHITE]
    top = (p >> 61 | (n >> 61) << 3 | (bi >> 61) << 6 | (r >> 61) << 9 | (q >> 61) << 12
           | (k >> 61) << 15 | (w >> 61) << 18)
    return hash((p, n, bi, r, q, k, w, top, b.turn,
                 b.clean_castling_rights(), b.ep_square if b.has_legal_en_passant() else 64))


def _key_fast(board):
    memo = board._node()
    key = memo.get("repetition key")
    if key is None:
        memo["repetition key"] = key = _key_std(board)
    return key


def _key_any(b):
    """Position key for rule variants (their _transposition_key adds pockets, checks...)."""
    k = b._transposition_key()          # same 2^61 - 1 fold as in _key_std: add the top bits
    top = 0
    for x in k:
        if isinstance(x, int):
            top = top << 3 | x >> 61
    return hash((k, top))


KEY = _key_std               # set per search: _key_std on a plain chess.Board, else _key_any
STANDARD = True              # set per search: the board plays standard (Chess960) rules


def enc(m):
    """A move as one int (TT and killers store ints, never Move objects: no GC pressure)."""
    return m.from_square | m.to_square << 6 | (m.promotion or 0) << 12 | (m.drop or 0) << 15


def dec(x):
    """Inverse of enc(). A decoded move is only played after board.is_legal() says yes."""
    return chess.Move(x & 63, x >> 6 & 63, (x >> 12 & 7) or None, (x >> 15 & 7) or None)


def to_tt(s, ply):
    """Mate scores are stored relative to the node (not the root) so they stay valid elsewhere."""
    return s + ply if s >= MATE_BOUND else s - ply if s <= -MATE_BOUND else s


def from_tt(s, ply):
    return s - ply if s >= MATE_BOUND else s + ply if s <= -MATE_BOUND else s


def draw_score(ply):
    """Contempt: a draw is slightly bad for the side to move at the root (even plies) and
    slightly good for the opponent, so we avoid draws when roughly level."""
    return -CONTEMPT if ply % 2 == 0 else CONTEMPT


def terminal_score(board, ply):
    """Score of a position with no legal moves, under whatever rules this board has.

    Asks python-chess for the outcome instead of assuming "mated if in check,
    else stalemate": in antichess running out of moves wins, and in atomic or
    king of the hill the loser has no moves without being in check."""
    outcome = board.outcome()
    if outcome is None or outcome.winner is None:
        return draw_score(ply)
    return MATE - ply if outcome.winner == board.turn else ply - MATE


def _insufficient(board):
    """Insufficient material. In standard chess it is impossible while any pawn, rook or
    queen is left, so the (slower) python-chess call is skipped then; variants have their
    own rules and always ask."""
    if STANDARD and (board.pawns | board.rooks | board.queens):
        return False
    return board.is_insufficient_material()


def _hist_add(table, m, bonus):
    """History update with gravity: entries saturate at +/-16384 instead of growing forever."""
    row = table[m.from_square]
    h = row[m.to_square]
    row[m.to_square] = h + bonus - h * abs(bonus) // 16384


def see(board, m):
    """Static exchange evaluation: the material result of the capture sequence on m's target
    square, each side recapturing with its least valuable attacker and free to stop when
    continuing would lose. Sliders hidden behind a capturing piece join in (x-rays), because
    the attackers are recomputed with that piece removed from the occupancy."""
    to = m.to_square
    occ = board.occupied ^ chess.BB_SQUARES[m.from_square]
    if board.is_en_passant(m):
        victim = SEE_VAL[chess.PAWN]
        occ ^= chess.BB_SQUARES[to - 8 if board.turn else to + 8]
    else:
        victim = SEE_VAL[board.piece_type_at(to) or 0]
    gain = [victim + (SEE_VAL[m.promotion] - SEE_VAL[chess.PAWN] if m.promotion else 0)]
    on_square = SEE_VAL[m.promotion or board.piece_type_at(m.from_square)]
    side = not board.turn
    while True:
        att = board.attackers_mask(side, to, occ) & occ
        if not att:
            break
        for pt in range(1, 7):                      # least valuable attacker first
            bb = att & board.pieces_mask(pt, side)
            if bb:
                break
        gain.append(on_square - gain[-1])           # what the recapturing side would gain
        on_square = SEE_VAL[pt]
        occ ^= bb & -bb
        side = not side
    for i in range(len(gain) - 1, 0, -1):           # back up: each side may decline to recapture
        gain[i - 1] = -max(-gain[i - 1], gain[i])
    return gain[0]


def _cont_base(board):
    """Offset of the opponent's last move (piece, destination) in CONT, or -1 (no move, null move)."""
    if not board.move_stack:
        return -1
    prev = board.move_stack[-1]
    if not prev:
        return -1
    pt = board.piece_type_at(prev.to_square)
    return ((pt - 1) * 64 + prev.to_square) * 384 if pt else -1


def _cont_add(base, board, m, bonus):
    """Continuation-history update with the same gravity as _hist_add."""
    i = base + ((m.drop or board.piece_type_at(m.from_square)) - 1) * 64 + m.to_square
    h = CONT[i]
    CONT[i] = h + bonus - h * abs(bonus) // 16384


def check_info(board):
    if type(board) is FastBoard:
        memo = board._node()
        info = memo.get("check geometry")
        if info is None:
            memo["check geometry"] = info = _check_info(board)
        return info
    return _check_info(board)


def _check_info(board):
    """What gives_check() needs about the enemy king, computed once per node: its square, the
    squares each of our piece types would check it from, and our discovered-check blockers
    (our pieces that alone stand between one of our sliders and that king)."""
    us = board.turn
    ksq = board.king(not us)
    occ = board.occupied
    diag = chess.BB_DIAG_ATTACKS[ksq][chess.BB_DIAG_MASKS[ksq] & occ]
    orth = (chess.BB_RANK_ATTACKS[ksq][chess.BB_RANK_MASKS[ksq] & occ]
            | chess.BB_FILE_ATTACKS[ksq][chess.BB_FILE_MASKS[ksq] & occ])
    squares = (0, chess.BB_PAWN_ATTACKS[not us][ksq], chess.BB_KNIGHT_ATTACKS[ksq], diag, orth, diag | orth, 0)
    ours = board.occupied_co[us]
    snipers = ours & (((chess.BB_RANK_ATTACKS[ksq][0] | chess.BB_FILE_ATTACKS[ksq][0]) & (board.rooks | board.queens))
                      | (chess.BB_DIAG_ATTACKS[ksq][0] & (board.bishops | board.queens)))
    blockers = 0
    while snipers:
        b = snipers & -snipers
        snipers ^= b
        between = chess.between(ksq, b.bit_length() - 1) & occ
        if between and not between & (between - 1) and between & ours:   # exactly one piece, ours
            blockers |= between
    return ksq, squares, blockers


def gives_check(board, m, info):
    """board.gives_check(m) without pushing the move (standard rules; m must be legal).
    A move checks if its piece lands on a check square for its type, or if it was a
    discovered-check blocker and leaves the line. Castling, en passant and promotions
    (rare) ask python-chess."""
    if type(board) is FastBoard and not m.promotion and m.to_square != board.ep_square:
        if not board.kings & _SQ[m.from_square] or not board.is_castling(m):
            return board._direct_check(m, info)
    ksq, squares, blockers = info
    frm, to = m.from_square, m.to_square
    pt = board.piece_type_at(frm)
    if m.promotion or (pt == chess.KING and board.is_castling(m)) or (pt == chess.PAWN and to == board.ep_square):
        return board.gives_check(m)
    if squares[pt] & chess.BB_SQUARES[to]:
        return True
    return bool(blockers & chess.BB_SQUARES[frm] and not chess.ray(ksq, frm) & chess.BB_SQUARES[to])


def order_moves(board, moves, ply):
    """Most promising first: captures by MVV-LVA (most valuable victim, least valuable
    attacker), queen promotions, the two killer moves of this ply, the countermove of the
    opponent's last move (USE_CM), then quiets by history."""
    k1, k2 = KILLERS[ply]
    hist = HISTORY[board.turn]
    counter = 0
    if USE_CM and board.move_stack:
        prev = board.move_stack[-1]
        if prev:                       # not after a null move
            counter = COUNTER[prev.from_square][prev.to_square]
    piece_type_at = board.piece_type_at
    cont = _cont_base(board) if USE_CONT_HIST else -1
    threats = USE_THREAT_ORDER and STANDARD
    if threats:
        them = board.occupied_co[not board.turn]
        pawns = board.pawns & them
        minors = pawns | ((board.knights | board.bishops) & them)
        # cheaper[pt]: enemy pieces worth less than a piece of type pt
        cheaper = (0, 0, pawns, pawns, minors, minors | (board.rooks & them), 0)
    is_capture = board.is_capture
    scored = []
    for m in moves:
        if is_capture(m):
            victim = piece_type_at(m.to_square) or chess.PAWN       # empty target: en passant
            attacker = m.drop or piece_type_at(m.from_square)
            s = 10 * SEE_VAL[victim] - SEE_VAL[attacker]
            # Captures that lose material (by SEE) go after all quiet moves.
            if (USE_SEE and STANDARD and SEE_VAL[attacker] > SEE_VAL[victim]
                    and see(board, m) < 0):
                s -= 1_000_000
            else:
                s += 2_000_000
        elif m.promotion == chess.QUEEN:
            s = 1_900_000
        else:
            e = enc(m)
            if e == k1:
                s = 1_000_000
            elif e == k2:
                s = 990_000
            elif e == counter:
                s = 980_000
            else:
                s = hist[m.from_square][m.to_square]
                if cont >= 0 or threats:
                    pt = m.drop or piece_type_at(m.from_square)
                    if cont >= 0:
                        s += CONT[cont + (pt - 1) * 64 + m.to_square]
                    # A quiet move onto a square a cheaper enemy piece attacks usually just loses
                    # the piece: try it after every other quiet move (one bitboard test, no SEE).
                    if threats and cheaper[pt] and board.attackers_mask(not board.turn, m.to_square) & cheaper[pt]:
                        s -= 100_000
        scored.append((s, m))
    scored.sort(key=itemgetter(0), reverse=True)
    return [m for _, m in scored]


def qsearch(board, alpha, beta, ply, qply=0):
    """Quiescence search: only captures and queen promotions, so the static evaluation
    is never taken in the middle of an exchange. In check, every evasion is searched.
    qply counts plies inside quiescence; with USE_QS_CHECKS its first ply also tries quiet
    checking moves, so a short check-then-capture tactic at the horizon isn't missed."""
    global NODES
    NODES += 1
    if NODES >= _CAP or _clock() > HARD:
        raise OutOfTime
    if _insufficient(board):
        return draw_score(ply)
    if not STANDARD and board.is_variant_end():   # e.g. atomic king exploded, king on the hill
        return terminal_score(board, ply)
    if ply >= MAX_PLY - 1:
        return evaluate(board)

    if board.is_check():               # no stand-pat in check: the side to move must escape
        moves = list(board.legal_moves)
        if not moves:
            return terminal_score(board, ply)
        best = -INF
        for m in order_moves(board, moves, ply):
            board.push(m)
            try:
                s = -qsearch(board, -beta, -alpha, ply + 1, qply + 1)
            finally:
                board.pop()
            if s > best:
                best = s
                if s > alpha:
                    alpha = s
                    if alpha >= beta:
                        break
        return best

    # Stand pat: the side to move may decline every capture, so the static score is a floor.
    stand = evaluate(board)
    if stand >= beta:
        return stand
    if stand > alpha:
        alpha = stand
    best = stand

    turn = board.turn
    piece_type_at = board.piece_type_at
    # Pseudo-legal captures: legality is checked below, only for captures that survive pruning.
    moves = list(board.generate_pseudo_legal_captures())
    promo_from = board.pawns & board.occupied_co[turn] & (chess.BB_RANK_7 if turn else chess.BB_RANK_2)
    if promo_from:                     # non-capturing queen promotions also change the material
        for m in board.generate_legal_moves(from_mask=promo_from):
            if m.promotion == chess.QUEEN and not board.is_capture(m):
                moves.append(m)
    if not moves and not (USE_QS_CHECKS and qply == 0 and STANDARD):
        return best

    scored = []
    for m in moves:
        capture = board.is_capture(m)
        victim = SEE_VAL[piece_type_at(m.to_square) or chess.PAWN] if capture else 0
        attacker = SEE_VAL[piece_type_at(m.from_square)]
        s = 10 * victim - attacker + (9000 if m.promotion else 0)
        scored.append((s, victim, attacker, capture, m))
    scored.sort(key=itemgetter(0), reverse=True)

    king = blockers = None
    for _, victim, attacker, capture, m in scored:
        # Delta pruning: even winning this piece (plus a margin) can't reach alpha.
        if not m.promotion and stand + victim + DELTA_MARGIN < alpha:
            continue
        # SEE pruning: a capture that loses material in the exchange is not worth searching.
        if USE_SEE and STANDARD and capture and attacker > victim and see(board, m) < 0:
            continue
        if capture:                    # pseudo-legal: may leave our king in check (not in check here)
            if not STANDARD:
                if not board.is_legal(m):
                    continue
            else:
                if king is None:
                    king = board.king(turn)
                    blockers = board._slider_blockers(king)
                if not board._is_safe(king, blockers, m):
                    continue
        board.push(m)
        try:
            s = -qsearch(board, -beta, -alpha, ply + 1, qply + 1)
        finally:
            board.pop()
        if s >= beta:
            return s
        if s > best:
            best = s
            if s > alpha:
                alpha = s

    # Quiet checks, first quiescence ply only: the reply is searched with every evasion.
    if USE_QS_CHECKS and qply == 0 and STANDARD and stand + QS_CHECK_MARGIN >= alpha:
        if isinstance(board, FastBoard):
            checks = board.quiet_checks()
        else:
            cinfo = check_info(board)
            checks = (m for m in board.generate_legal_moves(board.occupied_co[turn], ~board.occupied)
                      if not m.promotion and not board.is_en_passant(m) and gives_check(board, m, cinfo))
        for m in checks:
            if QS_CHECK_SEE and see(board, m) < 0:
                continue
            board.push(m)
            try:
                s = -qsearch(board, -beta, -alpha, ply + 1, qply + 1)
            finally:
                board.pop()
            if s >= beta:
                return s
            if s > best:
                best = s
                if s > alpha:
                    alpha = s
    return best


def negamax(board, depth, alpha, beta, ply, pv):
    """Fail-soft alpha-beta from the side to move's point of view. pv: this node is on
    the principal variation (no transposition-table cutoffs there)."""
    global NODES
    NODES += 1
    if NODES >= _CAP or _clock() > HARD:
        raise OutOfTime

    # Draws: a position seen earlier in the game (since the last irreversible move) or on
    # the current path counts as a draw by repetition; so do the 50-move rule, the 200-ply
    # game limit and insufficient material.
    key = KEY(board)
    if key in REP or key in PATH:
        return draw_score(ply)
    if board.halfmove_clock >= 100 or board.ply() >= 200:
        # The referee checks checkmate before these limits: a mate on the move that
        # reaches them still wins, so look for "no legal moves" first.
        if not any(board.generate_legal_moves()):
            return terminal_score(board, ply)
        return draw_score(ply)
    if _insufficient(board):
        return draw_score(ply)
    if not STANDARD and board.is_variant_end():   # generic rules mode (BUILD_SPEC 4b)
        return terminal_score(board, ply)

    # Mate distance pruning: no line from here can beat a mate already found closer to the root.
    if ply - MATE > alpha:
        alpha = ply - MATE
    if MATE - ply - 1 < beta:
        beta = MATE - ply - 1
    if alpha >= beta:
        return alpha

    in_check = board.is_check()
    if in_check:
        depth += 1                     # check extension: don't let a check push a threat past the horizon
    if depth <= 0 or ply >= MAX_PLY - 1:
        return qsearch(board, alpha, beta, ply)

    # Transposition table: reuse an earlier search of this position (cutoffs off the PV only).
    slot = key & TT_MASK
    entry = TT[slot]
    tt_move = 0
    if entry is not None and entry[0] == key:
        tt_move = entry[4]
        if not pv and entry[1] >= depth:
            s = from_tt(entry[3], ply)
            flag = entry[2]
            if flag == EXACT or (flag == LOWER and s >= beta) or (flag == UPPER and s <= alpha):
                return s

    # Internal iterative reduction: with no TT move to try first, this node will be searched
    # with poor ordering; a shallower search is cheaper and leaves a TT move for next time.
    if USE_IIR and not pv and not tt_move and depth >= IIR_DEPTH:
        depth -= 1

    # The static eval is kept in the TT entry and reused on a revisit. evaluate() depends on the
    # position alone while the halfmove clock is <= 20 (above that the 50-move fade joins in),
    # so it is stored and reused only then: the reused value is exactly what evaluate() returns.
    clock_ok = board.halfmove_clock <= 20
    if in_check:
        static = -INF
    elif clock_ok and entry is not None and entry[0] == key and entry[6] is not None:
        static = entry[6]
        if DEBUG_TT_EVAL:
            TT_EVAL_CHECKED[0] += 1
            assert static == evaluate(board), (board.fen(), static, evaluate(board))
    else:
        static = evaluate(board)
    STATIC[ply] = static
    # "Improving": our static eval is better than two plies ago, so prune and reduce less.
    improving = not in_check and ply >= 2 and static > STATIC[ply - 2]
    prune_ok = not pv and not in_check and STANDARD

    if prune_ok and abs(beta) < MATE_BOUND:
        # Reverse futility pruning: near the leaves, if the static eval beats beta by a margin
        # that grows with depth, assume the opponent can't recover and cut.
        if USE_RFP and depth <= RFP_DEPTH:
            margin = (RFP_M[depth] if USE_RFP_TABLE else
                      RFP_MARGIN * depth - (RFP_IMPROVING if improving else 0))
            if static - margin >= beta:
                return static
        # Razoring: far below alpha near the leaves, only captures can save us; if quiescence
        # confirms the fail low, trust it.
        if USE_RAZOR and depth <= 2 and static + RAZOR_M[depth] <= alpha:
            s = qsearch(board, alpha, beta, ply)
            if s <= alpha:
                return s
        # Null-move pruning: let the opponent move twice. If a reduced search still fails high,
        # our real move would too, so cut. Skipped right after a null move and with pawns only
        # (zugzwang, where passing would be an advantage, is common there).
        stack = board.move_stack
        if (USE_NMP and depth >= NMP_MIN_DEPTH and static >= beta and stack and stack[-1]
                and (board.knights | board.bishops | board.rooks | board.queens)
                & board.occupied_co[board.turn]):
            r = NMP_BASE + depth // NMP_DIV
            board.push(chess.Move.null())
            PATH.append(key)
            try:
                s = -negamax(board, depth - 1 - r, -beta, -beta + 1, ply + 1, False)
            finally:
                PATH.pop()
                board.pop()
            if s >= beta:
                return beta if s >= MATE_BOUND else s   # don't trust a mate score from a null line

    a0 = alpha
    best = -INF
    best_move = 0
    searched = 0
    quiets = []
    killers = KILLERS[ply]
    is_capture = board.is_capture
    PATH.append(key)
    try:
        # The TT move is tried before the move list is even generated: it often cuts off at once.
        first = None
        if tt_move:
            m = dec(tt_move)
            if board.is_legal(m):
                first = m
        batch = [first] if first is not None else []
        cinfo = None                   # check_info(board), computed when first needed
        generated = False
        cut = False
        while True:
            for m in batch:
                quiet = not m.promotion and not is_capture(m)
                # Late move pruning: near the leaves, after enough quiet moves have failed to
                # raise alpha, the remaining (worse-ordered) quiet moves are skipped.
                # Whether the move gives check is decided before it is played (check_info once per
                # node), so a pruned move costs no push/pop.
                checks = None
                # A checking move is never pruned; the check test runs last, only for a move LMP would prune.
                if (USE_LMP and prune_ok and quiet and best > -MATE_BOUND and depth <= LMP_DEPTH
                        and len(quiets) >= (LMP_BASE + depth * depth if improving
                                            else (LMP_BASE + depth * depth) // 2)):
                    if STANDARD:
                        if cinfo is None:
                            cinfo = check_info(board)
                        checks = gives_check(board, m, cinfo)
                    else:
                        checks = board.gives_check(m)
                    if not checks:
                        continue
                # Futility pruning: a quiet move that doesn't give check can't lift a static
                # eval this far below alpha within the remaining depth.
                if (USE_FUT and prune_ok and quiet and depth <= FUT_DEPTH and best > -MATE_BOUND
                        and static + (FUT_M[depth] if USE_FUT_TABLE else FUT_MARGIN * depth) <= alpha):
                    if cinfo is None:
                        cinfo = check_info(board)
                    checks = gives_check(board, m, cinfo)
                    if not checks:
                        continue
                # Late move reductions: quiet moves late in the ordering are searched less
                # deeply first; a fail high is re-searched at full depth.
                # Conservative (p1-07): quiet moves only, from the 4th move at PV nodes and the
                # 3rd elsewhere, never killers or checking moves, at most one ply below depth
                # LMR_SHALLOW.
                r = 0
                if (USE_LMR and quiet and depth >= LMR_MIN_DEPTH and searched >= (3 if pv else 2)
                        and enc(m) not in killers):
                    if checks is None:
                        if STANDARD:
                            if cinfo is None:
                                cinfo = check_info(board)
                            checks = gives_check(board, m, cinfo)
                        else:
                            checks = board.gives_check(m)
                    if not checks:
                        r = LMR[min(depth, 63)][min(searched, 63)] + (0 if pv else 1) - improving
                        r = max(0, min(r, depth - 2, 1 if depth < LMR_SHALLOW else depth))
                board.push(m)
                try:
                    if searched == 0:
                        s = -negamax(board, depth - 1, -beta, -alpha, ply + 1, pv)
                    elif USE_PVS:
                        # Principal variation search: after the first move, only prove that a
                        # move is no better than alpha (null window); re-search if it is.
                        s = -negamax(board, depth - 1 - r, -alpha - 1, -alpha, ply + 1, False)
                        if s > alpha and r > 0:
                            s = -negamax(board, depth - 1, -alpha - 1, -alpha, ply + 1, False)
                        if pv and alpha < s < beta:
                            s = -negamax(board, depth - 1, -beta, -alpha, ply + 1, True)
                    elif r > 0:
                        s = -negamax(board, depth - 1 - r, -alpha - 1, -alpha, ply + 1, False)
                        if s > alpha:
                            s = -negamax(board, depth - 1, -beta, -alpha, ply + 1, False)
                    else:
                        s = -negamax(board, depth - 1, -beta, -alpha, ply + 1, False)
                finally:
                    board.pop()
                searched += 1
                if s > best:
                    best = s
                    best_move = enc(m)
                    if s > alpha:
                        alpha = s
                        if alpha >= beta:
                            if quiet:
                                # Killers and history remember quiet moves that refuted a position.
                                if best_move != killers[0]:
                                    killers[1] = killers[0]
                                    killers[0] = best_move
                                bonus = depth * depth
                                hist = HISTORY[board.turn]
                                _hist_add(hist, m, bonus)
                                for q in quiets:
                                    _hist_add(hist, q, -bonus)
                                if USE_CONT_HIST:
                                    cb = _cont_base(board)
                                    if cb >= 0:
                                        _cont_add(cb, board, m, bonus)
                                        for q in quiets:
                                            _cont_add(cb, board, q, -bonus)
                                if USE_CM and board.move_stack:
                                    prev = board.move_stack[-1]
                                    if prev:
                                        COUNTER[prev.from_square][prev.to_square] = best_move
                            cut = True
                            break
                if quiet:
                    quiets.append(m)
            if cut or generated:
                break
            generated = True
            batch = [m for m in board.legal_moves if m != first]
            if not batch:
                if searched == 0:
                    return terminal_score(board, ply)
                break
            batch = order_moves(board, batch, ply)
    finally:
        PATH.pop()

    flag = LOWER if best >= beta else EXACT if best > a0 else UPPER
    old = TT[slot]
    # Replace empty slots, the same position, entries from older searches, or shallower ones.
    if old is None or old[0] == key or old[5] != GEN or depth >= old[1]:
        # USE_TT_KEEP: an upper bound's "best" move is only the least bad of moves that all failed
        # low, so a stored move from an earlier search of the same position is kept instead.
        if USE_TT_KEEP and flag == UPPER and old is not None and old[0] == key:
            best_move = old[4]
        TT[slot] = (key, depth, flag, to_tt(best, ply), best_move, GEN,
                    static if clock_ok and not in_check else None)
    return best


def _root(board, root_moves, depth, alpha, beta, result, scores):
    """One iteration over the root moves. A root move whose search finished at this depth
    with a score above every other finished move is adopted at once, so even an iteration
    cut short by the clock can improve the answer. An interrupted move is never adopted."""
    best = -INF
    best_move = None
    for m in root_moves:
        board.push(m)
        try:
            if best_move is None:
                s = -negamax(board, depth - 1, -beta, -alpha, 1, True)
            elif USE_PVS:
                s = -negamax(board, depth - 1, -alpha - 1, -alpha, 1, False)
                if alpha < s < beta:
                    s = -negamax(board, depth - 1, -beta, -alpha, 1, True)
            else:
                s = -negamax(board, depth - 1, -beta, -alpha, 1, False)
        finally:
            board.pop()
        scores[m] = s
        if s > best:
            best, best_move = s, m
        if s > alpha:
            alpha = s
            result["move"], result["score"] = m, s
            if alpha >= beta:
                break
    return best, best_move


def _build_rep(board):
    """REP = keys of the earlier game positions that can still recur: walk back through the
    move history up to the last capture or pawn move (the halfmove clock counts them)."""
    global KEY, STANDARD
    STANDARD = type(board) in (chess.Board, FastBoard)
    KEY = _key_fast if type(board) is FastBoard else _key_std if STANDARD else _key_any
    REP.clear()
    b = board.copy()
    for _ in range(min(b.halfmove_clock, len(b.move_stack))):
        b.pop()
        REP.add(KEY(b))


def _iterate(board, root_moves, result, max_depth):
    """Iterative deepening: search depth 1, 2, 3... Each iteration fills the TT, killers and
    history that make the next one cheaper, and leaves a finished answer behind."""
    key = KEY(board)
    PATH.clear()
    PATH.append(key)
    # Root order: TT move first, then captures (MVV-LVA), then the rest.
    root_moves[:] = order_moves(board, root_moves, 0)
    entry = TT[key & TT_MASK]
    if entry is not None and entry[0] == key and entry[4]:
        m = dec(entry[4])
        if m in root_moves:
            root_moves.remove(m)
            root_moves.insert(0, m)
    ROOT_SCORES.clear()
    prev = None
    for depth in range(1, max_depth + 1):
        scores = {}
        alpha, beta = -INF, INF
        delta = ASP_WINDOW
        # Aspiration windows: expect this iteration's score near the last one and search a
        # narrow window around it (more cutoffs); widen x4 on a miss, full window after 3.
        if USE_ASP and depth >= 4 and prev is not None and abs(prev) < MATE_BOUND:
            alpha, beta = prev - delta, prev + delta
        fails = 0
        while True:
            score, move = _root(board, root_moves, depth, alpha, beta, result, scores)
            if alpha < score < beta:
                break
            fails += 1
            delta *= 4
            if score <= alpha:
                alpha = -INF if fails >= 3 else max(-INF, prev - delta)
            else:
                beta = INF if fails >= 3 else min(INF, prev + delta)
                root_moves.remove(move)    # the move that failed high goes first in the re-search
                root_moves.insert(0, move)
        prev = score
        ROOT_SCORES.clear()
        ROOT_SCORES.update(scores)
        result["move"], result["score"], result["depth"], result["nodes"] = move, score, depth, NODES
        root_moves.remove(move)        # the best move is searched first next time
        root_moves.insert(0, move)
        TT[key & TT_MASK] = (key, depth, EXACT, score, enc(move), GEN, None)


def search(board, root_moves, result, hard_deadline, soft_deadline):
    """Find the best move, keeping result["move"] up to date as you go.

    Contract with get_move(): result["move"] always holds the best legal root move found
    so far, so stopping at any moment still leaves a good answer. Raises OutOfTime once
    time.perf_counter() passes hard_deadline (or NODES reaches NODE_LIMIT). Puts "depth",
    "nodes" and "score" in result for the tools. soft_deadline is unused: time can't be
    banked between moves, so every move searches until the hard deadline."""
    global GEN, NODES, HARD, _CAP
    GEN += 1
    NODES = 0
    HARD = hard_deadline
    _CAP = NODE_LIMIT if NODE_LIMIT is not None else 1 << 62
    for k in KILLERS:
        k[0] = k[1] = 0
    for side in HISTORY:               # age the history: older evidence counts half
        for row in side:
            row[:] = [h // 2 if h >= 0 else -(-h // 2) for h in row]
    _build_rep(board)
    try:
        _iterate(board, root_moves, result, MAX_PLY - 1)
    finally:
        result["nodes"] = NODES


def bench_search(board, depth):
    """Deterministic fixed-depth search for tools/bench.py: fresh tables, no time limit.
    Returns (best_move, score, nodes)."""
    global GEN, NODES, HARD, _CAP
    if USE_FASTBOARD and type(board) is chess.Board:
        board = FastBoard.from_board(board)
    TT[:] = [None] * TT_SIZE
    GEN, NODES, HARD, _CAP = 1, 0, float("inf"), 1 << 62
    for k in KILLERS:
        k[0] = k[1] = 0
    for side in HISTORY:
        for row in side:
            row[:] = [0] * 64
    for row in COUNTER:
        row[:] = [0] * 64
    CONT[:] = [0] * len(CONT)
    _build_rep(board)
    result = {}
    _iterate(board, list(board.legal_moves), result, depth)
    return result["move"], result["score"], NODES


# ===== ENTRY POINT =====

def _draws_at_once(board, m):
    """Does playing m end the game in a draw right away (stalemate, dead position,
    threefold repetition, 50-move rule, 200-ply limit)? A decisive ending comes first: a
    mate on the move that reaches a limit still wins (the referee checks mate first)."""
    b = board.copy()
    b.push(m)
    o = b.outcome()                    # mate, stalemate, insufficient material, variant ends
    if o is not None:
        return o.winner is None
    return b.is_repetition(3) or b.halfmove_clock >= 100 or b.ply() >= 200


def _draw_guard(board, move, score):
    """Root draw guard (BUILD_SPEC 4a): when clearly winning, never throw it away with a move
    that draws at once; take the best other move from the last finished iteration that
    scored within GUARD_LOSS of the best and doesn't draw. (Non-best root scores are fail-soft
    bounds, good enough to rank the alternatives.)"""
    if not _draws_at_once(board, move):
        return move
    for m, s in sorted(ROOT_SCORES.items(), key=itemgetter(1), reverse=True):
        if m != move and s >= score - GUARD_LOSS and not _draws_at_once(board, m):
            return m
    return move


def get_move(board: chess.Board, time_limit: float) -> chess.Move:
    if USE_FASTBOARD and type(board) is chess.Board:
        start = time.perf_counter()
        try:
            move = _choose_move(FastBoard.from_board(board), time_limit)
            if "error" not in LAST_INFO and "fallback" not in LAST_INFO and move in board.legal_moves:
                return move
        except Exception:
            pass
        # The fast answer was rejected. With at least half the time left, search again on the
        # referee's board; otherwise play the best move of the last finished iteration that is
        # legal on the referee's board (a full re-search would only have the margin left).
        left = time_limit - (time.perf_counter() - start)
        legal = list(board.legal_moves)
        move = None
        if left >= time_limit / 2:
            move = _choose_move(board.copy(), left)
        else:
            for m, _ in sorted(ROOT_SCORES.items(), key=itemgetter(1), reverse=True):
                if m in legal:
                    move = m
                    break
        if move not in legal:
            move = legal[0]
        LAST_INFO["fast_fallback"] = True   # set after the re-search (it clears LAST_INFO)
        return move
    return _choose_move(board, time_limit)


def _choose_move(board, time_limit):
    start = time.perf_counter()
    hard_deadline = start + min(HARD_STOP * time_limit, time_limit - HARD_MARGIN)
    soft_deadline = start + SOFT_STOP * time_limit

    root_moves = list(board.legal_moves)
    if not root_moves:                  # never happens: the referee only asks while the game is on
        return chess.Move.null()

    result = {"move": root_moves[0]}    # a legal answer exists from the first microsecond
    sticky = LAST_INFO.get("fast_fallback")
    LAST_INFO.clear()
    if sticky:                          # a FastBoard fallback stays recorded for the whole game
        LAST_INFO["fast_fallback"] = True
    stack_size = len(board.move_stack)
    try:
        if len(root_moves) > 1:
            search(board, root_moves, result, hard_deadline, soft_deadline)
        else:
            # Forced move: spend the time searching the opponent's reply instead, which
            # fills the transposition table for our next move.
            board.push(root_moves[0])
            replies = list(board.legal_moves)
            if replies:
                search(board, replies, {}, hard_deadline, soft_deadline)
    except OutOfTime:
        pass
    except Exception as exc:            # a bug in the search must never cost the game
        LAST_INFO["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        while len(board.move_stack) > stack_size:   # undo whatever the search left pushed
            board.pop()

    move = result.get("move")
    if move in root_moves and len(root_moves) > 1 and result.get("score", 0) >= GUARD_SCORE:
        move = _draw_guard(board, move, result["score"])
    if move not in root_moves:          # null move, stale table move, hash collision...
        move = root_moves[0]
        LAST_INFO["fallback"] = True
    for key in ("depth", "nodes", "score"):
        if key in result:
            LAST_INFO[key] = result[key]
    LAST_INFO["seconds"] = time.perf_counter() - start
    return move


def _warm_up():
    """p1-16: one short search at import time on a fixed middlegame position, so Python's first
    run through the search and evaluation code (and anything built lazily) happens outside a
    timed move. Every table the search touched is then reset to its import-time state, so the
    real game starts exactly as without it (bench node counts don't change)."""
    global GEN
    if WARM_UP <= 0:
        return
    board = chess.Board("r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P4/2PBPN2/PP1N1PPP/R1BQ1RK1 w - - 0 8", chess960=True)
    get_move(board, WARM_UP + HARD_MARGIN)
    TT[:] = [None] * TT_SIZE
    GEN = 0
    for k in KILLERS:
        k[0] = k[1] = 0
    for side in HISTORY:
        for row in side:
            row[:] = [0] * 64
    for row in COUNTER:
        row[:] = [0] * 64
    CONT[:] = [0] * len(CONT)
    STATIC[:] = [0] * len(STATIC)
    ROOT_SCORES.clear()
    LAST_INFO.clear()


_warm_up()
