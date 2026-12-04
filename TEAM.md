# YSL TWIZZY: Chessbot League 2026

Our working repo for the Quant Club (IIT Bombay) Chessbot League. It is the official starter kit,
imported unchanged from `amritas191106/chessbot-league-starter-kit` (commit `ec76d42`), plus:

- `my_bot/bot.py`: our bot. Currently a **skeleton**: the safety wrapper in `get_move()` is
  finished; `search()` and `evaluate()` are one-ply, material-only placeholders for us to write.
- `tools/`: local tooling that is never submitted: `check_bot.py`, `match.py`, `depth_screen.py`,
  `blunder_check.py`. See `tools/README.md`.
- `versions/`: snapshots of earlier bots to play matches against.
- this file: what the rules mean for the code, the plan, the checklists.

## Dates

| When | What |
|---|---|
| 11 Dec, 23:59 IST | Submission deadline. One submission per team; it can't be edited or replaced |
| 12-13 Dec | Round 1 (house bots, levels 2-7, 0.25 s/move), Round 2 (league of 16, 0.5 s/move) |
| 13 Dec | Finals rule change revealed to the top 8: 24 hours to adapt and resubmit once |
| 14 Dec | Finals (1 s/move); winners take a viva on their bot |

## Rules that shape the code

- Only `my_bot/bot.py` runs: at most 100 KB, Python 3.11, standard library + `chess` 1.11.2 +
  `numpy` 2.4, one core, 256 MB.
- The limit is per move, with no game clock: 0.25 s (R1), 0.5 s (R2), 1 s (R3), plus 50 ms.
  The referee's clock starts before our process has rebuilt the board, so the bot stops at
  `HARD_STOP` = 70% of `time_limit`. Time can't be banked: use the budget every move.
- Instant loss: an illegal or non-`Move` answer, a timeout, a crash, failing to load (more than
  5 s to import), more than 256 MB.
- Draws: stalemate, threefold repetition (applied automatically on the 3rd occurrence), 50-move
  rule (automatic at 100 half-moves), insufficient material, 200 plies.
- The code check (`core/checks.py`) rejects threading, multiprocessing, subprocess, signal,
  importlib, ctypes, pickle/base64/zlib/codecs, exec/eval/compile, `globals()`/`vars()`/`locals()`,
  `sys.modules` and `chess.engine`. Unix-only modules such as `resource` pass the check but would
  crash on import if the arena runs Windows: keep them out of `bot.py`.
- Banned content: other engines, opening books, tablebases, pretrained networks, external files.
- Code similarity (Dolos) is checked against every other team and against public engines. Write
  our own code; don't paste code or tables from public engines (Sunfish, PeSTO tables, the
  Bingoat repo). Ideas are fine.
- Winners take a viva: both of us must be able to explain every line of `bot.py`.

## bot.py rules of thumb (each of these has lost someone games)

1. Never hard-code the rules; ask the board. Nodes with no legal moves are scored by
   `terminal_score()`, which asks `board.outcome()` (in antichess you win with no moves; in
   atomic and king of the hill you lose with no moves and no check).
2. Never rebuild the board from a FEN: that loses the move history (repetitions) and, in the
   finals, the variant class. Search on the board we're given.
3. Detect captures with `board.is_capture(m)`. Chess960 castling is written as the king taking
   its own rook (`f1h1`), so the piece on `to_square` can be our own rook.
4. In variants: drops have `from_square == to_square` on an empty square, and `board.king(color)`
   can be `None`.
5. Time with `time.perf_counter()` (wall clock), check it at every node, and wrap every
   `push()` in `try/finally: pop()` so an abort unwinds cleanly.
6. Never return the null move. `get_move()` already falls back to a legal move if the search
   returns anything unverified.
7. Keep caches bounded (~200-300 bytes per dict entry; 256 MB total, ~40 MB is Python + chess)
   and store moves as ints in the TT: millions of `Move` objects make GC pauses huge.
8. No prints in the submitted version.

## Engine roadmap (in order; each step stays only if it wins a match)

Search
- [ ] Iterative deepening negamax with alpha-beta; best root move saved after each completed iteration
- [ ] Quiescence: captures and promotions, stand-pat, MVV-LVA order, delta pruning; all evasions when in check
- [ ] Transposition table: fixed-size list indexed by `hash(board._transposition_key()) & mask`,
      int-encoded moves, depth-preferred replacement, kept across moves of the game
- [ ] Ordering: TT move first (checked with `board.is_legal()` before generating the rest), captures by
      MVV-LVA, two killers per ply, history heuristic
- [ ] Repetition: keys of every position since the last irreversible move, both sides to move
      (from the game history + the search path); a repeat scores as a draw
- [ ] PVS; null move (not in check, not with pawns only); late move reductions; late move pruning;
      reverse futility / futility near the leaves; check extension
- [ ] Start a new iteration only if (last iteration's time x its growth ratio) fits the remaining budget
- [ ] Forced move: spend the time searching the reply instead (warms the TT)

Evaluation (our own numbers: formulas computed at import time, or our own tuning)
- [ ] Tapered material + piece-square tables, computed from bitboards (`bb.bit_count()`)
- [ ] Passed pawns, king safety, mobility (`board.attacks_mask(sq)`), bishop pair, rooks on open
      files, doubled/isolated pawns, development (minor pieces still on the back rank)
- [ ] Material that can't mate scores 0; mop-up: drive a bare king to the edge, bring ours closer
- [ ] Shrink the score as the halfmove clock nears 100 and the game nears ply 200; small contempt
- [ ] Root draw guard: when at +800 or more, don't play a move that allows an immediate draw unless
      every alternative costs more than 250
- [ ] If we tune: keep material fixed, use quiet positions from varied games (shallow self-play
      results alone teach nonsense values)

## Testing discipline

- `python tools/check_bot.py` before every match: it must end with 0 FAIL.
- Every change: copy the current bot to `versions/vN.py` first, then
  `python tools/match.py --b versions/vN.py --games 200 --seed 1`. Decide the number of games
  before starting and read the interval, not the running score. Twenty games prove nothing.
- Absolute progress ladder: level2, stockfish-skill0, stockfish1320, stockfish1500 (about house
  level 3), stockfish2100.
- Test at the real limits (0.25 / 0.5 / 1.0 s), sometimes pinned to one core
  (`taskset -c 0 python tools/match.py ...` on Linux).
- `python tools/blunder_check.py` on our losses: it says which move lost and by how much.
- `python validate.py my_bot` (or `python make_submission.py`) after every significant change.
- Self-play hides some mistakes (both sides make them); always also test against other opponents.

## Finals playbook (13-14 Dec)

1. Copy the new `core/variants.py` in (or re-clone the kit and copy it). Read the new board class
   to see exactly which methods it overrides.
2. `python tools/check_bot.py --long --variant NAME --time 1.0` and
   `python validate.py --round 3 --variant NAME my_bot`.
3. Adapt: generic mode for the new rule (`board.outcome()` at every node, no null move, checks in
   quiescence), new evaluation weights. `board.uci_variant` holds the variant's name.
4. Matches under `--variant NAME --time 1.0` against the previous version and level1/level2
   (Stockfish can't play variants).
5. `python make_submission.py --round 3 --variant NAME`, then upload on the finals form early.

## Submitting (once)

- [ ] Fill in `my_bot/README.md`: team name, both members, the approach in 5-10 lines, and the AI
      tools used (the tools/ folder and the bot skeleton were written with Claude).
- [ ] Remove debug prints; `python tools/check_bot.py --long` passes.
- [ ] `python make_submission.py` says PASSED.
- [ ] Rename `submission.zip` to the team name; one member uploads it on the Google Form.
