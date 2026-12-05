# Speed plan: more depth from the same 0.155 s (A1, 6 Dec)

Arena: CPython 3.11, one core, stdlib + python-chess + numpy, no compiled code, no exec/compile.
So speed comes only from doing less work per node and doing it with fewer Python operations.

## Where the time goes now (cProfile, main, bench depth 5 on 8 positions; shares, profiler-inflated)
| area | share | biggest items |
|---|---|---|
| evaluation | ~40% | evaluate 15.8%, _mobility 10.8% (called twice per eval), bit_length 5.2%, bit_count 3.5% |
| move generation | ~16% | generate_pseudo_legal_moves 8.1%, scan_reversed 4.4%, attacks/attackers masks ~5% |
| make/unmake | ~8% | push 5.2%, _remove_piece_at 1.9% |
| search bookkeeping | ~12% | qsearch 5.2%, negamax 3.9%, order_moves 2.0% |
82% of evaluate() calls come from qsearch stand-pat, where alpha and beta are known.

## Rules for every speed change
- Measure on Python 3.11 (arena version): 3.11 specialises attribute/global access and calls, and some
  old tricks now lose (binding list.append to a local is slower than a.append in 3.11).
- Pure speed changes must keep the bench node count identical (same tree, faster). Anything that
  changes the tree (lazy eval, caching with a different replacement) is a feature: fit + timed SPRT.

## Evaluation (B2 via A2)  -> target 2x faster evaluate()
1. Lazy eval in qsearch stand-pat: material+PST first; if it already clears beta + M (fail high) or
   can't reach alpha - M, skip mobility/king/shelter/threat terms (M fitted: start 300 cp).
2. One pass for both sides in _mobility (shared occupancy, one loop per piece set), inline bit loops
   (b = bb & -bb; sq = b.bit_length() - 1; bb ^= b) instead of python-chess scan generators.
3. Incremental material + PST: an eval stack updated from the move before push (moved piece, captured
   piece, promotion, castling, en passant), full recompute only in variants.
4. Static eval stored in the TT entry (B1 owns the layout) and reused on revisits (~25% repeats).
5. Flat tables (PST[piece * 64 + sq]) and locals for every table used in a loop.

## Search (B1)  -> target 1.5x more nodes/s, then more depth per node
1. Pseudo-legal captures in qsearch, legality checked only for captures that survive delta/SEE
   pruning (board.is_legal or python-chess _is_safe per move).
2. Staged move generation in negamax: TT move (board.is_legal) -> legal captures -> quiets only if
   no cutoff yet. Re-measure: pruning made cut nodes far more common than when it was tried at v2.
3. Fast gives_check before push: per node compute the enemy king square, direct-check squares per piece
   type and our discovered-check blockers; a move checks if it lands on a check square for its piece or
   leaves a blocker square off the line (fall back to push for castling, en passant, promotions).
   Then futility/LMR decide BEFORE push, saving a push/pop for every pruned move. Verify against
   board.gives_check on 10^5 random moves (must agree exactly).
4. Flat history/killer/countermove tables (index from*64+to), fewer tuple allocations per node.
5. Quiet checks in the first qsearch ply (feature), continuation history (feature).

## Deferred (big, risky): own mailbox board for the search (Sunfish style)
Only with root moves taken from python-chess (search bugs could weaken play but never return an
illegal move) and perft parity vs python-chess on >= 10^6 positions incl. Chess960 castling.

## Contract between lazy eval (B2) and the TT-stored static eval (B1) - added 6 Dec
A lazy evaluation is an approximation valid only for the window it was computed against. So:
1. evaluate(board) stays FULL accuracy. The lazy path is a separate entry point, e.g.
   evaluate_lazy(board, alpha, beta) -> (score, exact), used only at qsearch stand-pat for that node's
   own cutoff decision. Its score is never stored anywhere.
2. The TT static-eval slot (and any eval cache) holds only full evaluations. A lazy call that falls
   through to the full terms (exact=True) may be stored; an early-exit one (exact=False) may not.
3. negamax (RFP, NMP, futility, improving) always uses full static evals, from the TT slot or evaluate().
4. Test for the contract: with lazy eval on, every value read from the TT static-eval slot equals
   evaluate(board) recomputed (assert in a debug run over the bench positions).
