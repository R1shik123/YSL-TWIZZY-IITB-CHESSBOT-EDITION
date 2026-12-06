# State of the bot and where the Elo is ({DATE}, main {SHA})

## What is inside my_bot/bot.py
Search: iterative-deepening negamax alpha-beta with aspiration windows (81 cp); quiescence search (captures, queen
promotions and quiet checks in its first ply, SEE pruning of losing captures, delta pruning, no depth cap);
transposition table (also stores static eval); move ordering by TT move, MVV-LVA, two killers, history with
gravity; check extension; mate-distance pruning; repetition / 50-move / 200-ply / insufficient-material draws with
a root draw guard; null move (adaptive R), reverse futility, futility, late-move reductions + internal iterative
reduction. Time: searches until T - HARD_MARGIN and always keeps the best move found so far; garbage collector off;
a short warm-up search at import.
Evaluation (tapered; Texel-tuned `W` dict): material and piece-square tables, pawn structure (pawn hash), mobility and
king attack, king shelter relative to the king's actual square (Chess960-safe), castling rights, bishop pair, rooks
on open files, development, endgame knowledge, tempo. `EVAL_SCALE_*` percent scales (100 = as tuned).

## Switches (default = current best)
| switch | default | status |
|---|---|---|
| USE_SEE | ON | +123 +/- 30 (night 1, early-stopped SPRT: true gain likely smaller) |
| USE_QS_CHECKS, QS_CHECK_MARGIN 453 | ON | +10.2 +/- 7.8 |
| USE_ASP, ASP_WINDOW 81 | ON | +16.1 +/- 10.6 |
| USE_LMP (LMP_DEPTH 4, LMP_BASE 3) | off | checking moves now exempt (main b2f08f2; WAC 10k nodes 227/300 vs 208 without LMP): SPRT [0, 20] and a CLOP of LMP_DEPTH / LMP_BASE on our farm now |
| USE_TT_KEEP | off | fail-low stores keep the old TT move (WAC 208 = main): SPRT [0, 10] on our farm now |
| USE_PVS | off | rejected twice (-13.8, -56) |
| USE_CM (countermove), USE_CONT_HIST (1-ply continuation history) | off | coded but OFF (not in the bot's play): both rejected, countermove H0 -0.9 +/- 11.1, continuation history H0 +1.7 +/- 8.7 (3968 games) |
| EVAL_SCALE_* 98/100/101/98/96, TEMPO 8 (SPSA #2) | not applied | +6.0 +/- 5.0 at 14k games, undecided; re-test running |
Being tested on our farm now: Codex speed-ups (eval cache, quiescence table, root ordering by effort), SPSA #2
values, joint SPSA (#3b), LMP with checks exempt (+ CLOP), USE_TT_KEEP, contempt 0/10/25. Don't re-test these; work on something new.

## Where the time goes (cProfile of tools/bench.py, 6 Dec)
python-chess 71% of all self time plus ~18% in C builtins it calls; our own search and eval code ~9%.

## Ideas for Round 1, ranked (our estimates, not measurements)
1. Own board inside the search (Track R; allowed by the organisers on 6 Dec if the returned move is verified against
   board.legal_moves and python-chess handles variants). Plan, safety rules and gates: docs/TRACK_R.md; gate tool:
   tools/core_parity.py. Stage 1: FastBoard(chess.Board) overriding only push/pop, legal-move generation,
   is_check, is_capture, gives_check (est. 1.3-1.5x nodes/s). Stage 2: integer moves and own make/unmake (1.5-2x).
2. Pawn correction history: running average of (search score - static eval) keyed by pawn structure, added to the
   static eval used for reverse futility / futility / null-move decisions.
3. Capture history in move ordering (with MVV-LVA and SEE).
4. Keep the existing TT move at fail-low nodes (USE_TT_KEEP, being tested).
5. Evaluation: threats and hanging pieces, king safety (attack units), outposts, Chess960 development; our opening
   phase loses the most per move.

## Tried and rejected (don't repeat without a new reason)
PVS (-14, -56), Chess960 trapped-piece terms copied from Stockfish's logic (-44.7), LMP as written (collapsed),
countermove (~0), RFP/futility depth tables, razoring, threat-aware ordering, continuation-history refits, staged
move generation (~0), flat history tables (~0), results-only Texel weights (-5.8), time budget min(0.80 T, T - 0.05 s)
(time loss). Not applicable: singular extensions and ProbCut (too shallow), threads, books, tablebases (banned),
PyPy (arena runs CPython 3.11), third-party tables such as PeSTO.
