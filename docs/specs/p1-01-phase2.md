# p1-01 After v2: time safety margin, Phase 2 order and test modes, Stockfish on macOS

Owner: B1      Depends on: v2 (main 58d03af)
Evidence: B1's Phase 1 report (slowest referee time 0.209 s unloaded with the search stopping at
0.175 s, 0.302 s under overload; middlegame depth 2-3 at 0.25 s; 57.9k nodes/s); FEATURES.md S6-S11;
Stockfish removal tests (shallow pruning is the biggest block); Vrzina 2023 (aspiration was neutral).

Do docs/specs/p1-02-terminal-order.md (bug fix) right after section B.

## A. Housekeeping (no SPRT)
1. `cp my_bot/bot.py versions/v2.py`, commit; `git tag v2` on that commit; `git push --tags`.
2. Delete the stale remote branch: `git push origin --delete p1/core` (its work is on main, rebased).

## B. Time safety margin (branch p1/time-margin; safety fix, no SPRT)
- New tunable `HARD_MARGIN = 0.095` (seconds) in CONSTANTS: SEARCH.
- In get_move: `hard_deadline = start + min(HARD_STOP * time_limit, time_limit - HARD_MARGIN)`.
  Result: 0.155 s at 0.25, 0.35 s at 0.5, 0.70 s at 1.0. Nothing else changes.
- Measure with nothing else running: `python tools/check_bot.py --long --time 0.25` -> report the
  slowest referee think time (target <= 0.21 s). Then again while
  `python tools/sprt.py --a level2 --b random --nodes 2000 --games 200 --no-sprt --concurrency 8`
  runs alongside (target <= 0.27 s). Report both numbers.

## C. Phase 2, new order (one branch and one SPRT per bundle, as in PLAN.md)
Node-limited screening is fair only for changes that do NOT change the cost per node (PVS, LMR
re-searches). Changes that add work per node (SEE, ETC, eval terms) must be screened by time.
`--nodes 10000` is about the Round 1 budget at 58k nodes/s.

| # | bundle | flags | screen | notes |
|---|---|---|---|---|
| 1 | 2b null move | USE_NMP, NMP_BASE = 2 | `--st 0.25 --elo1 20` (time: NMP adds evaluate() calls at interior nodes) | no NMP_BASE A/B: A1 measured R=2 and R=3 give near-identical trees at depth <= 6. A1 prototype: bench 609904 -> ~502000 nodes (-18%), WAC 60 @10k nodes 44 -> 45 |
| 2 | 2d RFP + futility + LMP | USE_RFP, USE_FUT, USE_LMP | `--st 0.25 --elo1 20` (time: static eval at every interior node) | A1 prototype on top of NMP: bench ~76800 nodes (-85%), nodes/s about halves (judge by time-to-depth and SPRT, not nodes/s), WAC 45 -> 43 of 60 |
| 3 | 2a PVS only | USE_PVS | `--nodes 10000 --adjudicate --elo1 5` | prerequisite of LMR re-searches |
| 4 | 2c LMR + IIR | USE_LMR, USE_IIR | `--nodes 10000 --adjudicate --elo1 10` | conservative: quiets only |
| 5 | confirm 1-4 | | `--b versions/v2.py --st 0.25 --elo1 20` (time, nothing else running) | |
| 6 | aspiration | USE_ASP | `--st 0.25 --elo1 5` | if H0 or undecided: leave False |
| 7 | 2e SEE | USE_SEE | `--st 0.25 --elo1 5` | adds cost per node: time only |
| 8 | 2f speed | none | bench node count identical, nodes/s up | profile, fix top 3 |
| 9 | Phase 2 confirm | | `--b versions/v2.py --st 0.25 --elo1 20` -> v3 | |

After each bundle report bench nodes and nodes/s, the depth_screen middlegame depths, and
`python tools/epd_test.py --nodes 10000 --compare runs/base.py` (WAC tactical solve counts; a drop
of more than 5% of positions is a red flag to report before the SPRT).
Targets: after row 4, middlegame median depth >= 4 at 0.25 s; after row 9, >= 5.
Concurrency: node-limited runs use all cores (`--concurrency 8`). Time-based runs use at most
(performance cores - 1): on Apple Silicon `sysctl -n hw.perflevel0.physicalcpu` gives the
performance-core count; efficiency cores make time-based games unfair.

## D. Stockfish on macOS (no Homebrew needed)
```
curl -L -o /tmp/sf.tgz https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-macos-universal.tar.gz
tar -xzf /tmp/sf.tgz -C /tmp && find /tmp/stockfish* -type f -perm -u+x -name 'stockfish*' | head -1
```
Copy that binary to tools/bin/stockfish (git-ignored), `xattr -d com.apple.quarantine tools/bin/stockfish`
if macOS blocks it, and `export STOCKFISH_PATH=$PWD/tools/bin/stockfish`. After row 5, run the ladder:
`python tools/sprt.py --b stockfish1500 --games 100 --no-sprt --st 0.25` (time-based concurrency).

## Must not
Touch EVALUATION or CONSTANTS: EVAL (B2 owns them from v2). Merge anything without its SPRT line.

## Report (max 15 lines, after rows 4, 5 and 9)
per bundle: SPRT line, bench nodes and nodes/s, middlegame depths; B's two timing numbers; ladder.
