# p2-05 Eval-bias diagnostic: which of our evaluation terms are mis-weighted or missing?

Owner: B2      Flags / constants: none (tools/ only)      Depends on: analyze_games.py moves.csv (A1/B1, p1-09)
Why: A1's first analysis (6 games v3 vs stockfish1500 at 0.25 s): 77% of lost win chance in the middlegame,
72% from quiet moves, few blunders: an evaluation problem more than a search one. This tool measures,
on positions from our own games, how Stockfish's score relates to each family of our evaluation.
Diagnostics only (A1, user): it chooses what we fix and test; it never writes weights. Weights still come
from Texel on our own data (p2-03) or a hand change that passes a timed SPRT, until the organisers answer on
engine-labelled data (D-001). Method: the Texel tracing of p2-01 (Grant 2020), but with Stockfish's search
score as the target and one coefficient per term FAMILY, so a few thousand positions give tight intervals.

## Exact behaviour: tools/eval_bias.py
`python tools/eval_bias.py runs/analysis/*/moves.csv --bot my_bot [--max-abs 400] [--boot 200]`
1. Rows: every analysed position (`fen`, `cp_before`, `game`, `ply`, `result`); `cp_before` is Stockfish's
   score from the mover's view (check `cp_of` in analyze_games.py). Keep a row if: not in check, ply >= 16,
   `abs(cp_before) <= --max-abs`, no hanging capture for the side to move (tune.py's filter), not a mate.
2. Our side: sections = the bot's `USE_EVAL_*` flags, W = `bot.W`. For each row, `features.trace` gives the
   coefficients; turn them into FAMILY CONTRIBUTIONS in centipawns from the mover's view, tapered and faded
   exactly as the bot does (the family values must add up to `exact_eval` minus tempo within 1 cp of integer
   rounding; assert it on every row; skip rows where trace reports `drop`, the cannot-win rule):
   material (one column per piece type P..Q), PST (one column per piece type P..K), mobility (N, B, R, Q),
   king attack (the offset), passed, doubled, isolated, shelter, castling rights, bishop pair, rook open,
   rook semi-open, undeveloped, mop-up, tempo. A family the bot has switched off is a column of zeros: drop it.
3. Fit: `cp_before = b0 + sum_f m_f * contribution_f` by least squares (numpy lstsq). m_f = 1 means Stockfish
   agrees with our weight; 0.3 means the family is 3x too big; 2 means twice too small; negative means wrong sign.
   Bootstrap over GAMES (--boot 200) for 90% intervals. Also report the fit with ALL families tied
   (one global scale): it shows the overall scale of our eval against Stockfish's.
4. Missing knowledge: residual of fit 3 regressed, one at a time, on candidate terms we do not have
   (white minus black, mover's view; set-wise): pieces attacked by enemy pawns (N, B, R, Q counts), hanging
   pieces (attacked and undefended), rook on the 7th rank, knight outposts (defended by an own pawn, no enemy
   pawn can attack the square), own pawns on the bishop's colour per bishop, king distance to the most
   advanced passed pawn (own minus enemy, endgames only), queen within 2 squares of the enemy king zone.
   Report slope (cp per unit) with its bootstrap interval and the share of residual variance it explains.
5. Breakdowns of the residual mean (cp, interval): by phase bucket (24-17, 16-9, 8-0) and by material
   balance class (equal, minor up, exchange up, pawn up, other).

## Output (<= 25 lines)
n games / positions kept; global scale; table family -> m_f [90% interval], sorted by |1 - m_f| / width;
candidates sorted by variance explained; the two breakdowns; then `runs/eval_bias-<stamp>.csv` with
everything. A2 reads it and turns it into specs (weight fixes go through Texel or timed SPRTs).

## Must not
Change bot.py or W. Write any Stockfish number into the bot or into tune.py's training data (D-001).
Print row-level data.

## Acceptance
- Sum check holds on every kept row (families add up to exact_eval - tempo within 1 cp, mover's view).
- Selftest `--selftest`: replace `cp_before` by `exact_eval` with mobility doubled and PST of knights
  halved (computed by features.py): the fit must recover m_mobility ~ 2.0 and m_PST_N ~ 0.5 (within 0.1),
  every other family ~ 1.0.
- Run on B1's ~300-game moves.csv (p1-09) as soon as it exists; before that on A1's 6-game sample (smoke).

## Report (max 10 lines)
commit, selftest numbers, n positions, global scale, the 5 families furthest from 1, the top 3 candidates.
