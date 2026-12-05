# Feature protocol v2: FIT BEFORE TEST (5 Dec, replaces "implement, then SPRT")

Why: textbook features arrive with settings tuned for C engines at depth 15-30. We search 3-6 plies in
Python with our own evaluation. Testing them unfitted wasted farm hours (LMP, PVS, RFP on the old eval).
From now on no feature reaches a game test before it has been fitted to OUR conditions.

1. MEASURE (architect, sandbox): the statistics the feature depends on, in our engine: eval error per
   depth (calibration), where cutoffs happen in the move list, node counts per depth, cost per node,
   how often the feature would fire. Output: a design with parameters derived from the numbers.
2. FIT (builder, no games): tools/oracle.py scores the bot at the real 0.25 s limit on ~1500 real
   positions from our games, where Stockfish has scored every legal move once. Sweep or SPSA the
   feature's parameters on the oracle (paired comparison, minutes per setting), plus bench (time to
   depth) and tactics (WAC + our mistakes.epd). Pick the best setting.
3. GATE: only a setting that beats the baseline on the oracle (A - B < 0 with its 95% interval) and
   keeps tactics goes to a timed SPRT on the farm ([0, 20], ts2). Otherwise back to 1 with the data.
4. DECIDE: the SPRT is the only keep/drop judge. A failed SPRT sends the feature back to 1 with what we
   learned; never re-run the same setting.
5. JOINT TUNE: after features land, overnight SPSA in real games retunes all parameters together.
The oracle itself must first rank known results correctly (A4-A8 on vs off: big gain; RFP on vs off
on the new eval: gain; LMP on: big loss). If it can't, we fix the oracle before using it.
