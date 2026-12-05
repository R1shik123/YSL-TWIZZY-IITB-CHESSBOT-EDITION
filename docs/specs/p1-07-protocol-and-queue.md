# p1-07 Overnight review: test protocol change + next search queue

Owner: B1 (A2/B2: the protocol and runner split apply to you too).

## What the overnight results say
- Truth (timed 0.25 s, Actions, pure Chess960 starts, 5952 games): v3 = v2 + NMP + RFP + FUT is
  +12.8 +/- 7.9 Elo. Good, merged.
- The screens (nps-scaled 10000 nodes, A2's random-6-ply book) said RFP +67.9, FUT +49.0, NMP +11.7
  individually. Together they would be far above +12.8, so the screens overstate gains several-fold.
  A1 checks: the baseline is not handicapped (flags-off Phase 2 code = v2 speed); bench nodes/s
  overstates v3's relative speed by only ~8% vs in-game nodes/s. The likely culprit is the book:
  6 RANDOM quiet plies leave hanging pieces and odd structures, and book choice is known to change
  measured Elo (Stockfish issue #2646; Laskos keeps only "reasonable" openings with a Stockfish eval
  in [-0.40, +0.60]). Fishtest's own Chess960 testing uses the plain start positions.
- LMP: A1 reproduced the collapse (3-18-3 at 4000 nodes). The losing side's costliest moves are quiet
  moves (often king moves) that walk into quiet refutations LMP pruned 1-2 plies deeper. Excluding
  checking moves from LMP recovers most WAC tactics (67 -> 71 of 100; off: 73) but the structural
  problem stays: at completed depth 3-4, skipping late quiet moves 1-2 plies from the root removes
  real refutations. Keep it dropped.

## New protocol (effective now, everyone)
1. DECISIONS come only from timed games: st 0.25, Actions Linux, 2 games per runner, pure Chess960
   starts (tools/books/chess960.epd; repeats are fine because timed games differ), no adjudication,
   [0, 20] bounds. About 1 hour per test with 8 runners.
2. Node-limited runs are for bug hunting only: deterministic A/A, quick "is it catastrophic?" checks,
   datagen. Not for keep/drop decisions.
3. Runner split while both lanes test: each SPRT uses at most 8 Actions shards, so B1 and B2 can each
   run one test at a time (8 + 8 = 16; A2's datagen keeps 4).

## B1 queue (each a timed SPRT vs current main, [0, 20])
1. LMR + IIR (row 4), conservative: quiets only, depth >= 3, after 3 moves (PV) / 2 (non-PV),
   R <= 1 at depth < 6, never for killers or checking moves.
2. SEE (row 7): skip losing captures in qsearch (only when attacker > victim), order them last.
3. Countermove heuristic (new, cheap): COUNTER[prev_from][prev_to] = the quiet move that refuted it;
   ordered right after the killers. Better quiet ordering is what Schaeffer 1989 says matters most
   at our depths, and every pruning trick depends on it.
4. Aspiration windows (row 6): last; drop on H0.
Also: one calibration run to settle the screen question for good: RFP-only vs v2, timed as above
(expect far below the screen's +67.9; report the number).

## Report (max 10 lines)
one line per test with the SPRT line; the RFP calibration number.
