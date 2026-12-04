"""Sparse, white-view Appendix A trace. W maps the names in NAMES to centipawns."""

import random
from pathlib import Path

import chess


MAX_PHASE = 24
PHASE = (0, 0, 1, 1, 2, 4, 0)
MOBILE = (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
MOBILITY_CENTER = (4, 6, 6, 12)
ATTACK_UNITS = (2, 2, 3, 5)
SECTIONS = frozenset(("A4", "A5", "A6", "A7", "A8"))
BOOK = Path(__file__).resolve().parent / "books" / "chess960.epd"
FILES = chess.BB_FILES
ADJACENT = tuple(
    (FILES[f - 1] if f else 0) | (FILES[f + 1] if f < 7 else 0) for f in range(8)
)
PASSED = tuple(
    tuple(
        (FILES[sq % 8] | ADJACENT[sq % 8])
        & (sum(chess.BB_RANKS[sq // 8 + 1:]) if color else sum(chess.BB_RANKS[:sq // 8]))
        for sq in chess.SQUARES
    )
    for color in (chess.BLACK, chess.WHITE)
)


def center_distance(square):
    f, r = chess.square_file(square), chess.square_rank(square)
    return max(3 - f, f - 4) + max(3 - r, r - 4)


def pst_seed(piece, square):
    f, r = chess.square_file(square), chess.square_rank(square)
    d = center_distance(square)
    if piece == chess.PAWN:
        center = {2: 5, 3: 10, 4: 10, 5: 5}.get(f, 0) if r in (3, 4) else 0
        return (0, 0, 4, 8, 16, 30, 55, 0)[r] + center, (0, 0, 8, 16, 30, 55, 95, 0)[r]
    if piece == chess.KNIGHT:
        return 24 - 8 * d, 24 - 8 * d
    if piece == chess.BISHOP:
        return 12 - 4 * d + 8 * (f == r or f + r == 7), 10 - 3 * d
    if piece == chess.ROOK:
        return 16 * (r == 6) + 6 * (f in (3, 4)), 10 * (r == 6)
    if piece == chess.QUEEN:
        return (4 - 2 * d if r else 0), 12 - 4 * d
    back_ranks = (20 * (f in (0, 1, 2, 6, 7)), -10)
    return (back_ranks[r] if r < 2 else -30 - 12 * (r - 2)), 30 - 10 * d


MATERIAL = {piece: f"material_{chess.piece_name(piece)}" for piece in chess.PIECE_TYPES[:-1]}
SYMBOL = {chess.piece_name(piece): chess.piece_symbol(piece).upper() for piece in chess.PIECE_TYPES}
PST = {
    piece: tuple(f"pst_{chess.piece_name(piece)}_{sq}" for sq in chess.SQUARE_NAMES)
    for piece in chess.PIECE_TYPES
}
MOBILITY = {piece: f"mobility_{chess.piece_name(piece)}" for piece in MOBILE}
PAIRED = dict(zip(MATERIAL.values(), zip((90, 320, 335, 470, 950), (115, 305, 325, 520, 960))))
PAIRED.update(
    (name, pst_seed(piece, square))
    for piece, names in PST.items() for square, name in enumerate(names)
)
PAIRED.update(zip(MOBILITY.values(), zip((4, 4, 2, 1), (4, 5, 4, 2))))
PAIRED.update({
    "doubled": (-10, -20), "isolated": (-10, -15), "bishop_pair": (30, 50),
    "rook_open": (25, 10), "rook_semi_open": (12, 6),
})
PAIRED.update(
    (f"passed_{rank}", (mg, eg))
    for rank, (mg, eg) in enumerate(zip((5, 10, 15, 25, 40, 60), (10, 20, 35, 55, 85, 130)), 1)
)
MG_ONLY = {"shield": 10, "king_open_file": -15, "castle_rights": 10, "development": -10}


def weight_name(term, phase):
    group, _, detail = term.partition("_")
    if group == "material":
        return f"MAT_{phase}[{SYMBOL[detail]}]"
    if group == "pst":
        piece, square = detail.split("_")
        return f"PST_{phase}[{SYMBOL[piece]}][{square}]"
    if group == "mobility":
        return f"MOB_{phase}[{SYMBOL[detail]}]"
    if group == "passed":
        return f"PASSED_{phase}[{detail}]"
    stem = {"shield": "SHELTER_PAWN", "king_open_file": "SHELTER_OPEN",
            "development": "UNDEVELOPED", "rook_semi_open": "ROOK_SEMI"}.get(term, term.upper())
    return f"{stem}_{phase}"


MG_NAMES = {name: weight_name(name, "MG") for name in (*PAIRED, *MG_ONLY)}
EG_NAMES = {name: weight_name(name, "EG") for name in PAIRED}
W = {index: PAIRED[name][0] if name in PAIRED else MG_ONLY[name] for name, index in MG_NAMES.items()}
W.update((index, PAIRED[name][1]) for name, index in EG_NAMES.items())
W["TEMPO"] = 10
NAMES = list(W)
INDEX = {name: index for index, name in enumerate(NAMES)}
MATERIAL_NAMES = {name for name in NAMES if name.startswith("MAT_")}


def _components(board, sections):
    counts = {}
    phase = attack = mop_up = 0
    pawn_terms, mobility, shelter, development, endgame = (
        section in sections for section in ("A4", "A5", "A6", "A7", "A8")
    )
    pawns = board.pawns & board.occupied_co[False], board.pawns & board.occupied_co[True]

    for color in (chess.WHITE, chess.BLACK):
        sign = 1 if color else -1
        mirror = 0 if color else 56
        own_pawns, enemy_pawns = pawns[color], pawns[not color]
        owned = board.occupied_co[color]
        king = board.king(color)
        enemy_king = board.king(not color)
        zone = 0 if enemy_king is None else chess.BB_KING_ATTACKS[enemy_king] | chess.BB_SQUARES[enemy_king]
        enemy_attacks = 0
        if mobility:
            for square in chess.scan_forward(enemy_pawns):
                enemy_attacks |= chess.BB_PAWN_ATTACKS[not color][square]

        def add(name, count=1):
            counts[name] = counts.get(name, 0) + sign * count

        attackers = units = 0
        for piece in chess.PIECE_TYPES:
            pieces = board.pieces_mask(piece, color)
            count = pieces.bit_count()
            phase += PHASE[piece] * count
            if piece in MATERIAL:
                add(MATERIAL[piece], count)
            if development and piece == chess.BISHOP and count >= 2:
                add("bishop_pair")
            for square in chess.scan_forward(pieces):
                relative = square ^ mirror
                rank, file = divmod(relative, 8)
                add(PST[piece][relative])
                if mobility and piece in MOBILE:
                    index = piece - chess.KNIGHT
                    attacks = board.attacks_mask(square)
                    add(MOBILITY[piece], (attacks & ~owned & ~enemy_attacks).bit_count() - MOBILITY_CENTER[index])
                    hits = (attacks & zone).bit_count()
                    attackers += bool(hits)
                    units += ATTACK_UNITS[index] * hits
                if development and piece in (chess.KNIGHT, chess.BISHOP) and rank == 0:
                    add("development")
                if pawn_terms and piece == chess.PAWN:
                    if not own_pawns & ADJACENT[file]:
                        add("isolated")
                    if 1 <= rank <= 6 and not enemy_pawns & PASSED[color][square]:
                        add(f"passed_{rank}")
                if development and piece == chess.ROOK and not own_pawns & FILES[file]:
                    add("rook_semi_open" if enemy_pawns & FILES[file] else "rook_open")
        if attackers >= 2:
            attack += sign * min(500, units * units // 4)
        if pawn_terms:
            for file_mask in FILES:
                doubled = (own_pawns & file_mask).bit_count() - 1
                if doubled > 0:
                    add("doubled", doubled)
        if shelter and king is not None and (king ^ mirror) < 16:
            king_rank, king_file = divmod(king ^ mirror, 8)
            front = chess.BB_RANKS[(king_rank + 1) ^ (mirror // 8)]
            front |= chess.BB_RANKS[(king_rank + 2) ^ (mirror // 8)]
            for file in range(max(0, king_file - 1), min(8, king_file + 2)):
                file_pawns = own_pawns & FILES[file]
                if file_pawns & front:
                    add("shield")
                elif not file_pawns:
                    add("king_open_file")
        if (endgame and king is not None and enemy_king is not None
                and board.occupied_co[not color] == chess.BB_SQUARES[enemy_king]
                and owned & (board.rooks | board.queens)):
            mop_up += sign * (400 + 22 * center_distance(enemy_king)
                              - 14 * chess.square_distance(king, enemy_king))

    if shelter:
        rights = board.clean_castling_rights()
        counts["castle_rights"] = (rights & chess.BB_RANK_1).bit_count() - (rights & chess.BB_RANK_8).bit_count()
    mg = {MG_NAMES[name]: n for name, n in counts.items() if n}
    eg = {EG_NAMES[name]: n for name, n in counts.items() if n and name in EG_NAMES}
    fade = 120 - board.halfmove_clock if endgame and board.halfmove_clock > 20 else 100
    return mg, eg, min(MAX_PHASE, phase), attack, mop_up, fade


def coefficients(board):
    """Return (mg dict, eg dict, phase) for the linear weights in Appendix A."""
    mg, eg, phase, *_ = _components(board, SECTIONS)
    mg["TEMPO"] = eg["TEMPO"] = 1 if board.turn else -1
    return mg, eg, phase


def can_win(board, color):
    owned = board.occupied_co[color]
    bishops = (board.bishops & owned).bit_count()
    return bool(owned & (board.pawns | board.rooks | board.queens)
                or bishops >= 2 or (bishops and board.knights & owned))


def _truncate(numerator, denominator):
    # v2 truncates toward zero so mirrored positions have exactly opposite white scores.
    return numerator // denominator if numerator >= 0 else -(-numerator // denominator)


def _taper(mg, eg, phase, attack, weights):
    mg_score = attack + sum(count * weights[name] for name, count in mg.items())
    eg_score = sum(count * weights[name] for name, count in eg.items())
    return _truncate(mg_score * phase + eg_score * (MAX_PHASE - phase), MAX_PHASE)


def exact_eval(board, weights=W, sections=SECTIONS):
    """Evaluate with v2's signed rounding and Appendix A8's order of operations."""
    mg, eg, phase, attack, mop_up, fade = _components(board, sections)
    score = _taper(mg, eg, phase, attack, weights)
    if "A8" in sections and score and not can_win(board, score > 0):
        score = 0
    score = _truncate((score + mop_up) * fade, 100)
    return (score if board.turn else -score) + weights["TEMPO"]


def trace(board, sections=SECTIONS):
    """Return sparse columns, phase coefficients, faded offset, fade and scale-zero flag."""
    mg, eg, phase, attack, mop_up, fade = _components(board, sections)
    drop = False
    if "A8" in sections:
        score = _taper(mg, eg, phase, attack, W)
        drop = bool(score and not can_win(board, score > 0))
    mg["TEMPO"] = eg["TEMPO"] = 1 if board.turn else -1
    names = dict.fromkeys((*mg, *eg))
    offset = (attack * phase / MAX_PHASE + mop_up) * fade / 100
    return (
        [INDEX[name] for name in names], [mg.get(name, 0) for name in names],
        [eg.get(name, 0) for name in names], phase, offset, fade / 100, drop,
    )


def sample_positions(n=2000, seed=1):
    """Sample one reproducible nonterminal position per capture-biased Chess960 playout."""
    rng = random.Random(seed)
    openings = BOOK.read_text(encoding="ascii").splitlines()
    positions = []
    while len(positions) < n:
        board = chess.Board(rng.choice(openings) + " 0 1", chess960=True)
        for _ in range(rng.randint(6, 120)):
            captures = list(board.generate_legal_captures()) if rng.random() < 0.5 else []
            moves = captures or list(board.legal_moves)
            if not moves:
                break
            board.push(rng.choice(moves))
        if any(board.legal_moves):
            positions.append(board.copy(stack=False))
    return positions
