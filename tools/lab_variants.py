"""
Rule lab: four invented rule changes for rehearsing the finals (A3, lane P3). TEST ONLY.

None of these is the finals rule. They exist so we can prove, before 13 Dec, that bot.py's
generic rules mode survives the kinds of change the organisers can make in core/variants.py.
Each one uses a different python-chess extension point, so between them they cover the ways a
Board subclass can change the game:

  lab-stalematewin   how a game ENDS: stalemating the opponent wins (is_variant_loss/end)
  lab-forcedcapture  which moves EXIST, as a filter: a capture must be played if one is legal
                     (generate_legal_moves / is_legal), check and mate as usual
  lab-5check         a python-chess VARIANT re-parameterised: three-check with five checks
                     (state carried in the board: remaining_checks, FEN counters, copy())
  lab-plain          NO CHANGE: standard rules in a subclass, to price the generic rules mode
  lab-doubleknight   a NEW MOVE SHAPE: a knight may instead make two knight jumps through an
                     empty square to an empty square; the double jump never captures and never
                     attacks (generate_pseudo_legal_moves / is_pseudo_legal / _is_safe)

How they are used (tools/rule_lab.py):
  * in this process: `import lab_variants` registers them in the repo's core.variants, for the
    self-test and the rule-awareness probes;
  * through the referee: `rule_lab.py kit` copies the kit to runs/rulelab/ and appends the code
    below the APPEND marker to that copy's core/variants.py, exactly the way the real finals
    rule will arrive (a replaced variants.py). The repo's core/ is never edited.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import chess            # noqa: E402
import chess.variant    # noqa: E402

from core.variants import register  # noqa: E402

# ---- APPEND: everything below this line is appended to the lab kit's core/variants.py ----
# Rule lab (A3): invented rules for rehearsals. TEST ONLY, not the finals rule.


@register("lab-stalematewin")
class StalemateWinBoard(chess.Board):
    """Chess960 where stalemate is a win for the side that delivered it."""

    def _has_legal_move(self):
        # Same test as generate_legal_moves() but without calling is_variant_end(),
        # which would recurse back here.
        king = self.king(self.turn)
        if king is None:
            return any(True for _ in self.generate_pseudo_legal_moves())
        blockers = self._slider_blockers(king)
        checkers = self.attackers_mask(not self.turn, king)
        moves = (self._generate_evasions(king, checkers) if checkers
                 else self.generate_pseudo_legal_moves())
        return any(self._is_safe(king, blockers, m) for m in moves)

    _busy = False   # re-entrancy guard: python-chess's castling generator calls is_variant_end()

    def is_variant_loss(self):
        if self._busy:
            return False
        self._busy = True
        try:
            return not self.is_check() and not self._has_legal_move()
        finally:
            self._busy = False

    def is_variant_end(self):
        return self.is_variant_loss()

    def is_variant_win(self):
        return False

    def is_variant_draw(self):
        return False


@register("lab-forcedcapture")
class ForcedCaptureBoard(chess.Board):
    """Chess960 where capturing is compulsory (check, mate and stalemate as usual)."""

    def _capture_exists(self):
        enemy = self.occupied_co[not self.turn]
        if any(True for _ in chess.Board.generate_legal_moves(self, chess.BB_ALL, enemy)):
            return True
        return any(True for _ in chess.Board.generate_legal_ep(self))

    def generate_legal_moves(self, from_mask=chess.BB_ALL, to_mask=chess.BB_ALL):
        moves = chess.Board.generate_legal_moves(self, from_mask, to_mask)
        if self._capture_exists():
            moves = (m for m in moves if self.is_capture(m))
        yield from moves

    def is_legal(self, move):
        if not chess.Board.is_legal(self, move):
            return False
        return self.is_capture(move) or not self._capture_exists()


@register("lab-5check")
class FiveCheckBoard(chess.variant.ThreeCheckBoard):
    """Three-check where the fifth check wins."""

    starting_fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 5+5 0 1"
    N_CHECKS = 5

    def __init__(self, fen=starting_fen, chess960=False):
        super().__init__(fen, chess960=chess960)
        if fen is not None and "+" not in fen:          # a plain FEN: start the count at 5
            self.remaining_checks = [self.N_CHECKS, self.N_CHECKS]

    def reset_board(self):
        super().reset_board()
        self.remaining_checks = [self.N_CHECKS, self.N_CHECKS]

    def clear_board(self):
        super().clear_board()
        self.remaining_checks = [self.N_CHECKS, self.N_CHECKS]


@register("lab-doubleknight")
class DoubleKnightBoard(chess.Board):
    """Chess960 where a knight may instead jump twice: through an empty square to an empty
    square. The double jump never captures and never gives check by itself."""

    def _double_targets(self, square):
        empty = ~self.occupied & chess.BB_ALL
        targets = 0
        for mid in chess.scan_forward(chess.BB_KNIGHT_ATTACKS[square] & empty):
            targets |= chess.BB_KNIGHT_ATTACKS[mid]
        return targets & empty & ~chess.BB_KNIGHT_ATTACKS[square] & ~chess.BB_SQUARES[square]

    def _is_double(self, move):
        if move.promotion or move.drop:
            return False
        piece = self.piece_at(move.from_square)
        return (piece is not None and piece.piece_type == chess.KNIGHT and piece.color == self.turn
                and bool(self._double_targets(move.from_square) & chess.BB_SQUARES[move.to_square]))

    def generate_pseudo_legal_moves(self, from_mask=chess.BB_ALL, to_mask=chess.BB_ALL):
        yield from super().generate_pseudo_legal_moves(from_mask, to_mask)
        for square in chess.scan_reversed(self.knights & self.occupied_co[self.turn] & from_mask):
            for target in chess.scan_reversed(self._double_targets(square) & to_mask):
                yield chess.Move(square, target)

    def is_pseudo_legal(self, move):
        return super().is_pseudo_legal(move) or self._is_double(move)

    def _is_safe(self, king, blockers, move):
        if self._is_double(move):
            # A jump can land beyond the piece pinning it, so the ray test of the parent class
            # does not apply: recompute the attacks on our king with the knight moved.
            occupied = (self.occupied & ~chess.BB_SQUARES[move.from_square]) | chess.BB_SQUARES[move.to_square]
            return not self.attackers_mask(not self.turn, king, occupied)
        return super()._is_safe(king, blockers, move)


@register("lab-plain")
class PlainBoard(chess.Board):
    """Standard rules in a subclass: the bot runs its generic rules mode (measures what that costs)."""


LAB_RULES = ("lab-stalematewin", "lab-forcedcapture", "lab-5check", "lab-doubleknight", "lab-plain")
