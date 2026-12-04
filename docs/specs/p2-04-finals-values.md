# p2-04 Finals tools: fit_values.py (F1) and a variant-aware evaluation

Owner: B2      Flags / constants: `VARIANT_PRESETS` (dict), `KOTH_STEP = 40`, `CHECK_BONUS = 120`
Depends on: p2-02. Do it while SPRTs run (it uses no CPU until its own test).
Evidence: Fairy-Stockfish author, "Finding the value of pieces" (lichess blog): regress the game result on
the material difference plus a side-to-move term, logistic link, 100k positions, after dropping positions
whose last move changed material (captures, promotions). His chess fit: Q 9.82 R 4.93 B 3.28 N 3.16 P 1;
crazyhouse Q 3.94 R 3.05 N 1.73 B 1.69; atomic Q 5.57 R 2.72 B 1.92 N 1.53. The follow-up post splits by
phase with a piece count (17-32 opening/middlegame, 2-16 endgame) and notes that even a random evaluation
with a normal search gives sensible values, so our own self-play is a usable source. Pav 2025
(arXiv 2509.04691) does the same on Lichess human games for Chess960, atomic, antichess, horde.

## Exact behaviour

### tools/fit_values.py
- `gen NAME --games N --time 0.1 --workers <physical cores - 1> --out data/var_NAME.pgn`: writes
  `runs/fitbot.py` = my_bot/bot.py with `HARD_MARGIN = 0.03` (at 0.1 s the default 0.095 leaves 5 ms), then runs
  `tools/match.py --a runs/fitbot.py --b runs/fitbot.py --variant NAME --time 0.1 --games N --pgn OUT`.
  Time-based, so no duplicate games. `NAME = standard` must work too (that is the test).
- `fit PGN... [--board CLASS] [--split-phase] [--boot 200]`: replays each game on the variant's board class
  (`chess.variant.find_variant(header Variant)`, or `--board core.variants:Name` for a custom class);
  skips the first 8 plies, positions in check, and positions whose last move changed the material
  vector (board + pockets); samples at most 20 positions per game.
  Features per position, white minus black: counts of P, N, B, R, Q on the board plus in the pocket
  (`board.pockets[c].count(pt)` when the board has `pockets`), and +1/-1 for the side to move. With
  `--split-phase`, separate columns for positions with >= 17 pieces on the board (MG) and <= 16 (EG).
  Label: result from white's view (1, 0.5, 0). Fit: logistic regression with soft labels by Newton's method
  (numpy, <= 25 iterations, L2 1e-6), plus a bootstrap over GAMES for 95% intervals.
- Output (<= 12 lines): n games / positions; raw logit coefficients; values in centipawns two ways:
  pawn = 100 (ratios) and coefficient / K with K = tune.py's fitted K on D1 (`--k`; 0.0059 on A2's small test
  set). The second stays meaningful when the pawn value is near zero or negative, as in antichess; side-to-move value; intervals;
  then MAT_MG / MAT_EG lines ready for W.
- Test (before 13 Dec): `fit data/d1.pgn` (standard, from D1) must give N, B within 250-400, R 400-650,
  Q 750-1150 with pawn = 100; report the numbers. Then `gen atomic --games 200` smoke run, no crash.

### evaluate: variants (EVALUATION; BUILD_SPEC 4b's evaluate parts are B2's)
- Kind switch: at the top of evaluate, `if type(board) is not _EVAL_TYPE: _switch_eval(board)`, which
  caches `type(board)` and `board.uci_variant`, rebuilds the material+PST tables from W with the material
  replaced by `VARIANT_PRESETS.get(uci_variant)` when present, and sets module flags for the extras below.
  Standard boards never rebuild after the first call (one `type()` compare per call).
- `VARIANT_PRESETS = {"crazyhouse": (100, 173, 169, 305, 394), "atomic": (100, 153, 192, 272, 557)}`
  (MG = EG, ianfab's fits x100). Anything else uses W until fit_values gives numbers on 13 Dec.
- Pockets: when the board has `pockets`, add pocket material at the variant's MG/EG values.
- King of the hill: + KOTH_STEP x (enemy king centre distance - own king centre distance), MG and EG.
- Three-check: + CHECK_BONUS x checks given so far, from `board.remaining_checks` (3 - remaining of the
  side that receives checks).
- Every term that uses a king already guards `board.king(c) is None` (verify A5, A6, A8; antichess, atomic).
- Standard boards: --check 2000/2000 unchanged; eval_bench within +0.2 us of before.

## Must not
Touch SEARCH (B1 does 4b's search parts: variant end, no null move or pruning). Read core/ except
core/variants.py on 13 Dec. Use Fairy-Stockfish or any engine data for the fit (D-001) unless the organisers
say yes.

## Acceptance
- fit on D1 within the ranges above; bootstrap intervals printed.
- 500 positions from random playouts on each of chess.variant's Atomic, Crazyhouse, KingOfTheHill, ThreeCheck,
  Antichess, Horde boards (chess960 starts where the class allows): evaluate raises nothing, returns ints;
  `evaluate(b) == evaluate(b.mirror())` where `mirror()` is supported.
- `python tools/check_bot.py --long --variant atomic --time 1.0`: no new FAIL from evaluate.

## Report (max 8 lines)
commit, D1 fit (values and intervals), atomic smoke, variant symmetry results, eval_bench standard.
