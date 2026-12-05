# Master list: every idea, its status, its owner (A1 keeps this current) - 6 Dec

Status: IN = on main | NO = tested and dropped (reason) | TODO = queued | FIT = needs fitting first | X = not applicable

## Search (B1)
IN: iterative deepening, alpha-beta negamax, quiescence (captures + queen promotions, delta pruning),
TT (2^18), killers, history (gravity), check extension, mate distance pruning, repetition/50-move/200-ply,
insufficient material, draw guard (outcome-first), forced move warm search, null move, RFP, futility,
LMR + IIR (+28.8), SEE (in ordering + qsearch).
NO: LMP (collapse; prunes quiet refutations next to the root), PVS (-14), countermove (~0),
aspiration (TODO re-test after fitting), budget 0.200 s (1 Docker time loss: cause pending).
FIT/TODO: RFP and futility per-depth tables, razoring, threat-aware quiet ordering, continuation
history, quiet checks in qsearch first ply, aspiration window size, SPSA of all search parameters.
X: singular extensions, ProbCut/multi-cut (depth too small), Lazy SMP (threads banned), tablebases and
opening books (banned), PEXT/magic/prefetch/lockless TT (C-only).

## Evaluation (A2/B2)
IN: tapered material+PST, A4 pawns (passed, isolated, doubled, pawn hash), A5 mobility + king attack
(+57 alone), A6 king shelter (+castling rights), A7 bishop pair/rooks open files/development, A8
endgame (can't-win, mop-up, 50-move fade), Texel round 1 weights.
TODO: Texel round 2 (Stockfish labels, D1-055; self-distilled fallback), lazy eval, cornered bishop
(Chess960), threats/hanging pieces from A5 attack sets, outposts, king protector, bishop pawns on
colour, passed-pawn extras (blocked, king distance), colour-aware contempt, eval-scalar SPSA.

## Speed (docs/SPEED_PLAN.md)
TODO: lazy eval, one-pass mobility, incremental PST, TT static eval, pseudo-legal qsearch captures,
staged generation, fast gives_check, flat tables. Deferred: own mailbox board.

## Learning / ML
IN: Texel tooling + round 1. TODO: self-play loop (data -> Texel -> SPSA -> SPRT -> Elo ladder),
TreeStrap (only if time), datagen from every farm game (--save-pgn).

## Testing / infrastructure
IN: farm (Actions 32 runners, Mac, Codespaces), pentanomial SPRT, ts2 margin scaling, Docker arena
emulation, analyze_games.py, oracle (v2 pending re-validation), play_web.py, Elo ladder (running).

## Finals readiness (A3 if created, else A2)
TODO: generic rules mode checks under invented rules, eval presets per variant, fit_values.py,
variant test runner, rehearsal, cross-OS timing, release checklist, viva docs.
