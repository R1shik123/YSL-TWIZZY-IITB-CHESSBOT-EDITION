# p2-02 Tool fixes from the p2-01 review, then Appendix A4-A8 in bot.py behind flags (E1-E9)

Owner: B2      Flags / constants: `W` (dict), `USE_EVAL_A4` .. `USE_EVAL_A8` (all False at first), `PAWN_HASH_MAX = 1 << 15`
Depends on: p2-01 (done, reviewed by A2 4 Dec: parity 2000/2000 on v2, mirror 0, selftest corr 0.971)
Evidence: features.py is the executable reference: every flag MUST match `exact_eval` exactly
(Grant 2020 4.1: "after running the evaluation, one should be able to recompute it from the coefficients").
Vrzina 2023: pawn hash ~95% hits, mobility = biggest eval gain after PSTs, shelter + castling only together.
A2 sandbox measurements (Python 3.12, chess 1.11.2, 1 core; compare ratios, not absolutes): v2 evaluate
3.9 us (5.6 us on middlegames); set-wise pawn terms 3.6 us uncached vs 17 us with per-pawn loops (0 mismatches
on 2000 positions); pawn-hash hit 0.3 us; mobility with python-chess's attack tables 3.9 us (6.9 middlegames)
vs 8.1 us (14.8) through `board.attacks_mask()` (0 mismatches).

## Part 0: tool fixes (do first, ~30 min, one commit)
1. tune.py `--pst-sym`: tie only P, N, B, Q (`PST_SQUARE` regex `[PNBQ]`). Kings and rooks castle to c/g and d/f
   in every Chess960 start, which are not file mirrors (c<->f, g<->b): tying K averages c1 with f1. (A2's spec error.)
2. tune.py `--sections A4,A5,...` (default: all): trace and tune only those sections; for `--check` it sets the
   loaded bot's `USE_EVAL_<s>` flags to exactly that set before comparing (so every flag combination is testable).
3. uci_bot.py: if the bot's score is beyond `bot.MATE_BOUND` (or >= 30000 when absent), send
   `score mate N` with `N = sign * ((bot.MATE - abs(score) + 1) // 2)` (`N = sign * 1` when MATE is absent),
   never `cp 0`; if the search left no score (forced move), send no `score` field. Today mates and forced
   moves reach datagen as score 0 labels (A2 reproduced: comments "0.00/0" in a +5.69 game).
4. `.gitignore`: add `data/` (datagen CSVs are not covered by `*.pgn`). (A2 did this already; just pull.)

## Part 1: start data campaign D1 in the background (laptop 2, right after Part 0)
`python tools/datagen.py gen --engine my_bot --nodes 3000 --games 20000 --concurrency <logical cores - 1> --seed 41 --out data/d1.pgn`
(main's datagen now plays 1 game per opening from the 11,520-position book: no duplicate games; v2 plays
~700 games/hour/core at 3000 nodes in A2's sandbox). Positions and results now; scores get relabelled later by
a stronger version (p2-03). Kill it before any time-based SPRT on laptop 2; `extract` reads complete games only.

## Part 2: evaluation in bot.py (EVALUATION and CONSTANTS: EVAL only)
- `W`: dict from the canonical names of `features.NAMES` to ints, defined in CONSTANTS: EVAL. Until the first
  Texel round it is filled at import from the A2 formulas (a `_seed_weights()` function, no literal tables), so it
  equals `features.W`. MAT_MG/MAT_EG/TEMPO stay as names in W. `_build_eval_tables()` builds the four
  material+PST tables (as v2) and binds every scalar weight to a module global used by evaluate; it also clears
  PAWN_HASH. Called once at import.
- Flags `USE_EVAL_A4` .. `USE_EVAL_A8 = False`. With all False, bench node count MUST equal main's (pure refactor).
- A4 + pawn hash: `PAWN_HASH = {}`, key `(wp, bp)`, value `(mg, eg, open_files, semi_w, semi_b)` white-view;
  `if len(PAWN_HASH) > PAWN_HASH_MAX: PAWN_HASH.clear()`. Set-wise (FULL = 2^64 - 1; files masks from chess):
  `nfill(x)`: x |= x<<8; x |= x<<16; x |= x<<32; & FULL.  `sfill(x)`: x |= x>>8; x |= x>>16; x |= x>>32.
  `adj(x) = ((x & ~FILE_H) << 1) | ((x & ~FILE_A) >> 1)`.  `files(x) = sfill(nfill(x))`.
  white: doubled = popcount(wp & nfill(wp << 8)); isolated = popcount(wp & ~adj(files(wp)));
  bfront = sfill(bp >> 8); passed = wp & ~(bfront | adj(bfront)), bonus by rank of each passed pawn.
  black: doubled = popcount(bp & sfill(bp >> 8)); isolated likewise; wfront = nfill(wp << 8);
  passed = bp & ~(wfront | adj(wfront)), relative rank = 7 - rank.  open_files = ~(files(wp) | files(bp)) & FULL;
  semi_w = files(bp) & ~files(wp); semi_b = files(wp) & ~files(bp). The pawn hash is used whenever A4 or A7 is on.
- A5: one loop per colour over N, B, R, Q with attacks from python-chess's tables (no attacks_mask calls):
  knights `BB_KNIGHT_ATTACKS[sq]`; bishops `BB_DIAG_ATTACKS[sq][BB_DIAG_MASKS[sq] & occ]`; rooks
  `BB_RANK_ATTACKS[sq][BB_RANK_MASKS[sq] & occ] | BB_FILE_ATTACKS[sq][BB_FILE_MASKS[sq] & occ]`; queens both.
  Enemy pawn attacks set-wise: white `((wp & ~FILE_A) << 7 | (wp & ~FILE_H) << 9) & FULL`, black
  `((bp & ~FILE_A) >> 9) | ((bp & ~FILE_H) >> 7)`. King zone and the >= 2 attackers rule as Appendix A5.
  Skip zone work when `board.king(c)` is None (variants).
- A6: precompute at import, per colour and king square on relative ranks 0-1, the <= 3 (front_mask, file_mask)
  pairs; +SHELTER_PAWN if own pawns & front_mask, else SHELTER_OPEN if no own pawns & file_mask. MG only.
- A7: popcount-based: bishop pair; rooks & open_files, rooks & semi_w (semi_b for black); undeveloped =
  popcount((knights | bishops) & own & own back rank).
- A8: as features.py (`can_win`, mop-up, fade), after the taper; divisions round toward zero (D-007).

## Must not
Touch SEARCH / ENTRY POINT / CONSTANTS: SEARCH. Print. Allocate per call (no lists in evaluate). Change
evaluate's signature or symmetry. Turn a flag on in main without its SPRT.

## Acceptance
- Part 0: selftest still passes; `tune.py --check my_bot --sections ""` = 2000/2000.
- Every flag combination you build: `python tools/tune.py --check my_bot --sections <set>` = 2000/2000, at least
  {}, {A4}, {A4,A5}, {A4,A5,A6}, {A4..A7}, {A4..A8}; `check_bot.py` 0 FAIL with all flags on.
- `python tools/bench.py` with all flags off: node count identical to main. Report eval_bench cold/warm for
  main (baseline on your laptop) and for each cumulative flag set, plus pawn-hash hit rate during bench.
- Then one SPRT per bundle, cumulative, time-based (D1-005): base = main with the flags accepted so far,
  `python tools/sprt.py --b my_bot --a-opt USE_EVAL_A4=1 --b-opt USE_EVAL_A4=0 --st 0.1 --elo1 10` (3a A4, then
  3b A5, 3c A6, 3d A7, 3e A8 the same way on top of the flags already True on main). H1 -> set the flag True on main. H0 -> leave it False, CHANGELOG line. Stop D1 first.

## Report (max 10 lines)
commits, parity lines, bench identical (yes/no), eval_bench table, hash hit rate, each SPRT line, D1 progress.

## Amendment (A2, 4 Dec evening): the five H0s are void; corrected test protocol
The 3a-3e SPRTs ran at `--st 0.1` with the default `HARD_MARGIN = 0.095`, so every move searched
min(0.7 x 0.1, 0.1 - 0.095) = 5 ms (A2's spec omitted the margin override that p1-03 gives). At 5 ms the
search is depth 1-2 and any extra cost per node decides the game, so these results say nothing about the
terms. A2 re-verified the code: --check 2000/2000 for all six cumulative flag sets. Protocol from now on:
1. Knowledge screen, per flag, independent (each vs all flags off), node-limited so cost does not count:
   `python tools/sprt.py --b my_bot --a-opt USE_EVAL_A4=1 --b-opt USE_EVAL_A4=0 --nodes 3000 --adjudicate --elo1 10`
   (all hyperthreads; the 11,520-position book is automatic with --nodes; D1 may keep running, nodes ignore load).
2. Speed pass before any time test (pure speed: --check stays 2000/2000):
   A5: bind the attack tables and masks to module globals at import (`_NA = chess.BB_KNIGHT_ATTACKS`, ...),
   one lsb loop per piece type (no `pt` branches inside the loop, no scan_forward generator).
   A8: return at once when both sides have pawns and halfmove_clock <= 20 (no rule can fire).
3. Time decision, cumulative, only for flags that passed 1, D1 stopped, nothing else running:
   `--st 0.1 --elo1 10 --a-opt HARD_MARGIN=0.03 --b-opt HARD_MARGIN=0.03` plus the flags (70 ms a move).
4. A flag that fails 1 at Appendix A weights is retested after the first Texel round (p2-03) with tuned weights.
CHANGELOG: change the five lines to "void: st=0.1 with HARD_MARGIN 0.095 = 5 ms search (A2 spec error)".

## Amendment 2 (A2): castling rights join A6 (FEATURES E7)
Vrzina 2023 found king shelter and a castling incentive helped only together; Appendix A6 has only the
shelter. Add one MG weight `CASTLE_RIGHTS_MG = 10` (canonical name in features.NAMES, section A6):
coefficient = (white's castling rights kept, 0-2) - (black's), i.e.
`(board.clean_castling_rights() & BB_RANK_1).bit_count() - (... & BB_RANK_8).bit_count()`.
features.py first (trace + exact_eval + W), then bot.py; `--check --sections A4,A5,A6` 2000/2000 and the
mirror test before A6's knowledge screen. Texel tunes it with the rest.

## Amendment 3 (A2, 5 Dec): decisions only from timed Actions runs (supersedes amendment 1's steps 1 and 3)
A1's p1-07 (LOG-A1 D1-031..033): node screens on A2's random-6-ply book overstated gains several-fold
(RFP screen +67.9, v3 bundle timed +12.8). For eval terms node screens are worse still: they hide the cost.
So every eval decision is a timed SPRT on top of v3 (current main): st 0.25, Actions, at most 8 shards,
plain `tools/books/chess960.epd`, no adjudication, [0, 20], with B1's exact farm invocation plus
`--a-opt/--b-opt USE_EVAL_...` and `--actions-shards 8`. One B2 test at a time.
Before the first test: the speed pass (amendment 1 step 2) and CASTLE_RIGHTS_MG (amendment 2), parity
2000/2000 for every flag set; report eval_bench per flag (cost decides timed results).
Order (efficient: all five terms are complementary, and A1's analysis points at the evaluation):
  T-a: A4+A5+A6+A7+A8 all on vs all off.  H1 -> merge all five; then T-b leave-A5-out (A5 costs the most).
  H0 -> T-c A4+A7 (cheap: pawn hash + popcounts), then T-d A5 alone, then T-e A6+A8, each vs main.
Each H1 merges its flags before the next test. Texel (p2-03) then tunes what is on.
CHANGELOG: one line per test with the SPRT line.
