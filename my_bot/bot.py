"""
YSL TWIZZY: Chessbot League 2026 bot.

STATUS: Phase 1 core engine (BUILD_SPEC.md): iterative deepening alpha-beta with
quiescence, transposition table, move ordering, repetition/draw handling, and a
tapered material + piece-square evaluation. Pruning (Phase 2) and the richer
evaluation (Phase 3) come next.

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

File layout (docs/PLAN.md): CONSTANTS: SEARCH (B1), CONSTANTS: EVAL (B2),
EVALUATION (B2), SEARCH (B1), ENTRY POINT (B1).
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
HARD_STOP = 0.70   # the search gives up here, whatever it is doing
SOFT_STOP = 0.45   # unused since Phase 1 (time can't be banked, so we search up to HARD_STOP); name kept
HARD_MARGIN = 0.095  # seconds: the search also stops this long before time_limit (the referee's
                     # process overhead is a fixed cost, so short limits need more than the 30% of HARD_STOP)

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
NMP_BASE = 3
NMP_DIV = 4
LMR_MIN_DEPTH = 3
LMR_BASE = 0.75
LMR_DIV = 2.25
LMP_DEPTH = 4
LMP_BASE = 3
FUT_DEPTH = 3
FUT_MARGIN = 120
DELTA_MARGIN = 200   # quiescence: skip a capture that can't lift the score to alpha even with this bonus
ASP_WINDOW = 40
IIR_DEPTH = 4

# Phase 2 feature flags: each bundle sets its flag to True when it lands (and can be A/B'd).
USE_PVS = False
USE_ASP = False
USE_NMP = False
USE_LMR = False
USE_LMP = False
USE_RFP = False
USE_FUT = False
USE_SEE = False
USE_IIR = False


# ===== CONSTANTS: EVAL =====
# Our own numbers (BUILD_SPEC Appendix A). Index by piece type: -, P, N, B, R, Q, K.
MAT_MG = (0, 90, 320, 335, 470, 950, 0)
MAT_EG = (0, 115, 305, 325, 520, 960, 0)
TEMPO = 10           # bonus for the side to move


# ===== EVALUATION =====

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


def _table(mat, endgame, black):
    """Material + PST for every piece type and square; a black piece reads the
    square mirrored top to bottom (sq ^ 56), so the tables are colour-symmetric."""
    return [[mat[pt] + _pst(pt, sq ^ 56 if black else sq, endgame) for sq in range(64)]
            if pt else None for pt in range(7)]


# Built once at import from the formulas above (no literal 64-entry tables).
MG_W, EG_W = _table(MAT_MG, False, False), _table(MAT_EG, True, False)
MG_B, EG_B = _table(MAT_MG, False, True), _table(MAT_EG, True, True)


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
    phase = (board.knights.bit_count() + board.bishops.bit_count()
             + 2 * board.rooks.bit_count() + 4 * board.queens.bit_count())
    if phase > 24:
        phase = 24
    s = mg * phase + eg * (24 - phase)
    score = s // 24 if s >= 0 else -(-s // 24)  # round toward zero so mirrored positions score exactly opposite
    return (score if board.turn == chess.WHITE else -score) + TEMPO


# ===== SEARCH =====

# What the last search did (depth, nodes, score, seconds, error), for tools/.
# The arena never reads it.
LAST_INFO = {}


class OutOfTime(Exception):
    """Raised inside the search once the hard deadline (or NODE_LIMIT) has passed."""


_clock = time.perf_counter

# Search state. The TT lives for the whole game (module globals persist between moves).
TT = [None] * TT_SIZE        # entries: (key, depth, flag, score, move_enc, gen)
GEN = 0                      # search generation: entries from older searches may be replaced
NODES = 0
HARD = 0.0                   # hard deadline of the running search (perf_counter seconds)
_CAP = 1 << 62               # node cap of the running search (NODE_LIMIT or "never")
KILLERS = [[0, 0] for _ in range(MAX_PLY)]                       # two quiet cutoff moves per ply
HISTORY = [[[0] * 64 for _ in range(64)] for _ in (0, 1)]        # [turn][from][to] quiet-move scores
REP = set()                  # keys of earlier game positions that can still repeat
PATH = []                    # keys of the positions on the current search path (root first)
LMR = []                     # late-move reduction table, built by on_options_changed()


def on_options_changed():
    """Rebuild everything derived from the UPPERCASE tunables (tools/uci_bot.py calls this)."""
    global LMR, TT_SIZE, TT_MASK, TT
    # LMR[d][m]: reduce late moves more at higher depth and later in the move list.
    LMR = [[int(LMR_BASE + math.log(d) * math.log(m) / LMR_DIV) if d and m else 0
            for m in range(64)] for d in range(64)]
    if (1 << TT_BITS) != TT_SIZE:
        TT_SIZE = 1 << TT_BITS
        TT_MASK = TT_SIZE - 1
        TT = [None] * TT_SIZE


on_options_changed()


def _key_std(b):
    """Position key for standard boards: the same fields as python-chess's
    _transposition_key(), but "no en passant" is 64 instead of None, because on Python 3.11
    hash(None) depends on the memory address and would make bench node counts vary by run."""
    return hash((b.pawns, b.knights, b.bishops, b.rooks, b.queens, b.kings,
                 b.occupied_co[chess.WHITE], b.occupied_co[chess.BLACK], b.turn,
                 b.clean_castling_rights(), b.ep_square if b.has_legal_en_passant() else 64))


def _key_any(b):
    """Position key for rule variants (their _transposition_key adds pockets, checks...)."""
    return hash(b._transposition_key())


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


def order_moves(board, moves, ply):
    """Most promising first: captures by MVV-LVA (most valuable victim, least valuable
    attacker), queen promotions, the two killer moves of this ply, then quiets by history."""
    k1, k2 = KILLERS[ply]
    hist = HISTORY[board.turn]
    piece_type_at = board.piece_type_at
    is_capture = board.is_capture
    scored = []
    for m in moves:
        if is_capture(m):
            victim = piece_type_at(m.to_square) or chess.PAWN       # empty target: en passant
            attacker = m.drop or piece_type_at(m.from_square)
            s = 2_000_000 + 10 * SEE_VAL[victim] - SEE_VAL[attacker]
        elif m.promotion == chess.QUEEN:
            s = 1_900_000
        else:
            e = enc(m)
            s = 1_000_000 if e == k1 else 990_000 if e == k2 else hist[m.from_square][m.to_square]
        scored.append((s, m))
    scored.sort(key=itemgetter(0), reverse=True)
    return [m for _, m in scored]


def qsearch(board, alpha, beta, ply):
    """Quiescence search: only captures and queen promotions, so the static evaluation
    is never taken in the middle of an exchange. In check, every evasion is searched."""
    global NODES
    NODES += 1
    if NODES >= _CAP or _clock() > HARD:
        raise OutOfTime
    if _insufficient(board):
        return draw_score(ply)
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
                s = -qsearch(board, -beta, -alpha, ply + 1)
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
    moves = list(board.generate_legal_captures())
    promo_from = board.pawns & board.occupied_co[turn] & (chess.BB_RANK_7 if turn else chess.BB_RANK_2)
    if promo_from:                     # non-capturing queen promotions also change the material
        for m in board.generate_legal_moves(from_mask=promo_from):
            if m.promotion == chess.QUEEN and not board.is_capture(m):
                moves.append(m)
    if not moves:
        return best

    scored = []
    for m in moves:
        if board.is_capture(m):
            victim = SEE_VAL[piece_type_at(m.to_square) or chess.PAWN]
        else:
            victim = 0
        s = 10 * victim - SEE_VAL[piece_type_at(m.from_square)] + (9000 if m.promotion else 0)
        scored.append((s, victim, m))
    scored.sort(key=itemgetter(0), reverse=True)

    for _, victim, m in scored:
        # Delta pruning: even winning this piece (plus a margin) can't reach alpha.
        if not m.promotion and stand + victim + DELTA_MARGIN < alpha:
            continue
        board.push(m)
        try:
            s = -qsearch(board, -beta, -alpha, ply + 1)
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
        generated = False
        cut = False
        while True:
            for m in batch:
                quiet = not m.promotion and not is_capture(m)
                board.push(m)
                try:
                    s = -negamax(board, depth - 1, -beta, -alpha, ply + 1, pv and searched == 0)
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
        TT[slot] = (key, depth, flag, to_tt(best, ply), best_move, GEN)
    return best


def _root(board, root_moves, depth, alpha, beta, result):
    """One iteration over the root moves. A root move whose search finished at this depth
    with a score above every other finished move is adopted at once, so even an iteration
    cut short by the clock can improve the answer. An interrupted move is never adopted."""
    best = -INF
    best_move = None
    for m in root_moves:
        board.push(m)
        try:
            s = -negamax(board, depth - 1, -beta, -alpha, 1, best_move is None)
        finally:
            board.pop()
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
    STANDARD = type(board) is chess.Board
    KEY = _key_std if STANDARD else _key_any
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
    for depth in range(1, max_depth + 1):
        score, move = _root(board, root_moves, depth, -INF, INF, result)
        result["move"], result["score"], result["depth"], result["nodes"] = move, score, depth, NODES
        root_moves.remove(move)        # the best move is searched first next time
        root_moves.insert(0, move)
        TT[key & TT_MASK] = (key, depth, EXACT, score, enc(move), GEN)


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
    TT[:] = [None] * TT_SIZE
    GEN, NODES, HARD, _CAP = 1, 0, float("inf"), 1 << 62
    for k in KILLERS:
        k[0] = k[1] = 0
    for side in HISTORY:
        for row in side:
            row[:] = [0] * 64
    _build_rep(board)
    result = {}
    _iterate(board, list(board.legal_moves), result, depth)
    return result["move"], result["score"], NODES


# ===== ENTRY POINT =====

def get_move(board: chess.Board, time_limit: float) -> chess.Move:
    start = time.perf_counter()
    hard_deadline = start + min(HARD_STOP * time_limit, time_limit - HARD_MARGIN)
    soft_deadline = start + SOFT_STOP * time_limit

    root_moves = list(board.legal_moves)
    if not root_moves:                  # never happens: the referee only asks while the game is on
        return chess.Move.null()

    result = {"move": root_moves[0]}    # a legal answer exists from the first microsecond
    LAST_INFO.clear()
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
    if move not in root_moves:          # null move, stale table move, hash collision...
        move = root_moves[0]
        LAST_INFO["fallback"] = True
    for key in ("depth", "nodes", "score"):
        if key in result:
            LAST_INFO[key] = result[key]
    LAST_INFO["seconds"] = time.perf_counter() - start
    return move
