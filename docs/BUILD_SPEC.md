# BUILD_SPEC: how Claude Code builds `my_bot/bot.py`

Written for Claude Code. Follow it literally. Where it says MUST, there is no judgement call.
Rules, arena behaviour and the testing loop are in TEAM.md and tools/README.md (already loaded
via CLAUDE.md); this file adds the exact engine design, the phases and the gates.

## 0. Working rules

Token economy (the team pays for every token you read or print):
- Do NOT open `problem_statement.pdf`, `core/*.py`, `house_bots/*`, `practice/*` or the kit README.
  Everything you need from them is summarised here and in TEAM.md.
- Never print whole logs or PGNs. Long jobs run in the background with output to a file
  (`nohup ... > runs/NAME.out 2>&1 &`); poll with `tail -n 12 runs/NAME.out` no more than every
  5 minutes. `tools/sprt.py` already hides per-game lines.
- Edit with small targeted diffs. Do not rewrite or reformat code you are not changing.
- Do not re-read files you have just written. Do not paste code back into the chat.
- Run `tools/check_bot.py` (about 30 s) after each change, `validate.py` only at phase ends.

Engineering rules:
- MUST keep the `get_move()` wrapper contract and the names other tools rely on: `get_move`,
  `search(board, root_moves, result, hard_deadline, soft_deadline)`, `evaluate(board)` (side to
  move's view, colour-symmetric), `terminal_score(board, ply)`, `LAST_INFO` (depth, nodes, score),
  `OutOfTime`, `HARD_STOP`.
- MUST only use python-chess to decide legality and game end. MUST NOT hard-code chess rules,
  rebuild boards from FEN, use threads/processes/files, or import anything but stdlib, chess, numpy.
- MUST write original code. Do not reproduce code or tables from public engines (Sunfish, PeSTO,
  Stockfish...). The formulas in Appendix A are ours.
- Every technique gets a 1-3 line comment saying what it does and why (the team has a viva).
- bot.py stays under 100 KB and readable: one section per concern, constants at the top.
- Do NOT edit `core/`, kit files or existing `tools/` (bug fixes excepted: report them).
- Do NOT submit anything to the competition form. The team submits by hand.

Two builders now share bot.py: follow the git workflow and section ownership in docs/PLAN.md
(branches, baseline from origin/main, node-limited screening, time confirmation). Inside it, the
loop for every feature bundle is (B = bundle id, N = next version number; versions/vN.py only
for milestones):
1. `cp my_bot/bot.py versions/vN.py` (snapshot of the current best), commit it.
2. Implement the bundle exactly as specified.
3. `python tools/check_bot.py` must end with `0 FAIL`. Fix, never weaken a check.
4. `python tools/bench.py` (Phase 1 creates it): record nodes and nodes/s.
5. Strength gate: `python tools/sprt.py --b versions/vN.py --st 0.1 --elo1 10` in the background.
   H1 accepted -> keep. H0 accepted -> revert with `cp versions/vN.py my_bot/bot.py`, note it in
   versions/CHANGELOG.md, move on.
   No decision after 3000 games -> keep only if Elo > 0 and LOS > 90%.
   Pure speed changes (same search, faster) skip SPRT but MUST keep `bench.py` node counts identical.
6. Commit: `vN+1 B: <what> (SPRT st=0.1: H1, Elo +X +/- Y, G games)` and append the same line to
   `versions/CHANGELOG.md`. `git pull --rebase` (the research side also pushes, to docs/ and
   new tools/ files only), then push.

Stop and report (do not loop) if: a check FAILs twice after a fix attempt; any match shows a
timeout, crash or illegal move; a bundle is rejected after one fix attempt; or anything in this
spec contradicts the code you find.

Report at the end of each phase, at most 15 lines, in this shape (the user pastes it to the
research side):
```
PHASE n DONE  commit <hash>
check_bot: 0 FAIL, k WARN (list WARN titles)
bench: <nodes> nodes, <nps> nodes/s  (depth <d> on 8 positions)
depth_screen 0.25 s: median depth <d> (min-max), slowest <ms> ms
bundles: <B>: H1 +X Elo (G games) | <B>: H0 reverted | ...
ladder: level2 W-D-L, stockfish1500 W-D-L (if run)
problems / questions: ...
```

## Phase 0: environment (do once)

1. Python 3.11 venv if available (`py -3.11` on Windows, `python3.11` elsewhere), else 3.10+;
   `pip install -r requirements.txt`.
2. fastchess: download the release asset for this OS from
   https://github.com/Disservin/fastchess/releases/tag/v1.8.3-alpha into `tools/bin/`
   (`fastchess-linux-x86-64.tar`, `fastchess-mac-arm64.tar`, `fastchess-mac-x86-64.tar` or
   `fastchess-windows-x86-64.zip`; extract, keep only the binary as `tools/bin/fastchess[.exe]`).
   Verify: `tools/bin/fastchess -version`.
3. Stockfish (optional, for the ladder and blunder checks): `brew install stockfish`,
   `sudo apt install stockfish`, or the Windows build with `STOCKFISH_PATH` set.
4. Smoke: `python tools/check_bot.py` (0 FAIL) and
   `python tools/sprt.py --a level2 --b random --st 0.05 --games 4 --no-sprt`.
5. Note the machine's physical core count; use `--concurrency <cores - 1>` for sprt.py.

## Phase 1: the core engine (one bundle, then v1)

Snapshot the skeleton as `versions/v1.py` first. Build all of 1.1-1.8, then gate.

### 1.1 Constants (top of file; keep existing HARD_STOP/SOFT_STOP/MATE/DRAW/gc.disable)
```
MAX_PLY = 64            INF = 1_000_000         MATE_BOUND = MATE - 1000
CONTEMPT = 10           # a draw scores -10 for the side that was to move at the root
TT_BITS = 18            TT_SIZE = 1 << TT_BITS  TT_MASK = TT_SIZE - 1
EXACT, LOWER, UPPER = 0, 1, 2
SEE_VAL = (0, 100, 320, 330, 500, 900, 20000)   # by piece type, king huge (SEE, MVV-LVA)
```
`HARD_STOP` stays 0.70. SOFT_STOP is no longer used by the search (see 1.7) but keep the name.

### 1.2 Move encoding (TT and tables store ints, never Move objects: GC-free)
`enc(m) = m.from_square | m.to_square << 6 | (m.promotion or 0) << 12 | (m.drop or 0) << 15`
`dec(x) = chess.Move(x & 63, x >> 6 & 63, (x >> 12 & 7) or None, (x >> 15 & 7) or None)`
A decoded table move is only used after `board.is_legal(move)` is True.

### 1.3 Transposition table
`TT = [None] * TT_SIZE`, created once at import, kept across moves of a game (module global).
Entry: tuple `(key, depth, flag, score, move_enc, gen)` with `key = hash(board._transposition_key())`
and slot `key & TT_MASK`. `GEN` increments once per `search()` call.
- probe: entry and entry[0] == key.
- store: replace if slot empty, or entry[0] == key, or entry[5] != GEN, or depth >= entry[1].
- mate scores relative to the node: `to_tt(s, ply)`: s + ply if s >= MATE_BOUND, s - ply if
  s <= -MATE_BOUND, else s. `from_tt` is the inverse (subtract / add ply).
TT_BITS = 18 keeps the table under ~55 MB when full (about 200 bytes an entry). MUST NOT raise
it above 19.

### 1.4 Draws inside the search
- `draw_score(ply) = -CONTEMPT if ply % 2 == 0 else CONTEMPT`. Use it everywhere a draw is scored,
  including inside `terminal_score` (replace the DRAW return with draw_score(ply)).
- History: at the start of `search()`, copy the board (`b = board.copy()`), pop
  `min(b.halfmove_clock, len(b.move_stack))` times, collecting `hash(b._transposition_key())`
  of each position reached into the set `REP`. Those are earlier positions that can still recur.
- Path: list `PATH` of keys from the root (root key appended first). At any node with ply >= 1:
  if `key in REP or key in PATH` -> return draw_score(ply). Append the key before searching
  children, pop it after (try/finally).
- At ply >= 1 also return draw_score(ply) if `board.halfmove_clock >= 100`, `board.ply() >= 200`
  or `board.is_insufficient_material()`.

### 1.5 Evaluation v1 (Appendix A, sections A1-A3 only)
Tapered material + piece-square tables from bitboards, tempo. Side to move's point of view.
Tables are generated at import by the formulas in A2 (do not type literal 64-entry tables).

### 1.6 Search v1 (Appendix B, the lines marked [P1])
Iterative deepening, negamax alpha-beta (fail-soft), check extension, mate distance pruning,
TT cutoffs at non-PV nodes, quiescence (A: captures + queen promotions, stand-pat, delta pruning;
all evasions when in check), move ordering: TT move first (tried before generating the list),
then captures by MVV-LVA, queen promotions, two killers per ply, history heuristic.
`time.perf_counter() > hard_deadline` is checked at EVERY node (negamax and qsearch) and raises
OutOfTime. Count nodes in a module global; put depth/nodes/score in `result`.

### 1.7 Time policy (replaces SOFT_STOP)
Time cannot be banked between moves, so the search uses everything up to the hard deadline:
iterate depth 1, 2, ... until OutOfTime or MAX_PLY. Partial iterations are used safely: a root
move that finishes its search at the new depth with a score above every other finished root move
of that depth becomes `result["move"]` immediately (Appendix B, root). Never adopt a move whose
search was interrupted.

### 1.8 Forced move and bench hook
- In `get_move`: if exactly one legal move, push it; if the opponent then has legal moves, run
  `search(board, list(board.legal_moves), {}, hard, soft)` to warm the TT (catch OutOfTime and
  Exception), pop, return the forced move.
- Add `bench_search(board, depth)` -> (best_move, score, nodes): fresh TT, killers, history, GEN;
  iterative deepening to exactly `depth` with no time limit (hard_deadline = inf). Deterministic.
- Create `tools/bench.py`: 8 fixed positions (reuse the FENs in tools/depth_screen.py, or 518
  plus 7 FENs), `bench_search(depth=5)` each from a fresh import, print total nodes, total time,
  nodes/s. `--depth N` option. This is the speed and determinism check.

### 1.9 Test and tuning hooks (part of Phase 1)
- `NODE_LIMIT = None` (module global). When it is an int, the search raises OutOfTime as soon as
  NODES >= NODE_LIMIT (checked where the clock is checked). The arena never sets it.
- Every search constant is a module-level UPPERCASE int/float/bool (margins, reductions, flags like
  `USE_NMP = True`). tools/uci_bot.py exposes these as UCI options for A/B tests and SPSA.
  Anything derived from them at import (the LMR table) is rebuilt by `on_options_changed()`.
  Use exactly these names (tools/spsa_params.example.json relies on them): RFP_DEPTH = 6,
  RFP_MARGIN = 90, RFP_IMPROVING = 40, NMP_MIN_DEPTH = 3, NMP_BASE = 3, NMP_DIV = 4,
  LMR_MIN_DEPTH = 3, LMR_BASE = 0.75, LMR_DIV = 2.25, LMP_DEPTH = 4, LMP_BASE = 3, FUT_DEPTH = 3,
  FUT_MARGIN = 120, DELTA_MARGIN = 200, ASP_WINDOW = 40, IIR_DEPTH = 4, CONTEMPT = 10, plus
  USE_<FEATURE> booleans for every Phase 2 bundle (USE_PVS, USE_ASP, USE_NMP, USE_LMR, USE_LMP,
  USE_RFP, USE_FUT, USE_SEE, USE_IIR). Appendix B's literal numbers are these constants' defaults.
- Section banners from docs/PLAN.md: CONSTANTS: SEARCH, CONSTANTS: EVAL, EVALUATION, SEARCH,
  ENTRY POINT. From v2 on, EVALUATION and CONSTANTS: EVAL belong to B2.

### Phase 1 gate
- check_bot 0 FAIL; mirror symmetry OK; the tactics probes (mate in one both colours, free queen,
  promote, mate not stalemate, refuse rook-for-pawn, fork) all pass at 0.25 s.
- depth_screen at 0.25 s: median completed depth >= 4 on the middlegames, slowest < 75%.
- `python tools/match.py --b level2 --games 40` >= 85%, zero failures.
- SPRT vs v1 (skeleton) at st=0.1 accepts H1 (it will, quickly). Commit as v2, push, report.

## Phase 2: search strength (one bundle at a time, the loop in section 0)

Each bundle is in Appendix B, lines marked with its id. Order matters: earlier bundles help later.
- 2a PVS + aspiration windows (from depth 4, window 40, widen x4 per fail, full window after 3).
- 2b Null-move pruning.
- 2c Late move reductions + internal iterative reduction.
- 2d Late move pruning + reverse futility + futility.
- 2e SEE: losing captures skipped in quiescence and ordered last in the main search (Appendix C).
- 2f Speed (no SPRT, bench nodes identical): bind hot globals/methods to locals at the top of
  negamax/qsearch/evaluate, cache `evaluate` results in a dict keyed by the TT key (clear when it
  passes 200_000 entries; cache the score BEFORE the A8 fifty-move fade and apply the fade after
  the lookup, because the halfmove clock is not part of the key), avoid attribute lookups in loops. Profile with
  `python -m cProfile -s tottime tools/bench.py --depth 5 | head -30` and fix the top 3 items only.
After 2f: confirm the whole phase with `python tools/sprt.py --b versions/v2.py --st 0.25 --elo1 20`
(must accept H1), then report.

## Phase 3: evaluation (lane P2, builder B2; one bundle at a time)

Appendix A, sections A4-A8. Each term is a bundle, in this order: 3a pawn structure + passed
pawns, 3b mobility + king attack, 3c king shelter, 3d bishop pair + rooks on files + development,
3e endgame rules (A8). SPRT each at st=0.1 [0, 10]; after 3e confirm the phase at st=0.25 against
the Phase 2 final version.

## Phase 4: robustness, variants, documents

- 4a Root draw guard: after search, if the best root score >= 800 and playing the move gives
  `b.is_stalemate()`, `b.is_insufficient_material()`, `b.is_repetition(3)` or
  `b.halfmove_clock >= 100` (on a copy after pushing the move), pick the best other root move
  from the last completed iteration whose score is >= best - 250 and that does not draw. Needs root
  scores kept per move; keep it under 30 lines.
- 4b Generic rules mode. At the start of `search()`: `STANDARD = type(board) is chess.Board`.
  When not STANDARD: also return terminal_score at any node where `board.is_variant_end()`;
  disable null move, reverse futility, futility, late move pruning and SEE pruning; in evaluate,
  skip king terms when `board.king(color)` is None, add pocket material
  (`board.pockets[c].count(pt)`, same values) when the board has `pockets`, and treat
  `move.drop` moves as quiets (attacker type = `move.drop`). Gate:
  `python tools/check_bot.py --long --variant atomic --time 1.0`, same for crazyhouse and
  antichess: 0 FAIL.
- 4c Long-game safety: `python tools/match.py --b versions/v2.py --games 20 --time 0.25 --max-plies 200`
  and watch for failures; then measure peak memory of one full 200-ply self-play game
  (check_bot --long reports it): must be < 150 MB.
- 4d `python validate.py my_bot` (full) and `python make_submission.py`: PASSED. Do not submit.
- 4e Write `docs/ENGINE.md` (for the viva, <= 250 lines): every component, why it is there, the
  measured gain from versions/CHANGELOG.md, and how time, draws and variants are handled. Fill
  `my_bot/README.md` (approach in 5-10 lines; AI tools: "Claude (chat) for research and specs,
  Claude Code for implementation and tests; both team members reviewed all code").

## Appendix A: evaluation (ours; all numbers centipawns, white's view, flipped at the end)

A1 Phase and taper. `phase = min(24, N + B + 2R + 4Q)` (both colours, piece counts).
`score = (mg * phase + eg * (24 - phase)) // 24`. Then `score = score if white to move else -score`,
then `+ TEMPO` (TEMPO = 10).

A2 Material and piece-square tables. Material MG = (P 90, N 320, B 335, R 470, Q 950),
EG = (P 115, N 305, B 325, R 520, Q 960). PST formulas for a white piece on file f, rank r
(0-7, rank 0 = white's back rank); a black piece uses the square mirrored (`sq ^ 56`). Let
`cd = max(3 - f, f - 4) + max(3 - r, r - 4)` (0 in the centre, 6 in a corner).
- Pawn MG: `[0, 0, 4, 8, 16, 30, 55, 0][r]` + (10 if f in (3, 4) and r in (3, 4) else 0)
  + (5 if f in (2, 5) and r in (3, 4) else 0). Pawn EG: `[0, 0, 8, 16, 30, 55, 95, 0][r]`.
- Knight MG and EG: `24 - 8 * cd`.
- Bishop MG: `12 - 4 * cd` + (8 if square on a long diagonal: f == r or f + r == 7).
  Bishop EG: `10 - 3 * cd`.
- Rook MG: (16 if r == 6 else 0) + (6 if f in (3, 4) else 0). Rook EG: (10 if r == 6 else 0).
- Queen MG: 0 if r == 0 else `4 - 2 * cd`. Queen EG: `12 - 4 * cd`.
- King MG: r == 0: `(20 if f in (0, 1, 2, 6, 7) else 0)`; r == 1: -10; r >= 2: `-30 - 12 * (r - 2)`.
  King EG: `30 - 10 * cd`.
A3 Implementation: for each piece type, loop over set bits of
`board.pieces_mask(pt, color)` (`lsb = bb & -bb; sq = lsb.bit_length() - 1; bb ^= lsb`), add
material + PST to mg/eg. No `piece_map()`, no `piece_at()` in evaluate.

A4 Pawn structure (precompute at import: FILE_MASK[f], ADJ_FILES[f], PASSED_MASK[color][sq] =
squares in front on the same and adjacent files). Per colour: doubled: for each file with k > 1
own pawns: (k - 1) * (MG -10, EG -20). Isolated: pawn with no own pawns on adjacent files:
MG -10, EG -15. Passed: no enemy pawns in PASSED_MASK: by relative rank rr (1-6):
MG `[0, 5, 10, 15, 25, 40, 60, 0][rr]`, EG `[0, 10, 20, 35, 55, 85, 130, 0][rr]`.

A5 Mobility and king attack (one loop over N, B, R, Q of each colour):
`att = board.attacks_mask(sq)`; `mob = (att & ~own_occupied & ~enemy_pawn_attacks).bit_count()`;
add `(mob - CENTER[pt]) * MOB_MG[pt]` and `* MOB_EG[pt]` with CENTER N 4, B 6, R 6, Q 12;
MOB_MG N 4, B 4, R 2, Q 1; MOB_EG N 4, B 5, R 4, Q 2. Enemy pawn attacks: union of
`chess.BB_PAWN_ATTACKS[enemy][s]` over enemy pawn squares. King zone of the enemy king:
`chess.BB_KING_ATTACKS[k] | chess.BB_SQUARES[k]`. If `att & zone`: attackers += 1,
weight += KA[pt] * (att & zone).bit_count() with KA N 2, B 2, R 3, Q 5. After the loop, if
attackers >= 2: the attacked side loses min(500, weight * weight // 4) in MG (white-view mg goes up
when black's king is the one attacked, down when white's is).

A6 King shelter (MG only, only if the king is on its relative rank 0 or 1): for files
king_file-1..king_file+1 (on the board): own pawn on that file within 2 ranks in front: +10;
no own pawn on that file at all: -15.

A7 Bishop pair MG +30, EG +50. Rook on a file with no pawns: MG +25, EG +10; with only enemy
pawns: MG +12, EG +6. Development: each own knight or bishop on relative rank 0: MG -10.

A8 Endgame rules (applied to the final white-view score before the side flip):
- Cannot win: if the side ahead has no pawns, no rooks, no queens, and neither 2+ bishops nor
  bishop + knight, the score is 0.
- Mop-up: if one side has only its king and the other has a rook or queen: add, for the strong
  side, `400 + 22 * cd(lone king) - 14 * chess.square_distance(king, lone king)`.
- Fifty-move fade: if `halfmove_clock > 20`: `score = score * (120 - halfmove_clock) // 100`.

## Appendix B: search pseudo-code (tags: [P1] Phase 1, [2a]...[2e] Phase 2 bundles)

```
search(board, root_moves, result, hard, soft):                          [P1]
    GEN += 1; NODES = 0; killers = [[0, 0] for _ in range(MAX_PLY)]; history //= 2 (every entry)
    build REP (1.4); PATH = [root key]; STANDARD = type(board) is chess.Board     [4b]
    order root_moves: TT move first, then captures (MVV-LVA), then the rest
    prev = None
    for depth in 1 .. MAX_PLY - 1:
        alpha, beta = -INF, INF
        if depth >= 4 and prev is not None and abs(prev) < MATE_BOUND:             [2a]
            alpha, beta = prev - 40, prev + 40
        loop:                                                                       [2a]
            score, move = root(depth, alpha, beta)      # may raise OutOfTime
            if score <= alpha: widen alpha (x4 delta; after 3 fails -INF); continue
            if score >= beta:  widen beta the same way; continue
            break
        prev = score; result move/score/depth/nodes = move, score, depth, NODES
        move the best root move to the front of root_moves

root(depth, alpha, beta):
    best = -INF
    for i, m in enumerate(root_moves):
        push m
        try:
            if i == 0: s = -negamax(depth - 1, -beta, -alpha, 1, True)
            else:                                                                   [2a]
                s = -negamax(depth - 1, -alpha - 1, -alpha, 1, False)
                if alpha < s < beta: s = -negamax(depth - 1, -beta, -alpha, 1, True)
            ([P1] without 2a: every move searched with (-beta, -alpha))
        finally: pop
        if s > best: best, best_move = s, m
        if s > alpha: alpha = s; result["move"], result["score"] = m, s   # finished: safe to adopt
        if alpha >= beta: break
    return best, best_move

negamax(depth, alpha, beta, ply, pv):                                            [P1]
    NODES += 1; if perf_counter() > HARD: raise OutOfTime
    key = hash(board._transposition_key())
    if ply >= 1: draws of 1.4 -> draw_score(ply)
    if not STANDARD and board.is_variant_end(): return terminal_score(board, ply)   [4b]
    alpha = max(alpha, ply - MATE); beta = min(beta, MATE - ply - 1); if alpha >= beta: return alpha
    in_check = board.is_check()
    if in_check: depth += 1                                         # check extension
    if depth <= 0 or ply >= MAX_PLY - 1: return qsearch(alpha, beta, ply)
    tt probe -> tt_move (int or 0); if not pv and entry depth >= depth: s = from_tt(entry score, ply);
        return s if flag EXACT, or LOWER and s >= beta, or UPPER and s <= alpha
    if not pv and no tt_move and depth >= 4: depth -= 1                               [2c] IIR
    static = -INF if in_check else evaluate(board); STATIC[ply] = static
    improving = not in_check and ply >= 2 and static > STATIC[ply - 2]
    if not pv and not in_check and STANDARD and abs(beta) < MATE_BOUND:
        if depth <= 6 and static - (90 * depth - (40 if improving else 0)) >= beta:   [2d] RFP
            return static
        if (depth >= 3 and static >= beta and last move was not a null move           [2b] NMP
                and side to move has a knight, bishop, rook or queen):
            R = 3 + depth // 4
            push null; PATH append key; s = -negamax(depth - 1 - R, -beta, -beta + 1, ply + 1, False)
            pop; PATH pop
            if s >= beta: return beta if s >= MATE_BOUND else s
    a0 = alpha; best = -INF; best_move = 0; searched = 0; quiets = []
    PATH append key; try:
      1) if tt_move: m = dec(tt_move); if board.is_legal(m): it is the first move through the
         loop body below (same pruning/LMR/PVS rules, searched == 0); on a cutoff, return
         without generating the other moves
      2) moves = list(board.legal_moves) minus the TT move; if none were searched and the
         list is empty: return terminal_score(board, ply)
      3) order by score: good capture (SEE >= 0 [2e], else every capture [P1])
         2_000_000 + 10 * SEE_VAL[victim] - SEE_VAL[attacker]; queen promotion 1_900_000;
         killer 1 1_000_000, killer 2 990_000; quiet: HISTORY[turn][from][to] (|h| < 16384);
         losing capture [2e]: -1_000_000 + 10 * SEE_VAL[victim] - SEE_VAL[attacker].
         victim = board.piece_type_at(to) or PAWN (en passant); attacker = m.drop or
         board.piece_type_at(from). Captures detected with board.is_capture(m) ONLY.
      4) for each move m (quiet = not capture and not promotion):
           if not pv and not in_check and STANDARD and quiet and best > -MATE_BOUND:
               if depth <= 4 and len(quiets) >= (3 + depth * depth if improving
                   else (3 + depth * depth) // 2): continue                           [2d] LMP
           push m; gives_check = board.is_check()
           if not pv and not in_check and STANDARD and quiet and not gives_check and
              depth <= 3 and static + 120 * depth <= alpha and best > -MATE_BOUND:
               pop; continue                                                          [2d] futility
           R = 0
           if depth >= 3 and searched >= (3 if pv else 1) and quiet:                  [2c] LMR
               R = LMR[min(depth, 63)][min(searched, 63)] + (0 if pv else 1)
                   - (1 if killer) - (1 if gives_check) - (1 if improving)
               R = max(0, min(R, depth - 2))
           if searched == 0: s = -negamax(depth - 1, -beta, -alpha, ply + 1, pv)
           else:
               s = -negamax(depth - 1 - R, -alpha - 1, -alpha, ply + 1, False)       [2a]
               if s > alpha and R > 0: s = -negamax(depth - 1, -alpha - 1, -alpha, ply + 1, False)
               if pv and alpha < s < beta: s = -negamax(depth - 1, -beta, -alpha, ply + 1, True)
           pop; searched += 1
           if s > best: best, best_move = s, enc(m)
           if s > alpha: alpha = s
           if alpha >= beta:
               if quiet: killers (shift), history bonus depth*depth with gravity
                   (h += b - h * abs(b) // 16384) for m, malus -depth*depth for each in quiets
               break
           if quiet: quiets.append(m)
    finally: PATH pop
    store TT (key, depth, LOWER if best >= beta else EXACT if best > a0 else UPPER, to_tt(best, ply),
              best_move, GEN)
    return best

qsearch(alpha, beta, ply):                                                         [P1]
    NODES += 1; if perf_counter() > HARD: raise OutOfTime
    if board.is_insufficient_material(): return draw_score(ply)
    if not STANDARD and board.is_variant_end(): return terminal_score(board, ply)    [4b]
    if board.is_check():
        moves = list(board.legal_moves); if not moves: return terminal_score(board, ply)
        search them all (ordered as above, no stand-pat), fail-soft
    stand = evaluate(board); if stand >= beta: return stand; alpha = max(alpha, stand)
    moves = captures (board.generate_legal_captures()) + queen promotions that are not captures
    (board.generate_legal_moves(from_mask=own pawns on the 7th relative rank), keep
    m.promotion == QUEEN and not board.is_capture(m))
    ordered MVV-LVA; for each:
        if not promotion and stand + SEE_VAL[victim] + 200 < alpha: continue          delta pruning
        if STANDARD and SEE_VAL[attacker] > SEE_VAL[victim] and see(m) < 0: continue  [2e]
        push; s = -qsearch(-beta, -alpha, ply + 1); pop
        if s >= beta: return s; if s > alpha: alpha = s; best = max(best, s)
    return best (fail-soft, at least stand)
```
LMR table, built at import: `LMR[d][m] = int(0.75 + log(d) * log(m) / 2.25)` for d, m >= 1, else 0.
HISTORY is `[[[0] * 64 for _ in range(64)] for _ in (0, 1)]` indexed `[turn][from][to]`.

## Appendix C: static exchange evaluation (standard rules only)

```
see(board, m):                        # material outcome of the capture sequence on m.to_square
    to = m.to_square; occ = board.occupied ^ BB_SQUARES[m.from_square]
    if board.is_en_passant(m): victim = PAWN value; occ ^= BB_SQUARES[to - 8 if white to move else to + 8]
    else: victim = SEE_VAL[board.piece_type_at(to)] (0 if empty)
    gain = [victim + (SEE_VAL[m.promotion] - 100 if m.promotion else 0)]
    on_square = SEE_VAL[m.promotion or board.piece_type_at(m.from_square)]
    side = not board.turn
    while True:
        att = board.attackers_mask(side, to, occ) & occ
        if not att: break
        least valuable: first pt in PAWN..KING with att & board.pieces_mask(pt, side)
        gain.append(on_square - gain[-1]); on_square = SEE_VAL[pt]
        occ ^= lowest bit of (att & board.pieces_mask(pt, side)); side = not side
    for i from len(gain) - 1 down to 1: gain[i-1] = -max(-gain[i-1], gain[i])
    return gain[0]
```
`attackers_mask(color, square, occupied)` exists in python-chess 1.11.2 and sees x-rays through
the reduced `occ`. Only call `see` when the attacker is worth more than the victim (otherwise the
capture cannot lose material). This exact algorithm was verified on these cases; put them in
`tools/bench.py --selftest` (exit 1 on any mismatch) and run it in every gate:

| case | FEN (white to move) | move | SEE |
|---|---|---|---|
| rook takes an undefended pawn | `4k3/8/8/4p3/8/8/8/4R1K1 w - - 0 1` | e1e5 | 100 |
| rook takes a pawn defended by a pawn | `4k3/8/3p4/4p3/8/8/8/4R1K1 w - - 0 1` | e1e5 | -400 |
| x-ray: a second rook behind recaptures | `4r1k1/8/8/4p3/8/8/4R3/4R1K1 w - - 0 1` | e2e5 | 100 |
| pawn takes a knight defended by a pawn | `4k3/8/5p2/4n3/3P4/8/8/4K3 w - - 0 1` | d4e5 | 220 |
| pawn takes a bishop defended by a pawn | `4k3/8/1p6/2b5/3P4/8/8/4K3 w - - 0 1` | d4c5 | 230 |
| RxR RxR QxR, nothing left to recapture | `3r2k1/3r4/8/8/8/8/3R4/3Q2K1 w - - 0 1` | d2d7 | 500 |
| RxR RxR, queen would then fall to the king | `3rk3/3r4/8/8/8/8/3R4/3Q2K1 w - - 0 1` | d2d7 | 0 |
| en passant, undefended | `4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1` | e5d6 | 100 |
