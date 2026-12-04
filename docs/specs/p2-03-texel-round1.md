# p2-03 Relabel tool and Texel round 1 (T1)

Owner: B2      Flags / constants: `W` values only      Depends on: p2-02 (all flags built), D1 data
Evidence: Grant 2020 section 2.2: Ethereal samples ~10 positions per self-play game, then labels them
from a much deeper search than the game used ("the conversion to a quiet state appears more important
than the WDL result precision"); retuning all linear terms = +10 Elo even in Ethereal. Veness et al.
2009: fitting the static evaluation to search values (RootStrap) learns; fitting to deeper search is the
point of bootstrapping ("a search of depth k with the new heuristic ~ depth k + D with the old").
FEATURES.md T1. Ablations (talkchess, Cichy, 20k games): passed pawns +129, mobility +47, king safety +41,
pawn structure +39: the terms we add are where the Elo is, if their weights are right.

## Exact behaviour

### tools/relabel.py
`python tools/relabel.py data/d1.csv --bot my_bot --nodes 8000 --workers <logical cores - 1> --out data/d1_r.csv`
- Reads extract CSVs (fen,result,score,game,ply). Each worker process imports the bot once, sets
  `bot.NODE_LIMIT = nodes`, and per row: `board = chess.Board(fen, chess960=True)`;
  `result = {"move": first legal}`; `bot.search(board, list(board.legal_moves), result, inf, inf)` inside
  `try/except bot.OutOfTime`; `s = result.get("score")` is the side to move's score of the last COMPLETED
  iteration (bot.py `_iterate`); convert to white's view. Mates (`abs(s) >= bot.MATE_BOUND`) and missing
  scores -> empty score. Before each row reset the search state the way bench_search does, from the tool
  (`bot.TT[:] = [None] * bot.TT_SIZE`, killers to 0, history to 0): labels are then independent of row
  order and worker assignment (~1 ms per row against ~150 ms of search).
- Output: same columns, `score` replaced, old value kept as `score_game`; add `depth`. Order of rows kept
  (chunked map, `imap` with chunksize 64). Progress: one line per 10,000 rows. Resumable: if `--out` exists,
  skip the rows already written.
- tune.py ignores unknown columns (check; it reads by name).

### Round 1 procedure (run when the p2-02 node screens are done)
1. `datagen.py extract data/d1.pgn --per-game 10 --skip-plies 8 --out data/d1.csv` (D1 stopped or not: only
   finished games are read).
2. Relabel with main's best version (after B1's latest merged bundle), 8000 nodes. Estimate first on 2,000 rows
   and report rows/hour; if the full set needs > 3 hours on laptop 2, relabel 100,000 rows, or use the cloud box.
3. Tune three candidates on the same split (seed 1), all with `--freeze mat --pst-sym` (P, N, B, Q tied):
   C1 `--sections A4,A5,A6,A7,A8 --lam 0.5`; C2 same with `--lam 1.0` (results only);
   C3 `--sections <only the flags that passed their node screen> --lam 0.5`.
4. Overfitting gate before any game is played, per candidate: holdout loss must fall, and the holdout
   "vs result" MSE must not rise; no non-material weight beyond +/-250; report train - holdout gap. A
   candidate failing the gate is dropped.
5. Each surviving candidate -> `W` literal in CONSTANTS: EVAL (replace `_seed_weights()` use with the dict),
   flags as the candidate's sections, `tune.py --check my_bot --sections <same>` 2000/2000.
   Weight changes keep the cost per node, so the node SPRT is a valid decision (D1-005):
   `python tools/sprt.py --b runs/base.py --nodes 3000 --adjudicate --elo1 10` (base = main). Best H1 wins.
   If its sections add flags that were off on main, also the time test of p2-02 amendment step 3.
6. Merge the winner; CHANGELOG line with candidate id, K, holdout before/after, SPRT line(s).

## Must not
Use Stockfish or any external labels (D-001). Tune material (`--freeze mat` stays). Merge a candidate on
holdout loss alone: only an SPRT merges. Print rows.

## Acceptance
relabel.py on 200 rows twice gives the same scores (determinism at a node limit); tune --check 2000/2000
for the merged W; SPRT H1.

## Report (max 10 lines)
rows used, relabel rows/hour, per candidate: K, holdout before -> after, vs-result before -> after, gap,
largest 5 changes, SPRT line; what merged.
