# p2-01 Tuning and measurement tools (P2-0 + P2-1 of docs/prompts/B2.md)

Owner: B2      Flag / constants: none in bot.py (tools/ only)      Depends on: nothing (v2 not needed)
Evidence: Grant 2020, "Evaluation & Tuning in Chess Engines" (Ethereal, github.com/AndyGrant/Ethereal
Tuning.pdf), sections 1.2-1.4, 2.1-2.5, 3.8, 4.1-4.6: evaluation = linear weights x traced coefficients
(white minus black), phase interpolation, nonlinear king safety on top of a linear sum, scale factor
for special endgames, positions with scale 0 removed, sparse "only non-zero coefficients" storage,
K found by scanning, full-batch AdaGrad; all linear terms retuned = about +10 Elo even for Ethereal.
Ethereal also found that many positions from the same game make a worse dataset, and that mixing
Fischer Random positions helped. FEATURES.md T1. Texel original (Osterlund): MSE of sigmoid vs result.

## Exact behaviour

### P2-0 environment
As docs/prompts/B2.md. `tools/cloud_setup.sh` (Ubuntu): reads the token ONLY from `$GH_TOKEN`, clones with
`git -c "http.https://github.com/.extraheader=AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)" clone ...`,
defines a `gitauth` shell function that adds the same `-c` for pull/push. MUST NOT put the token in the
remote URL, a file, `.git/config`, shell history (`set +o history` around it) or output (no `set -x`).

### tools/features.py (the tracing evaluation)
- Canonical weight names (B2 uses the same names for bot.py's W table in p2-02). Every weight is one
  index; MG and EG are separate indices. Defaults = BUILD_SPEC Appendix A numbers.
  | group | names | count |
  |---|---|---|
  | material | `MAT_MG[P..Q]`, `MAT_EG[P..Q]` | 10 |
  | PST | `PST_MG[pt][s]`, `PST_EG[pt][s]`, pt = P..K, s = white-relative square (black: `sq ^ 56`), defaults from the A2 formulas | 768 |
  | tempo | `TEMPO` (untapered, + for the side to move) | 1 |
  | A4 | `DOUBLED_MG/EG`, `ISOLATED_MG/EG`, `PASSED_MG[rr]`, `PASSED_EG[rr]` rr = 1..6 | 16 |
  | A5 | `MOB_MG[N,B,R,Q]`, `MOB_EG[N,B,R,Q]` (coefficient = sum of `mob - CENTER[pt]`) | 8 |
  | A6 | `SHELTER_PAWN_MG`, `SHELTER_OPEN_MG` | 2 |
  | A7 | `BISHOP_PAIR_MG/EG`, `ROOK_OPEN_MG/EG`, `ROOK_SEMI_MG/EG`, `UNDEVELOPED_MG` | 7 |
- Not tuned by Texel, returned as a per-position white-view `offset`: the A5 king-attack penalty
  (KA, the >= 2 attackers rule, the 500 cap: nonlinear, later SPSA or Ethereal's "safety" method),
  and the A8 mop-up term. `CENTER[pt]` stays a fixed constant.
- `trace(board, sections) -> (cols, mg_vals, eg_vals, phase, offset, fade, drop)`: sparse lists of the
  non-zero white-minus-black coefficients; `phase` per A1; `fade = (120 - hmc) / 100` if hmc > 20 else 1;
  `drop = True` when the A8 cannot-win rule fires (scale 0: Grant 3.8 removes such positions).
  `sections` = set of {"A4", "A5", "A6", "A7", "A8"}; A1-A3 + tempo always on.
- `exact_eval(board, W, sections) -> int`: recomputes the bot's integer evaluation from W and the trace
  with the bot's exact arithmetic and order (A1 taper, A8 on the white-view score, side flip,
  then + TEMPO). Side to move's view. Divisions round TOWARD ZERO, as v2's evaluate does
  (`s // d if s >= 0 else -(-s // d)`), so mirrored positions score exactly opposite; the same rule
  applies to the A8 fifty-move fade when B2 implements it (amended 4 Dec after the v2 review).
- `sample_positions(n, seed) -> list[Board]`: deterministic chess960 playouts from
  `tools/books/chess960.epd`: at each ply a capture with probability 0.5 if one exists, else a random
  legal move; stop at a random ply in [6, 120]; skip positions with no legal moves. Same list every run.

### tools/tune.py (Texel)
- Input: datagen CSVs. Board from FEN with `chess960=True`. Drop rows with `drop`, rows whose side to
  move is in check, and (`--drop-hanging`, default on) rows where the side to move has a legal capture
  of a piece worth more than the capturer (P1 N3 B3 R5 Q9) or of a piece the opponent does not defend
  (`not board.is_attacked_by(not board.turn, to)`): quiet-enough without a qsearch.
- Label: `y = lam * result + (1 - lam) * sigmoid(K * score)`, `--lam` default 0.5 (score missing ->
  result). sigmoid base e (Grant 2.3), white's view.
- Matrix: COO arrays (row, col, val) with val already multiplied by `phase/24` (MG) or `(24-phase)/24`
  (EG) and by `fade`; TEMPO's val = +1 / -1 unfaded. Prediction `E = offset + bincount(row, val * w[col])`;
  gradient `bincount(col, val * g[row])`. numpy only. Cache the matrix as `runs/coef-<sha1 of inputs>.npz`.
- K: scan as Grant 4.4 (range [0, 0.05] per cp, 10 refinements) on the starting weights with `lam = 1`; then fixed.
- Optimiser: full batch Adam (lr 1.0 cp, betas 0.9/0.999), `--epochs` 3000; loss = MSE (L1 failed for
  Ethereal, 2.4). `--freeze mat` default (material fixed: TEAM.md, Bingoat lesson). `--pst-sym` default
  on: tie square s with its file mirror `s ^ 7` (halves PST weights; Chess960 castling still lands on c/g).
- Holdout: 10% split BY GAME (hash of the `game` column; positions of one game never in both sets).
  Every 100 epochs print one line: epoch, train loss, holdout loss, holdout MSE vs result alone.
  Early stop: holdout loss not improved for 300 epochs; keep the best-holdout weights.
- Output: `runs/tune-<stamp>.py` with the weights as Python literals (name -> value, ints), plus at
  most 12 printed lines: K, n train/holdout, holdout loss before/after, the 8 largest changes.
- `--check BOT`: `exact_eval(board, W_of_BOT, sections_of_BOT) == BOT.evaluate(board)` on
  `sample_positions(2000, 1)`; W and sections come from the bot's W table / `USE_EVAL_*` flags when
  present, else Appendix A defaults with A1-A3 (what v2 has). Prints mismatches (max 5) and exits 1.
- `--selftest`: perturb the defaults (PST +/- up to 20, equal for s and `s ^ 7`, mobility x 1.5, A4 x 0.5), label
  `sample_positions(30000, 2)` with `sigmoid(K * E_perturbed)`, tune from the defaults: must print
  holdout loss down and correlation >= 0.9 between recovered and true changes on weights with
  >= 500 non-zero rows.

### tools/eval_bench.py
`python tools/eval_bench.py [--bot PATH] [--n 2000]`: import the bot, time `evaluate` over
`sample_positions(n, 1)` with `perf_counter`; one line: `evaluate: cold X.X us/call, warm Y.Y us/call
(median of passes 2-5), n=2000, bot=PATH`. Warm matters once the pawn hash exists (~95% hits, Vrzina).
This is the speed number PLAN.md calls "bench.py --eval" (B1 may call it from bench.py).

### tools/datagen.py extract (small change)
Add two CSV columns after `score`: `game` (running index unique across all input files) and `ply`.
Old 3-column CSVs still load in tune.py (position split + a warning).

## Must not
Touch my_bot/bot.py, core/, kit files, tools/bench.py. Read or print whole CSVs/PGNs. Generate any
Stockfish-labelled data (organisers' answer pending): datagen runs use `--engine my_bot` only.

## Acceptance
- `python tools/tune.py --selftest`: passes (numbers in the report).
- `exact_eval(b) == exact_eval(b.mirror())` with all sections on, on `sample_positions(2000, 1)`.
- `python tools/tune.py --check my_bot` on the v0 skeleton reports mismatches (expected: material only);
  on v2 (when it lands): 0 mismatches.
- `python tools/eval_bench.py --bot versions/v0_skeleton.py`: number reported.
- `python tools/check_bot.py`: 0 FAIL (unchanged bot).

## Report (max 10 lines)
commit, selftest line (K, holdout before/after, correlation), mirror check, eval_bench cold/warm on the
skeleton, features.py trace speed (us/position), problems.
