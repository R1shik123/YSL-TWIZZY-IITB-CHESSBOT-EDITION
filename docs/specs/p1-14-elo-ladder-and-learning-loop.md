# p1-14 Where are we really? Stockfish Elo ladder + the self-play learning loop

Owner: B1 (farm), A2/B2 for the eval half of the loop.

## 1. Elo ladder (the WhatsApp idea, done efficiently)
Instead of a binary search, play 4 Stockfish anchors in parallel on the farm, our bot timed st 0.25
(ts2 margin), Stockfish at half that (the kit's practice convention), plain Chess960 starts:
UCI_Elo 1400, 1600, 1800, 2000 (Threads 1, Hash 16), ~300 games each. Fit a logistic curve
score(E) = 1 / (1 + 10^((E - R) / 400)) over the four points -> our rating R +/- 95% in
"Stockfish-UCI_Elo units". The kit says house level 3 ~ Stockfish 1500, so R tells us roughly where
we stand against the Round 1 ladder. Re-run at every milestone (v4, v5, release) to track real progress.
Caveat: UCI_Elo is calibrated at long time controls in normal chess; use R for comparisons over time.

## 2. Self-play learning loop (what replaces "import a feature and hope")
Cycle (~6-8 h on the farm, 2-3 cycles before the deadline):
  a) DATA: every farm game is saved (--save-pgn); plus node-limited self-play from datagen.
  b) TRAIN (A2/B2): Texel on quiet positions; labels = game result blended with our own deeper search
     score (self-distillation: our engine at 2 s per position), which needs no outside engine.
  c) TUNE (B1): game-based SPSA (p1-13) on all search parameters with the new eval, timed ts2,
     ~8k pairs on the full farm: RFP_MARGIN, RFP_IMPROVING, NMP_BASE, NMP_DIV, FUT_MARGIN, LMR_BASE,
     LMR_DIV, LMR_SHALLOW, IIR_DEPTH, DELTA_MARGIN, CONTEMPT.
  d) CONFIRM: timed SPRT of the new best vs the previous best. Merge on H1.
  e) MEASURE: the Elo ladder (section 1).

## 3. Test bounds fix (why good small features "failed")
[0, 20] only accepts changes worth about +20 or more: a real +5 to +10 feature usually ends H0.
For features that measured positive but undecided, test [0, 10] (about 1-1.5 h on 32 runners), or
bundle 2-3 such changes and test the bundle (fishtest "union" practice).
