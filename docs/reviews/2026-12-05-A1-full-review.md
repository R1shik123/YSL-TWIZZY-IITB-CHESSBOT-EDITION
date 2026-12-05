# Full code review of main (v3, 0cecad0) - A1, 5 Dec 2026

Scope: every line of my_bot/bot.py (1057 lines, 44 KB), plus the tools that decide keep/drop
(uci_bot.py, sprt.py, farm.py via B1's A/A evidence, tune.py/features.py parity).

## Verdict
No crash, illegality, time or memory bug found. Two small logic errors in the root draw guard
(fix: p1-08). Everything else checked out under targeted tests.

## Tests run (A1 sandbox, Python 3.12, python-chess 1.11.2)
| test | result |
|---|---|
| bench --selftest (mate-on-limit + 8 SEE cases) | 10/10 |
| check_bot (legality, time, all 8 variants, eval mirror symmetry, probes) | 0 FAIL, 0 WARN |
| fuzz: 446 get_move calls, all variants, 0.1 and 0.25 s, default flags | 0 illegal, 0 fallback, 0 slow, 0 swallowed exceptions |
| same fuzz with EVERY flag on (A4-A8, SEE, LMR, IIR, ASP, PVS) | 0 / 0 / 0 / 0 |
| eval mirror symmetry, all eval terms on, 586 random positions | 0 asymmetric |
| tune.py --selftest; --check base terms; --check A4-A8 | pass; 2000/2000; 2000/2000 |
| conversion at 0.25 s: K+R v K from random squares | 6/6 mates (17-37 plies) |
| conversion at 0.1 s (5 ms search after the margin): K+Q v K | 7/8 mates, 1 fifty-move draw |
| PVS exactness (earlier, D1-024) | identical root scores when window-dependent pruning is off |

## Findings
1. LOW, real: `_draws_at_once` (root draw guard) calls a quiet mate that reaches halfmove 100 a
   draw (`6k1/5ppp/8/8/8/8/8/R5K1 w - - 99 120`, Ra8#: returns True), and misses the 200-ply cap
   (`8/8/8/4k3/8/8/4K3/4R3 b - - 0 100`, Kd5: returns False). Only matters at +800 and above, but
   it can swap a mate for a slower one. Fix in p1-08 (ask `outcome()` first).
2. LOW, known: quiescence stands pat in a stalemate position (no legal moves, not in check) at the
   horizon. Mitigated: negamax nodes at depth >= 1 and the root guard catch it; conversion tests
   pass. Optional cheap fix: when the side to move has only its king, check for legal moves.
3. DOC: the module docstring still says "Phase 1 core engine"; update it for the viva (what is on,
   what is off and why).
4. NOTE: `SOFT_STOP` is unused (kept for the search() contract) - fine.
5. NOTE (finals): quiescence stand-pat is invalid in capture-compulsory variants (antichess family);
   the generic mode is correct (terminal scoring, no crashes) but would need that for strength.

## Checked and correct (no action)
Hash key parity with `_transposition_key`; TT replacement and mate-score shifts; repetition via
REP + PATH (incl. null-move children); 50-move/200-ply handling in negamax (p1-02); insufficient
-material guard; NMP conditions (no consecutive nulls, pieces required, mate scores not trusted);
RFP/futility conditions (non-PV, not in check, standard rules, best > -MATE_BOUND); futility pops
via finally; root adoption only after a finished root move; forced-move warm search; exception
and board-restore wrapper; time deadline min(70%, T - 0.095); bounded memory (TT 2^18, pawn hash
32k, fixed killers/history); variant paths (KEY, outcome-based terminals, is_variant_end in
negamax and qsearch, drops, missing kings); pawn bitboard fills, passed/isolated/doubled masks,
pawn-attack shifts, mobility tables, shelter masks, A7 and A8 terms; tapered rounding toward zero.
