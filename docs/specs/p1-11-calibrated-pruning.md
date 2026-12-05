# p1-11 Data-driven pruning margins (ProbCut-style) + three ordering ideas

Owner: B1. Tests: timed st 0.25, ts2 protocol (scaled margin), [0, 20], one flag at a time.

## Why (A1 research + measurement)
- Jiang & Buro, "First Experimental Results of ProbCut Applied to Chess" (read in full): a deep
  search result v_d is modelled as a*v_shallow + b + e with error sigma from linear regression over
  thousands of positions; prune when the shallow value clears the bound by a multiple of sigma.
  sigma is larger in middlegames than endgames, and null move beats ProbCut at small heights,
  so we don't add ProbCut itself; we use its METHOD to set our margins.
- A1 calibration on 193 positions from our real games (plain alpha-beta + qsearch as the oracle):
  | depth | fit | sigma | (v_d - static) 5% / 10% / 90% / 95% |
  |---|---|---|---|
  | 1 | 1.00*static + 16 | 94 | -94 / -23 / +111 / +197 |
  | 2 | 1.03*static + 23 | 103 | -125 / -29 / +127 / +211 |
  | 3 | 1.06*static + 18 | 114 | -135 / -50 / +140 / +295 |
  | 4 | 1.10*static + 32 | 131 | -138 / -79 / +168 / +296 |
  The spread barely grows with depth, so margins linear in depth are wrong at both ends:
  RFP 90*d (minus 40 when improving = 50 cp at depth 1) is too aggressive at depth 1 (about 1 in 10
  cuts wrong) and needlessly timid at depth >= 3; futility 120*d is too aggressive at depth 1
  (95% quantile 197) and timid at depth 3.


## UPDATE 5 Dec: recalibrated on the NEW evaluation (main with A4-A8 on, 174 positions)
| depth | fit | sigma | (v_d - static) 5% / 10% / 90% / 95% |
|---|---|---|---|
| 1 | 1.01*static + 28 | 112 | -71 / -29 / +114 / +222 |
| 2 | 1.08*static + 35 | 129 | -111 / -48 / +137 / +306 |
| 3 | 1.13*static + 31 | 138 | -116 / -74 / +180 / +302 |
| 4 | 1.15*static + 43 | 154 | -134 / -71 / +186 / +327 |
The downside tail (RFP) got slightly tighter, the upside tail (futility, razoring) wider. USE THESE:
RFP_M1..RFP_M6 = 90, 120, 130, 140, 150, 160; FUT_M1..FUT_M3 = 220, 300, 310;
RAZOR_M1, RAZOR_M2 = 220, 300. (The tables above in section 1 were for the old evaluation.)

## 1. Calibrated margins (USE_RFP_TABLE, USE_FUT_TABLE; tunables per depth for SPSA later)
- RFP margin by depth (no `improving` adjustment): RFP_M1..RFP_M6 = 110, 130, 140, 150, 165, 180.
- Futility margin by depth: FUT_M1..FUT_M3 = 200, 230, 300.
- Razoring (USE_RAZOR, new): non-PV, not in check, depth <= 2, static + RAZOR_M[d] <= alpha
  (RAZOR_M1 = 200, RAZOR_M2 = 300): return qsearch(alpha, beta) result if it is still <= alpha.
Tests in order: (a) v3 with RFP table vs main; (b) FUT table vs main; (c) razoring vs main.
Also re-run the RFP ablation idea on top: if (a) is H1 the ablation is moot.

## 2. Threat-aware quiet ordering (USE_THREAT_ORDER)
Our game analysis shows losses come mostly from quiet moves. Demote (order after all other quiets)
any quiet move whose destination is attacked by an enemy pawn while the mover is a piece, or by an
enemy piece of lower value (`board.attackers_mask(not turn, to)` intersected with cheaper types).
One bitboard test per quiet, no SEE call. Better ordering = more cutoffs and safer pruning.

## 3. Continuation history, 1 ply (USE_CONT_HIST)
CONT[prev_piece][prev_to][piece][to] (6 x 64 x 6 x 64 ints, built once), updated with the same
bonus/malus as HISTORY on quiet cutoffs, added to the history score in order_moves. It is the
cheapest strong ordering signal after killers in modern engines.

## 4. Countermove (USE_CM, already coded): test after 2-3.

Report per test: SPRT line, bench nodes/nps, WAC 10k, mistakes.epd solve count.
