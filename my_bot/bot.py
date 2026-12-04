"""
YSL TWIZZY: Chessbot League 2026 bot.

STATUS: SKELETON. get_move() below is the finished safety wrapper and is meant
to stay as it is. search() and evaluate() are one-ply, material-only
placeholders for the team to replace; TEAM.md has the roadmap.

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
"""

import gc
import time

import chess

# Fractions of time_limit, measured from the moment get_move() is called.
HARD_STOP = 0.70   # the search gives up here, whatever it is doing
SOFT_STOP = 0.45   # no new iteration starts after this (to be replaced by a growth-based rule)

MATE = 100_000     # mate in `ply` plies scores MATE - ply
DRAW = 0           # score of a draw (contempt goes here later)

PIECE_VALUES = (0, 100, 320, 330, 500, 900, 0)   # by piece type: -, P, N, B, R, Q, K

# Python's cyclic garbage collector paused for 40-80 ms in tests once a big
# table existed, which alone can lose a 0.25 s move. Reference counting still
# frees almost everything; just don't build reference cycles.
gc.disable()

# What the last search did (depth, nodes, score, seconds, error), for tools/.
# The arena never reads it.
LAST_INFO = {}


class OutOfTime(Exception):
    """Raised inside the search once the hard deadline has passed."""


# ---------------------------------------------------------------------------
# Evaluation (PLACEHOLDER: material only)
# ---------------------------------------------------------------------------

def evaluate(board):
    """Static score in centipawns, from the side to move's point of view."""
    white = board.occupied_co[chess.WHITE]     # occupied_co is indexed by colour: [BLACK, WHITE]
    black = board.occupied_co[chess.BLACK]
    score = 0
    for piece_type, bb in ((chess.PAWN, board.pawns), (chess.KNIGHT, board.knights),
                           (chess.BISHOP, board.bishops), (chess.ROOK, board.rooks),
                           (chess.QUEEN, board.queens)):
        score += PIECE_VALUES[piece_type] * ((bb & white).bit_count() - (bb & black).bit_count())
    return score if board.turn == chess.WHITE else -score


def terminal_score(board, ply):
    """Score of a position with no legal moves, under whatever rules this board has.

    Asks python-chess for the outcome instead of assuming "mated if in check,
    else stalemate": in antichess running out of moves wins, and in atomic or
    king of the hill the loser has no moves without being in check."""
    outcome = board.outcome()
    if outcome is None or outcome.winner is None:
        return DRAW
    return MATE - ply if outcome.winner == board.turn else ply - MATE


# ---------------------------------------------------------------------------
# Search (PLACEHOLDER: one ply)
# ---------------------------------------------------------------------------

def search(board, root_moves, result, hard_deadline, soft_deadline):
    """Find the best move, keeping result["move"] up to date as you go.

    Contract with get_move(): result["move"] must always hold the best legal
    root move found so far (normally updated once per completed iteration),
    so that stopping at any moment still leaves a good answer. Raise OutOfTime
    once time.perf_counter() passes hard_deadline. Put "depth", "nodes" and
    "score" in result for the tools.

    TODO (order and details in TEAM.md): iterative deepening, negamax
    alpha-beta with quiescence, transposition table, move ordering, pruning,
    repetition and 50-move/200-ply handling.
    """
    clock = time.perf_counter
    best_score = -2 * MATE
    nodes = 0
    for move in root_moves:
        if clock() > hard_deadline:
            raise OutOfTime
        board.push(move)
        try:
            nodes += 1
            if any(board.generate_legal_moves()):
                score = -evaluate(board)
            else:
                score = -terminal_score(board, 1)
        finally:
            board.pop()
        if score > best_score:
            best_score = score
            result["move"] = move
            result["score"] = score
    result["depth"] = 1
    result["nodes"] = nodes


# ---------------------------------------------------------------------------
# Entry point (FINISHED: the safety wrapper)
# ---------------------------------------------------------------------------

def get_move(board: chess.Board, time_limit: float) -> chess.Move:
    start = time.perf_counter()
    hard_deadline = start + HARD_STOP * time_limit
    soft_deadline = start + SOFT_STOP * time_limit

    root_moves = list(board.legal_moves)
    if not root_moves:                  # never happens: the referee only asks while the game is on
        return chess.Move.null()

    result = {"move": root_moves[0]}    # a legal answer exists from the first microsecond
    LAST_INFO.clear()
    if len(root_moves) > 1:             # TODO: with one legal move, spend the time searching the reply
        stack_size = len(board.move_stack)
        try:
            search(board, root_moves, result, hard_deadline, soft_deadline)
        except OutOfTime:
            pass
        except Exception as exc:        # a bug in the search must never cost the game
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
