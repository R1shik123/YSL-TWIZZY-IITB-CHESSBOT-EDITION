# Master list: every idea, its status, its owner (A1 keeps this current) - 6 Dec morning

Status: IN = on main | RUN = test running | NO = tested and dropped (reason) | TODO = queued | FIT = needs fitting first | X = not applicable

## Search (B1)
IN: iterative deepening, alpha-beta negamax, quiescence (captures + queen promotions, delta pruning, pseudo-legal
captures), TT (2^18, static eval stored at halfmove <= 20, key fix), killers, history (gravity), check extension,
mate distance pruning, repetition/50-move/200-ply, insufficient material, draw guard (outcome-first), forced move
warm search, null move, RFP, futility, LMR + IIR (+28.8), SEE coded but OFF (USE_SEE False since 4 Dec; SPRT 7 Dec night, lane F), time budget T - 76 ms (+44.7), T - 60 ms since 6 Dec (0 time losses in 4,416 Docker games),
import warm-up.
RUN: SPSA #1 values (FUT 105, DELTA 174, CONTEMPT 8, LMR 0.739 / 2.304) holdout confirmation [0, 10];
QS checks (USE_QS_CHECKS) at the CLOP margin, SPRT [0, 10] alone.
NO: LMP (collapse; prunes quiet refutations next to the root), PVS (-14), countermove (~0), p1-11 RFP/futility
tables, razoring, threat-aware ordering and continuation history (all H0 on 06b0ef7), budget min(0.80 T, T - 0.05)
(1 Docker time loss).
FIT/TODO: mate-threat extension, root blunder guard, continuation history and razoring refits, aspiration window.
X: singular extensions, ProbCut/multi-cut (depth too small), Lazy SMP (threads banned), tablebases and opening
books (banned), PEXT/magic/prefetch/lockless TT (C-only).

## Evaluation (A2/B2)
IN: tapered material+PST, A4 pawns (passed, isolated, doubled, pawn hash), A5 mobility + king attack (+57 alone),
A6 king shelter (+castling rights), A7 bishop pair/rooks open files/development, A8 endgame (can't-win, mop-up,
50-move fade), Texel round 1 weights (+29.3), EVAL_SCALE_* percent scales + TEMPO (SPSA #2 hooks, neutral at 100).
RUN: Texel round 2 (A2; Stockfish labels, D1-055; self-distilled fallback kept).
NO: results-only Texel weights (C2, -5.8).
TODO: SPSA #2 (eval scales + TEMPO), lazy eval, cornered bishop (Chess960), threats/hanging pieces, Kaufman
material imbalance, king safety C4 (A2 design), outposts, king protector, bishop pawns on colour, passed-pawn
extras, colour-aware contempt (B2 from Mon).

## Speed (docs/SPEED_PLAN.md)
IN: pseudo-legal qsearch captures (+2.4%), gives_check before push (+1.5%), TT static eval (+0.6%).
NO: staged generation, flat history tables (~0).
TODO: lazy eval at qsearch stand-pat only (D1-057 contract), one-pass mobility, incremental PST, eval-term cost
audit. Deferred: own mailbox board.

## Learning / ML
IN: Texel tooling + round 1, SPSA (spsa.py --farm), CLOP (tools/clop.py).
RUN: SPSA #1 confirmation, Texel round 2.
TODO: SPSA #2, Texel round 3 (Tue), joint SPSA #3 (Tue night), datagen from every farm game (--save-pgn).
TreeStrap only if time.

## Testing / infrastructure
IN: farm (Actions up to 32 runners, 2 games per 4-vCPU runner), pentanomial SPRT, ts2 margin scaling, Docker arena
emulation, seeded tune/holdout books, data branch archive, analyze_games.py, Elo ladder (baseline 1724 on 238798a,
relative use only, D1-073), lichess bot (running), play_web.py.
NO: accuracy oracle (retired: failed validation twice, D1-067).

## Finals readiness (A3 if created, else A2)
TODO: generic rules mode checks under invented rules, eval presets per variant, fit_values.py, variant test runner,
rehearsal, cross-OS timing, release checklist, viva docs, 13 Dec resubmission checklist (A3 owns the drill,
A1 owns search/time).
