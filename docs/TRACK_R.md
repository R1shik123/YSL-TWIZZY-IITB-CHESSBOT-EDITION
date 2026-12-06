# Track R: our own board inside the search (A1, 6 Dec; organisers confirmed it is allowed)

Organisers' answer (6 Dec, 11:59, team group): a bot may use its own board representation, move generator and
make/unmake inside the search, as long as the move it returns is verified against board.legal_moves; python-chess
stays in charge of variants. Why it matters: python-chess is 71% of our self time (+18% C builtins it calls); our
own search and eval code is 9% (cProfile of bench, 6 Dec). Another team asked the question, so expect them to do it.

## Non-negotiable safety rules
1. The referee's board is never modified. Root: build our board from it; search; convert the best move to a
   chess.Move; return it only if it is in board.legal_moves, otherwise fall back to today's python-chess search.
2. Fast path only when the board plays standard Chess960 rules (bot.py's STANDARD flag: type(board) is
   chess.Board). Any variant (the finals' rule change) uses today's search unchanged.
3. Repetition: seed our key history from the referee board's move_stack (positions since the last capture or
   pawn move); 50-move counter from halfmove_clock; the 200-ply rule from board.ply().
4. Every gate below passes before anything reaches main; the switch (USE_FASTBOARD) defaults to False until the
   farm SPRT passes. Go / no-go: Wed 9 Dec 12:00 IST (RC1). No-go = shelve; the submission never waits for it.

## Stage 1 (about a day, lower risk): FastBoard(chess.Board), used only inside the search
Subclass python-chess's Board and override only the hot paths: push/pop with a small undo record instead of the
full board-state snapshot, legal moves as a list built from pins and checkers computed once per node, is_check
cached from the last move, cheap is_capture / gives_check. Everything else is inherited, so it stays correct.
The search already speaks this API; these are the board members bot.py uses (counts from grep, 6 Dec):
rooks 12, turn 11, pawns 10, queens 9, move_stack 9, bishops 9, push 7, pop 7, piece_type_at 7, occupied_co 7,
knights 7, king 7, legal_moves 6, occupied 5, is_capture 4, is_legal 3, halfmove_clock 3, gives_check 3,
generate_legal_moves 3, outcome 2, is_variant_end 2, is_en_passant 2, is_check 2, copy 2, castling_rights 2,
attackers_mask 2, ply, pieces_mask, kings, is_insufficient_material, is_castling, generate_pseudo_legal_captures,
fen, ep_square, attacks_mask, _slider_blockers, _is_safe (1 each).
Expected (our estimate, not measured): 1.3-1.5x nodes/s.

## Stage 2 (2-3 days, only if Stage 1 passes early): integer moves and an own make/unmake
Moves as ints (from | to << 6 | promo << 12 | flags), incremental Zobrist key, pseudo-legal generation into lists,
legality checked lazily after make, killers / history / TT keyed by int moves. Expected 1.5-2x nodes/s overall.

## Gates (all required, in order)
1. `python tools/core_parity.py --impl my_bot/bot.py --cls FastBoard` (quick), then `--full` (release):
   perft equal to python-chess (300 Chess960 starts to depth 4, 2,000 game positions to depth 3) and 3,500
   random games with equal legal-move sets, is_check, is_capture / gives_check / is_castling / is_en_passant,
   FEN after push and exact restore after pop. Harness self-test: `--selftest`.
2. evaluate() identical on 50,000 positions (our board vs python-chess board).
3. bench: >= 1.3x nodes/s (Stage 1) or >= 1.4x (Stage 2); same best move on >= 90% of fixed-depth positions.
4. tools/check_bot.py 0 FAIL; validate.py PASSED under Python 3.11 (arena versions); Docker timing, 0 losses.
5. Farm SPRT [0, 10] on holdout starts, on top of the merged main (SEE, QS checks, aspiration).
