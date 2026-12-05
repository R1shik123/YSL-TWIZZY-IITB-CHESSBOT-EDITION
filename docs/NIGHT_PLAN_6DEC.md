# Night plan, 6 Dec: learning options evaluated, and B1's overnight run (A1)

Based on the five papers read in full for docs/research/LEARNING_LOOP_METHODS.md (same topic).

## Options evaluated
| option | what it learns | tonight? | why |
|---|---|---|---|
| SPSA, search parameters (games) | margins, reductions, contempt | YES, #1 | proven for games (Kocsis; fishtest); farm is idle-rich; fixes imported settings |
| SPSA, eval scalars (games) | weight of whole eval terms | YES, #2 | needs integer scale constants (percent, default 100 = bench identical) |
| Texel round 2 (supervised, Stockfish labels, tree-sampled positions) | every eval weight | YES (A2) | biggest expected gain; TreeStrap sampling + regularisation |
| Oracle (move-score) as SPSA stage 1 | search parameters fast | VALIDATE only | Kocsis: move-score beat game results; ours failed v1, v2 must validate first |
| Lichess sparring | diverse opponents -> data | YES (B1, prompt v2) | KnightCap: diverse online opponents >> self-play |
| TreeStrap online (weights updated while playing) | eval weights | NO | offline Texel on tree samples gets most of it with no engine changes |
| TD-Leaf / TD(lambda) | eval weights | NO | TreeStrap paper: TD-Leaf far behind (1068 vs 2157) |
| Bayesian optimisation / CMA-ES | parameters | NO | no evidence it beats SPSA here; SPSA tooling exists |
| Neural networks | eval | NO | banned |

## SPSA protocol (both runs)
- Pinned commit = current main after speed 1/3/4 merge. Timed st 0.25, ts2 margin, 2 games per runner,
  no adjudication, --save-pgn (every game becomes training data).
- Perturbations: one +/-1 Bernoulli vector per game pair (preferred) or per shard if per-pair launch
  overhead is too high; never one per wave.
- Half the pairs theta+ vs theta-; half theta+ and theta- each vs the same pool opponent on the same
  start and colours (pool: Stockfish 1400/1600/1800/2000, versions/v3.py, versions/v4.py).
- Starts 0-719 only; 720-959 reserved for confirmation and the ladder.
- Gains: fishtest-style c_end / r_end per parameter (Spall exponents 0.602 / 0.101), c_end = one
  meaningful step. Integers are rounded when applied.
- #1 parameters: RFP_MARGIN, RFP_IMPROVING, NMP_BASE, NMP_DIV, FUT_MARGIN, LMR_BASE, LMR_DIV,
  LMR_SHALLOW, IIR_DEPTH, DELTA_MARGIN, CONTEMPT. ~8k pairs.
- #2 parameters: new integer percent scales EVAL_SCALE_MOB, EVAL_SCALE_KING, EVAL_SCALE_PAWNS,
  EVAL_SCALE_PASSED, EVAL_SCALE_SHELTER (100 = today's eval exactly) + TEMPO. ~6k pairs.
- Each run ends with a timed SPRT of the final values vs main on starts 720-959, [0, 10]. Merge on H1.

## Timeline (B1)
0:00 speed 1/3/4 verified + merged; ladder number reported; lichess bot started (2 runners or Mac).
0:30 SPSA #1 on all free runners (keep 4 for A2's Texel compute, 2 for lichess).
     Meanwhile on the Mac: oracle v2 rebuild (4000 positions, depth 12) + 5-check validation.
3:00 SPSA #1 confirmation SPRT (holdout starts). Meanwhile add the EVAL_SCALE_* constants (bench identical).
4:00 SPSA #2 (pinned to the merged result).
6:30 SPSA #2 confirmation SPRT.
7:30 Elo ladder on the final main (holdout starts); lichess analysis summary; morning report.
