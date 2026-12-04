# p1-02 Mate on the move that reaches the 50-move or 200-ply limit + cheap draw guard

Owner: B1      Branch: p1/terminal-order      Do it before C row 1 of p1-01 (small, safe).
Evidence (A1 review of v2, reproduced): the referee checks checkmate BEFORE the 50-move rule and the
200-ply limit (core/referee.py game_over: outcome() first). v2 returns a draw at any node with
halfmove_clock >= 100 or ply() >= 200 before looking for mate, so it misses a mate delivered by the
move that reaches the limit:
- `r5k1/8/8/8/8/8/5PPP/6K1 b - - 0 100` (ply 199): v2 plays Kh8; Ra1# wins.
- `6k1/5ppp/8/8/8/8/8/R5K1 w - - 99 120` (100th quiet half-move): v2 plays Kh2; Ra8# wins.
It also undervalues every longer mate that lands exactly on those limits (long K+R v K conversions).

## Exact behaviour (negamax, the draw block at the top)
```
if board.halfmove_clock >= 100 or board.ply() >= 200:
    if not any(board.generate_legal_moves()):     # checkmate/stalemate counts first
        return terminal_score(board, ply)
    return draw_score(ply)
if STANDARD and not (board.pawns | board.rooks | board.queens):   # cheap guard, standard rules only
    if board.is_insufficient_material():
        return draw_score(ply)
elif not STANDARD and board.is_insufficient_material():
    return draw_score(ply)
```
Same guard in qsearch's insufficient-material check. `STANDARD = type(board) is chess.Board`,
set once per search (it already decides KEY). In standard chess, insufficient material is
impossible while any pawn, rook or queen is on the board, so the guard is exact; variants keep the
plain call (atomic, crazyhouse etc. have their own rules).

## tools/bench.py --selftest (new flag, B1 owns bench.py)
Fresh import, get_move at 0.25 s on the two FENs above; must play a1/a8 mate (a8a1, a1a8).
Exit code 1 on any miss. Later bundles add their cases here (SEE table from Appendix C).

## Acceptance
- check_bot 0 FAIL; `bench.py --selftest` passes; bench node count unchanged (609904 at depth 5:
  verified by A1 with a prototype), nodes/s up about 3-4% from the guard.
- No SPRT needed (bug fix + speed-only).

## Report (3 lines)
commit, bench nodes and nodes/s before/after, selftest result.
