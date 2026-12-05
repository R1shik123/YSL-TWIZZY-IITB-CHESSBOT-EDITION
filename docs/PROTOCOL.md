# Feature protocol v2: FIT BEFORE TEST (5 Dec, replaces "implement, then SPRT")

Why: textbook features arrive with settings tuned for C engines at depth 15-30. We search 3-6 plies in
Python with our own evaluation. Testing them unfitted wasted farm hours (LMP, PVS, RFP on the old eval).
From now on no feature reaches a game test before it has been fitted to OUR conditions.

1. MEASURE (architect, sandbox): the statistics the feature depends on, in our engine: eval error per
   depth (calibration), where cutoffs happen in the move list, node counts per depth, cost per node,
   how often the feature would fire. Output: a design with parameters derived from the numbers.
2. FIT (builder, no games): bench (nodes/s and time to depth), tactics at fixed nodes (WAC + our own
   mistakes.epd + the king-danger positions from lichess losses). Sweep the feature's parameters on
   these and pick the best setting. Parameters that need games are fitted by game SPSA (p1-13).
3. GATE: only a setting that keeps bench speed within its cost, keeps WAC within noise and improves
   or keeps our mistakes.epd goes to a timed SPRT on the farm (ts2, holdout starts; [0, 20], or [0, 10]
   for promising-but-undecided changes). Otherwise back to 1 with the data.
4. DECIDE: the SPRT is the only keep/drop judge. A failed SPRT sends the feature back to 1 with what we
   learned; never re-run the same setting.
5. JOINT TUNE: after features land, overnight SPSA in real games retunes all parameters together.
The accuracy oracle (tools/oracle.py) is retired as a fitting tool (D1-067): it failed validation twice
(5 Dec timed; 6 Dec deterministic, spread >= 5: A4-A8 and RFP not significant, LMR+IIR in the wrong
direction). It may still flag catastrophes (LMP came out clearly worse both times).
