# p1-13 Self-play tuning ("sparring") with SPSA on the farm, tonight

Owner: B1 (farm), with A2/B2 for the eval scalars. Why: most failures so far were PARAMETERS imported
from deep C engines, not bad ideas (RFP: -34 with textbook margins on the old eval, +30 on the new one).
Self-play tuning fits every parameter to OUR regime (Python, depth 3-6, our eval) at once. This is the
legal form of reinforcement learning here: the engine improves its own numbers by playing itself;
the result is plain numbers in bot.py (no network).

## Mechanics
- `tools/spsa.py --farm`: each SPSA iteration is one farm wave: all free runners (up to 32),
  theta+ vs theta- passed as --a-opt/--b-opt on the SAME file, timed st 0.25 with the ts2 scaled
  margin, plain Chess960 starts, 2 games per runner, no adjudication. Pairs per wave = shards x pairs
  per shard; k advances by the number of pairs; state saved after every wave (resumable).
- Budget: about 8k game pairs (~2-3 h on 32 runners). Then confirm the final theta: timed SPRT vs main,
  [0, 20]. Merge only on H1.

## Parameters (current names on main; c_end ~ 5-8% of range, r_end 0.002)
RFP_MARGIN 40-160, RFP_IMPROVING 0-80, NMP_BASE 1-4, NMP_DIV 2-8, FUT_MARGIN 60-300,
DELTA_MARGIN 80-400, CONTEMPT 0-40, TEMPO 0-40, plus (if B2 agrees, as UCI-visible scalars)
one overall scale for king-attack, mobility and passed pawns (0.5-1.5 each).
Do not tune flags; do not tune anything an SPRT is testing at the same time.

## Report (max 6 lines)
pairs played, final theta vs start, confirmation SPRT line.
