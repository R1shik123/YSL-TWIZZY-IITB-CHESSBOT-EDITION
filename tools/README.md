# tools/ (never submitted)

Everything here runs on your own machine. `make_submission.py` zips `my_bot/bot.py` and
`my_bot/README.md` and nothing else, so these tools may use anything (multiprocessing,
Stockfish, importlib) that `bot.py` may not. They use the kit's own referee from `core/`.

| Tool | Question it answers | Typical run time |
|---|---|---|
| `check_bot.py` | Does the bot keep the contract? Edge cases, tactics, every rule variant, eval symmetry | ~30 s |
| `match.py` | Is this version better than that one? Parallel games, Elo with a 95% interval | minutes to hours |
| `depth_screen.py` | How deep does it search, and how much of its time does it use, at each round's limit? | ~1 min |
| `blunder_check.py` | Which of our moves lost the game, according to Stockfish? | ~10 s per game |
| `sprt.py` (+ `uci_bot.py`) | Same question, answered sooner: fastchess SPRT stops as soon as the result is clear; pentanomial stats | minutes to hours |

## The loop for every change

```bash
cp my_bot/bot.py versions/v7.py                       # 1. keep the version you're about to beat
# ... edit my_bot/bot.py ...
python tools/check_bot.py                              # 2. must end with 0 FAIL
python tools/depth_screen.py --time 0.25               # 3. optional: did it get deeper / stay in time?
python tools/match.py --b versions/v7.py --games 200 --seed 1 --pgn runs/v8-vs-v7.pgn   # 4. decide
python tools/blunder_check.py runs/v8-vs-v7.pgn        # 5. on the losses: which moves cost the games?
```

Keep the change only if the match says so. The summary line reads like this:

```
my_bot: +88 =51 -61   score 56.8%   Elo +47  (95%: +4 .. +91)   LOS 99.1%
```

If the interval still includes 0, you don't know yet. Either accept that the change is too small to
matter, or run another batch with a new `--seed` and pool the two logs with `--report`.

## check_bot.py

```bash
python tools/check_bot.py                      # my_bot at 0.25 s
python tools/check_bot.py --time 1.0           # finals limit
python tools/check_bot.py --long               # + one full self-play game via the referee: think times, memory
python tools/check_bot.py --long --variant NAME --time 1.0    # after the finals rule is announced
```

## match.py

```bash
python tools/match.py --b level2 --games 100                       # vs house level 2, Round 1 limit
python tools/match.py --b versions/v7.py --games 400 --seed 1      # vs our previous version
python tools/match.py --b stockfish1500 --games 60 --time 0.5      # needs Stockfish installed
python tools/match.py --b level1 --variant atomic --time 1.0       # rule-variant practice
python tools/match.py --report runs/a.jsonl runs/b.jsonl           # pool earlier runs
```

- Opponents: `random`, `greedy`, `level1`, `level2`, `stockfish-skill0`, `stockfish1320`,
  `stockfish1500`, `stockfish2100`, `stockfish2800`, or any folder with a `bot.py` or a `.py` file.
- `--workers` defaults to half your logical CPUs. Each game keeps one core busy; leave some
  headroom or the laptop, not the bot, will start losing on time.
- Every game is appended to `runs/*.jsonl` as it ends. Kill a run whenever you like and pool the
  logs with `--report`; there is no option to drop games.

## depth_screen.py

```bash
python tools/depth_screen.py                   # 0.25, 0.5 and 1.0 s
python tools/depth_screen.py --bot versions/v7.py --time 0.25
```

Imports the bot afresh for every position (empty transposition table) so numbers are comparable
between versions. Depth, nodes and score come from the bot's `LAST_INFO` dict.

## blunder_check.py

```bash
python tools/blunder_check.py runs/v8-vs-v7.pgn                 # audits the player named my_bot
python tools/blunder_check.py round1.pgn --bot YSL --depth 14   # published arena games: match our name
```

Needs Stockfish (`sudo apt install stockfish` / `brew install stockfish`, or `--stockfish PATH`).
Stockfish only plays normal Chess960 rules, so variant games are skipped.

## sprt.py and uci_bot.py (fastchess)

```bash
python tools/sprt.py --b versions/v7.py                    # my_bot vs v7, 0.25 s/move, SPRT [0, 10], stops when clear
python tools/sprt.py --b versions/v7.py --elo1 5           # smaller expected gain: finer test, more games
python tools/sprt.py --b level2 --games 200 --no-sprt      # fixed-length match
python tools/sprt.py --b versions/v7.py --st 1.0           # finals limit
```

`uci_bot.py` turns any bot file into a UCI engine the way the arena's worker runs it (fresh import per game,
board rebuilt from the move list, `go movetime` -> `get_move(board, seconds)`, crashes sent as `bestmove 0000`),
so [fastchess](https://github.com/Disservin/fastchess) can referee it: Chess960 starts from
`tools/books/chess960.epd` (all 960), `st` + 50 ms margin like the arena's tolerance, draw at 100 moves (200 plies).
Download the fastchess binary for your OS from its releases page (v1.8.3-alpha or later) into `tools/bin/`
(git-ignored), or set `FASTCHESS`. It cannot play rule variants: use `match.py --variant` for those.
SPRT reading: `H1 accepted` keeps the change, `H0 accepted` reverts it. For a big early feature, `--elo1 20`
decides faster; later, finer changes want `--elo1 5`.

## Fast screening, A/B flags and tuning (sprt.py options, spsa.py, datagen.py)

```bash
python tools/sprt.py --b runs/base.py --nodes 3000 --adjudicate          # screen on all cores
python tools/sprt.py --b my_bot --a-opt USE_ETC=1 --b-opt USE_ETC=0      # A/B a flag in one file
python tools/spsa.py --params tools/spsa_params.example.json --nodes 3000 --iterations 2000   # cloud
python tools/datagen.py gen --engine my_bot --nodes 3000 --games 2000 --out data/self.pgn
python tools/datagen.py extract data/*.pgn --out data/positions.csv
```

Node-limited games (`--nodes`, needs `NODE_LIMIT` in the bot) don't depend on CPU speed or load: use
every hyperthread and any machine. Confirm at `--st 0.25` before merging. `--adjudicate` is for
screening only. Every UPPERCASE int/float/bool in the bot is a UCI option (`option.NAME=VALUE`).
`spsa.py` tunes them (fishtest-style SPSA, state saved after every batch, `--resume`).
`datagen.py` writes fast Chess960 games with scores, then quiet positions as `fen,result,score`.

## analyze_games.py (Stockfish analysis of our games: patterns in our mistakes)

```bash
python tools/analyze_games.py runs/*.pgn --bot my_bot --depth 12      # report.md, moves.csv, mistakes.epd
python tools/epd_test.py --epd runs/analysis/<stamp>/mistakes.epd --nodes 10000   # does a fix solve OUR past mistakes?
```
Every move we played is scored by Stockfish before and after, as lost win chance (lichess formula;
inaccuracy >= 10, mistake >= 20, blunder >= 30 points). Each move gets features (phase, material,
move kind, piece, Stockfish's preferred kind, material left hanging net of what we captured, missed
capture/fork/mate, allowed mate, king shelter, our own score and depth from the PGN comment) and the
report ranks every category by TOTAL win chance lost. mistakes.epd turns our mistakes into a
regression suite. Local tooling only.

## oracle.py (fit a feature to our conditions before any game test; docs/PROTOCOL.md)

```bash
python tools/oracle.py build runs/*.pgn --positions 1500 --depth 10        # once: Stockfish scores every legal move
python tools/oracle.py score --opt RFP_MARGIN=120 --vs-opt RFP_MARGIN=90   # paired, at the real 0.25 s limit
```
Mean win% lost per move vs Stockfish's best, blunder counts, and a paired difference with a 95% interval.
