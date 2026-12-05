# p1-08 Fixes from A1's full review (docs/reviews/2026-12-05-A1-full-review.md)

Owner: B1. Branch p1/review-fixes. No SPRT needed (bug fixes, docs); bench node count must not change.

1. `_draws_at_once(board, m)`:
   ```
   b = board.copy(); b.push(m)
   o = b.outcome()                      # mate, stalemate, insufficient material, variant ends
   if o is not None:
       return o.winner is None
   return b.is_repetition(3) or b.halfmove_clock >= 100 or b.ply() >= 200
   ```
   Add to `bench.py --selftest`: `6k1/5ppp/8/8/8/8/8/R5K1 w - - 99 120` a1a8 -> False;
   `8/8/8/4k3/8/8/4K3/4R3 b - - 0 100` e5d5 -> True.
2. Module docstring: current status (on: NMP, RFP, futility, ...; off and why: LMP, PVS ...),
   one line per section; it is the first thing a viva examiner reads.
3. Optional (measure first, keep only if bench nodes/s drop < 1%): in qsearch, when the side to
   move has only its king and is not in check, `if not any(board.generate_legal_moves()):
   return draw_score(ply)`.
Report: 3 lines (commit, selftest count, bench nodes and nodes/s before/after).
