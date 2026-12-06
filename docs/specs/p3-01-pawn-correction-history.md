# p3-01 Pawn correction history (USE_CORR)

Lane: P1 (A1 decides, B1 builds). Written by A3 at A1's request (6 Dec). cc A2: this changes what
`static` means to the search (section "For A2").
Flags / constants: `USE_CORR = False`, `CORR_BITS = 14`, `CORR_GRAIN = 256`, `CORR_DIFF_CAP = 400`,
CLOP: `CORR_WMAX = 128`, `CORR_LIMIT = 64`, `CORR_PCT = 100`.
Depends on: main e449d1d (TT caches the static eval; SEE, QS checks, aspiration on).
Python cost: one tuple hash + one list read per negamax node; one update per finished node.

## Idea
evaluate() is hand-written and its errors are partly systematic for a given pawn structure. While
searching, keep for each (side to move, pawn structure) a moving average of "search result minus
evaluate()", and add it to the static eval that RFP, futility and null move decide on. evaluate()
itself does not change. A1's p1-11 calibration measured the deep-minus-static spread at 94-131 cp
at depths 1-4 (D1-041); the structural part of that error is what this table learns.

## Sources
1. Chess Programming Wiki, "Static Evaluation Correction History"
   (https://www.chessprogramming.org/Static_Evaluation_Correction_History): first in Caissa
   (Oct 2023); the four update conditions used below; two update styles (exponential moving
   average, as in Alexandria, with weight min(d*d + 2d + 1, 128); history gravity, as in
   Stockfish); how each is applied; gains grow with longer searches.
2. Stockfish PR #4950, "Introduce static evaluation correction history" (Vizvezdenec, Jan 2024,
   https://github.com/official-stockfish/Stockfish/pull/4950): idea from Caissa; skips fail highs
   whose move is a capture; update grows with (best - static) and linearly with depth; updates
   and the applied correction are capped; passed STC and LTC.
3. Talkchess, "What is modern chess programming about?" (Viz, 29 Apr 2024,
   https://talkchess.com/viewtopic.php?p=963416): the idea comes from Caissa's author; the index is
   the low bits of the pawn hash key; Stockfish's version differs in detail from other engines.
4. Stockfish PR #5598, "Introduce Various Correction Histories" (Shawn Xu, Sep 2024,
   https://github.com/official-stockfish/Stockfish/pull/5598): minor, major and non-pawn tables.
   Later extensions, not in this spec.
5. Bingoat (ours; ideas only, it is on the Dolos list): pawn-keyed moving average, weight
   min(depth + 1, 16) / 256, same bound filter.

## Exact behaviour

### Table and key (SEARCH tables, next to HISTORY)
- `CORR = [[0] * (1 << CORR_BITS) for _ in (0, 1)]`, read as `CORR[board.turn][cidx]`.
- `cidx = hash((board.pawns & board.occupied_co[chess.WHITE],
               board.pawns & board.occupied_co[chess.BLACK])) & CORR_MASK`:
  the same `(wp, bp)` tuple that keys EVALUATION's PAWN_HASH, computed from the board in SEARCH (no
  dependency on evaluation internals). Python does not randomise int/tuple hashes: bench stays
  deterministic.
- Entries are ints in 1/CORR_GRAIN cp. 2 x 16384 entries, about 1 MB worst case.
- Kept for the whole game (module global, like the TT); no aging between moves (the moving average
  forgets on its own). A new game is a new process, so the table starts empty.
- Only when `STANDARD` and `clock_ok` (halfmove clock <= 20, the TT eval-cache rule): no read and no
  update in generic rules mode, and the correction never fights the 50-move fade inside evaluate().

### Applying (negamax only)
In the static-eval block, right after `static = entry[6]` / `static = evaluate(board)`:
```python
raw = static                      # the TT keeps caching this (DEBUG_TT_EVAL compares it to evaluate())
corr_on = USE_CORR and STANDARD and clock_ok and not in_check
if corr_on:
    cidx = hash((board.pawns & board.occupied_co[chess.WHITE],
                 board.pawns & board.occupied_co[chess.BLACK])) & CORR_MASK
    c = CORR[board.turn][cidx] * CORR_PCT // 100     # integer, then round toward zero below
    c = c // CORR_GRAIN if c >= 0 else -(-c // CORR_GRAIN)
    static = max(-MATE_BOUND + 1, min(MATE_BOUND - 1, raw + c))
STATIC[ply] = static
```
(Write the first division toward zero as well: D-007, no `//` on negative numbers.)
- Corrected `static` feeds: `STATIC[ply]` and `improving`; RFP (condition and returned value);
  razoring (USE_RAZOR); the null-move condition `static >= beta`; futility `static + margin <= alpha`.
- Unchanged: the TT entry stores `raw` (change `static if clock_ok and not in_check else None` to
  `raw if ...`); qsearch stand-pat (a later flag, USE_CORR_QS, separate test); evaluate() and every
  eval tool; the root and the draw guard.

### Updating (end of negamax, beside the TT store)
In the move loop, next to `best_move = enc(m)`, also set `best_tactical = not quiet`. After the loop,
with `flag` computed as now:
```python
if (corr_on and abs(best) < MATE_BOUND
        and not (flag != UPPER and best_tactical)    # best move quiet (UPPER nodes have no real best move)
        and not (flag == LOWER and best <= static)   # a lower bound below our eval says nothing
        and not (flag == UPPER and best >= static)): # an upper bound above our eval says nothing
    diff = max(-CORR_DIFF_CAP, min(CORR_DIFF_CAP, best - raw))
    w = min((depth + 1) * (depth + 1), CORR_WMAX)    # out of 256
    row = CORR[board.turn]
    e = row[cidx]
    step = (diff * CORR_GRAIN - e) * w               # then divide by 256 toward zero
    e += step // 256 if step >= 0 else -(-step // 256)
    row[cidx] = max(-CORR_LIMIT * CORR_GRAIN, min(CORR_LIMIT * CORR_GRAIN, e))
```
- Only nodes that finished their move loop update. Early returns (TT cutoff, RFP, razoring, null
  move, mate distance, draws) never do, and neither does `_root`.
- The filter compares `best` with the CORRECTED `static`; the step uses the RAW eval
  (`diff = best - raw`). The table is a moving average of (search - evaluate()); averaging the
  residual against the corrected value instead would settle at half the true error.
- `CORR_DIFF_CAP` (400, fixed): one tactical line can't drag a structure's average.
- `depth` is the node's depth after IIR. Weight: depth 1 = 4/256, depth 3 = 16/256, depth 7 = 64/256,
  then capped by CORR_WMAX.

### Parameters for CLOP (in order of expected sensitivity)
1. `CORR_WMAX` (learning rate cap), 32..256, default 128.
2. `CORR_LIMIT` (largest correction, cp), 24..160, default 64.
3. `CORR_PCT` (share of the stored correction applied), 50..150, default 100. Optional; drop it if
   games are scarce.
Fixed: CORR_BITS 14, CORR_GRAIN 256, CORR_DIFF_CAP 400.

## Must not
- Change evaluate(), or store the corrected value in the TT.
- Read or write the table in qsearch, at the root, in generic rules mode, or when the halfmove clock
  is above 20.
- Use `//` on a negative number (D-007).
- Copy code from public engines (Dolos): the formulas are textbook (sources 1-2); write our own.

## Acceptance
- USE_CORR=0: bench node count unchanged; check_bot 0 FAIL.
- USE_CORR=1: check_bot 0 FAIL; a DEBUG_TT_EVAL bench run raises nothing (the TT still caches the
  raw eval); after bench, every |entry| <= CORR_LIMIT * CORR_GRAIN, and report how many are non-zero.
- Speed: nodes/s within 2% of main (tools/bench.py).
- WAC gate (tools/epd_test.py, 10k nodes): no drop of more than 3 solved positions against main.
- Then A1's timed SPRT against main, with the CLOP of the three parameters in parallel.

## Report (max 8 lines)
commit; bench off/on; nodes/s; WAC; non-zero entries and max |entry| after bench; SPRT result.

## For A2 (cc)
- evaluate() and all eval tools (tune.py, eval_bench.py, eval_bias.py) are untouched.
- The search's `static` becomes evaluate() plus a learned bias per pawn structure. Margins
  calibrated on raw evaluate() (p1-11 RFP/FUT/razor tables) should be re-measured after the merge:
  the deep-minus-static spread they are built on should shrink.
- Labels that blend in our search score (D-003) shift slightly once this is on. No action unless a
  later relabel is compared against older data.

## Amendment 1 (A1's additions, 6 Dec)
- Key: reuse PAWN_HASH's key, the `(wp, bp)` tuple: `cidx = hash(pk) & CORR_MASK`, with pk built once
  per node (or taken from evaluate() if B1 exposes it there).
- Never update from a clock-aborted search: the update stays after the move loop, outside any
  try/finally, so OutOfTime unwinds past it. Never update on mate scores (`abs(best) < MATE_BOUND`).
- The corrected static stays inside the mate bounds (the clamp in "Applying").
- Size budget: at most 1.2 KB of bot.py for this spec (B1 deletes rejected code first).

## Later (not this spec)
QS stand-pat correction (USE_CORR_QS); material and non-pawn tables (sources 2 and 4); the size of
the correction as a "complexity" signal for LMR or RFP (source 1, "Additional uses").
