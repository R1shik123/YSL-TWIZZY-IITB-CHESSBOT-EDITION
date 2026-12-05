# p1-05 Harness audit before any more A/B tests (every result so far is negative)

Owner: B1 (A2/B2 informed via LOG-A1). Do this before resuming the queue.

## What A1 already established (sandbox, p1/phase2 code)
- PVS is logically correct: with the two window-dependent elements disabled (TT cutoffs and qsearch
  delta pruning), PVS returns EXACTLY the same root score as plain alpha-beta on 40/40 positions at
  depth 4, and searches 18-24% fewer nodes. With them enabled, 2/40 scores differ (normal search
  instability). So a fixed-node PVS loss of -32 is not explained by the PVS code: suspect the
  harness or the test conditions.
- A2 found B2's five eval SPRTs were void: at st=0.1 the default HARD_MARGIN (0.095 s) leaves a 5 ms
  search. Any of our st=0.1 screens run without HARD_MARGIN=0.03 on BOTH engines is void too.

## A. The sharpest harness test: deterministic A/A
Node-limited games are deterministic, so an engine against an identical copy must produce
mirror-image games: every game pair scores exactly 1 point (W+L or D+D).
`python tools/sprt.py --a my_bot --b my_bot --nodes 5000 --games 100 --no-sprt` (no adjudication,
`-repeat` pairs) must print `Ptnml(0-2): [0, 0, 50, 0, 0]`. Run it locally AND as one Actions shard.
Any pair outside the middle bucket = asymmetry or nondeterminism: find it before anything else
(candidates: options reaching one engine only, state carried between games, a time limit leaking
into node mode, the --start/book slicing, name parsing of `name=my_bot[USE_X=1]`).
Then the same with `--a-opt USE_PVS=0 --b-opt USE_PVS=0` (options on both, same values): again
exactly [0, 0, 50, 0, 0]. Then `--a-opt USE_PVS=1 --b-opt USE_PVS=0`: the flag must change the
games (print the first differing move pair) - proves the option reaches the engine.

## B. Audit the six negative results (one line each in the report)
For NMP, row 2, PVS and B2's 3a-3e: exact command, mode (st/nodes), HARD_MARGIN on both engines?,
adjudication on?, concurrency, machine, time losses per engine. Mark each VALID or VOID.

## C. New screening mode: node budgets scaled to equal time (fair AND deterministic)
Node-limited screens are unfair to features that cost time per node (NMP, RFP/futility/LMP and every
eval term add evaluate() calls). Fix: give each engine a node budget proportional to its own speed.
- `tools/bench.py --nps-only` prints nodes/s at depth 5 (fresh import, 8 positions) for given flags.
- `tools/sprt.py --nodes N --nps-scale` (and farm.py): measure both engines' nodes/s with their
  options on the same machine, give the slower one `N * (its nps / faster nps)`, print both budgets.
  fastchess takes per-engine `nodes=`.
- Result: equal thinking TIME per move like the arena, zero timing noise, no time losses, every
  vCPU usable, results reproducible. Use it for all screens; confirm at st 0.25 on Linux (Actions).

## D. Timed tests only on clean Linux
No more timed SPRTs on the Mac while it loses ~2.7% of games on time (a stuck process eats a core).
Timed confirmations run on Actions runners at concurrency 2 per 4-vCPU runner.

## Then
Re-run, as nps-scaled node screens with [0, 20] bounds: NMP, row 2 (each of RFP, FUT, LMP also
alone, so we learn which part hurts if the bundle fails), PVS. B2 re-runs 3a-3e the same way
(A2 owns that). Report the A/A results and the audit table first (max 15 lines).
