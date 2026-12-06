# YSL TWIZZY (IIT Bombay) - Chessbot League 2026 - Round 1 work kit

Our best bot plus everything needed to test and improve it without access to our repository.
Snapshot: {DATE}, repo main {SHA}. Includes night 1's accepted changes: SEE pruning (+123 +/- 30),
quiescence checks with margin 453 (+10.2 +/- 7.8) and aspiration windows of 81 (+16.1 +/- 10.6). 76,828 night
games, no time forfeits, illegal moves or crashes. Official starter kit (same referee as the arena):
github.com/amritas191106/chessbot-league-starter-kit

## 1. Your job
Make `my_bot/bot.py` score more ROUND 1 points under the official rules (RULES.md) without ever risking an instant
loss. Hand back the changed `bot.py` plus a `CHANGES.md` (section 7). We confirm every change on our own test farm
(thousands of games) before it goes into the submission. Do NOT submit anything yourself.

## 2. Round 1 in one table (official rules: problem_statement.pdf / .txt)
| house level | win | draw | games | max points |
|---|---|---|---|---|
| 2 | 1 | 0.5 | 4 | 4 |
| 3 | 2 | 1 | 4 | 8 |
| 4 | 3 | 1.5 | 4 | 12 |
| 5 | 4 | 2 | 4 | 16 |
| 6 | 5 | 2.5 | 4 | 20 |
| 7 | 6 | 3 | 4 | 24 |
Total 84. Four games per level = 2 Chess960 positions x both colours; every team gets the same positions. Ties are
broken by points against the strongest levels first. Top 16 advance. 0.25 s per move (+50 ms tolerance); going over,
an illegal move, a crash or running out of memory = instant loss.

What we know (our measurements, Stockfish at half our time, as the kit's practice bots do):
- The kit says house level 3 beats stockfish-skill0 and is roughly even with stockfish1500. Level 2: we won 40-0.
- Our bot vs Stockfish UCI_Elo after night 1: 1400 94%, 1600 65%, 1800 44%, 2000 35%.
- Worst case we prepare for (level 7 = the kit's strongest practice bot): with SEE alone we scored L3 (SF1500) 82%,
  L4 (1800) 48%, L5 (2100) 32%, L6 (2400) 10.5%, L7 (2800) 1.9%: about 24 of 84 points with level 2.
- 60 of the 84 points are at levels 5-7: robustness against strong opponents pays most. Many of our draws against
  SF2400 came from reaching the 200-ply limit: surviving long games is a real source of points.
- A time loss or illegal move is a full loss: at level 7 that is up to 6 points. Safety first, always.

## 3. Setup (5 minutes)
```
python3.11 -m venv venv && source venv/bin/activate      # the arena runs Python 3.11
pip install -r requirements.txt                          # python-chess 1.11.2, numpy 2.4.4 (same as the arena)
```
Optional, practice only: Stockfish for `play_local.py --vs stockfish1500` etc. Never inside bot.py.

## 4. Checks and tests (no farm needed). Values verified on this snapshot.
| command | what it tells you | today's value |
|---|---|---|
| `python tools/check_bot.py` | contract at 0.25 s, timing, eval mirror symmetry, ... | 0 FAIL |
| `python tools/bench.py` | fixed-depth search on 8 positions: node count = behaviour signature, nodes/s = speed | {BENCH} nodes |
| `python tools/epd_test.py` | tactics (WAC, 300 positions) at 10,000 nodes each; `--compare baselines/best_{SHA}.py` | compare before/after |
| `python tools/match.py --b level2 --games 20` | games through the kit's own referee | all wins expected |
| `python tools/match.py --a my_bot --b baselines/best_{SHA}.py --games 1000 --seed 11` | THE judge of a change (A/B) | - |
| `python make_submission.py` | the arena's validator | PASSED (delete submission.zip afterwards) |

Reading an A/B honestly: decide the number of games before you start and read only the final interval. Rough 95%
precision: 400 games +/-35 Elo, 1,000 +/-22, 2,000 +/-15. Real improvements are usually 5-30 Elo. Keep `--workers`
at most (physical cores - 1): the arena gives each bot one full core. Every pruning change also reports WAC solved
out of 300 at 10,000 nodes vs the baseline before any A/B (a standing gate).

## 5. Rules for changing the bot (learned the hard way)
1. Every change goes behind a module-level switch (`USE_X = False`). With the switch off, `tools/bench.py` must still
   print {BENCH} nodes. Then A/B with the switch on.
2. Pure speed changes keep the bench node count identical and raise nodes/s; anything else needs an A/B.
3. Time: the search stops at T - HARD_MARGIN ({MARGIN} s), set from an arena emulation with 0 time losses. Keep all
   per-move work inside the search loop, don't lower HARD_MARGIN, and watch match.py's "slowest move" line.
4. Python 3.11 syntax only (e.g. no nested same-quote f-strings, a 3.12 feature). bot.py <= 100 KB (now {SIZE} KB).
   Only bot.py runs: no helper modules, no data files.
5. Use python-chess for the rules and for variants (the finals change the rules). An own board inside the search is
   allowed (organisers, 6 Dec) as long as the returned move is checked against board.legal_moves: docs/TRACK_R.md,
   gate tools/core_parity.py.
6. Banned: threads/processes, exec/eval/compile, pickle/base64/zlib/marshal, files, network, any engine (incl.
   `chess.engine`), opening books, tablebases, pretrained networks. Numeric tables written in the code are fine.
7. Write your own code: every submission is similarity-checked (Dolos) against other teams and public engines;
   ideas are fine, pasted engine code is not.
8. Keep it explainable: both team members face a viva on the algorithm.

## 6. Where to look next
`docs/STATE_AND_IDEAS.md` (inside the bot, switches and status, profile, ranked ideas, everything rejected),
`docs/TRACK_R.md` (own board in the search: plan and gates), `docs/ENGINE.md`, `docs/CHANGELOG.md` (every tested
change with its result), `docs/MASTER_LIST.md`.

## 7. Hand back
The changed `my_bot/bot.py` and a `CHANGES.md` with, for each change: what and why, the switch name, bench nodes and
nodes/s before/after, WAC before/after, the A/B (games, wins/draws/losses, score, Elo +/- 95%), check_bot and
make_submission results. Keep `baselines/best_{SHA}.py` untouched as the reference.

## 8. File map
```
START_HERE.md  RULES.md  problem_statement.pdf/.txt  README_KIT.md (organisers' kit readme)  requirements.txt
my_bot/bot.py (OUR BEST BOT) + README.md     baselines/best_{SHA}.py (identical reference), v4.py (older)
core/ (the arena's referee)  house_bots/ (levels 1-2)  practice/ (Stockfish sparring)  examples/
play_local.py  validate.py  make_submission.py
tools/ check_bot.py bench.py epd_test.py match.py core_parity.py _common.py  books/ (WAC, Chess960 starts)
docs/ STATE_AND_IDEAS.md TRACK_R.md ENGINE.md CHANGELOG.md MASTER_LIST.md
```
