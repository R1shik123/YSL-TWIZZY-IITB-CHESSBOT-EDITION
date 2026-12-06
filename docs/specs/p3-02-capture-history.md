# p3-02 Capture history (USE_CAPT_HIST)

Lane: P1 (A1 approved it for Monday, B1 builds). Written by A3 (6 Dec).
Flags / constants: `USE_CAPT_HIST = False`, `CH_DIV = 16` (SPSA/CLOP 8..64).
Depends on: main e449d1d (USE_SEE on: the good/bad capture split stays exactly as it is).

## Idea
The history heuristic, but for captures: remember which captures (by attacker, target square and
victim) refuted positions, and use it to order captures inside the groups SEE already makes.

## Sources
1. Stockfish movepick.cpp (current): a capture's score is the capture-history entry
   [moved piece][to square][captured type] plus 7 x the captured piece's value (MVV plus history,
   no LVA term).
2. Talkchess, "Question Regarding Move Ordering" (Feb 2023, https://talkchess.com/viewtopic.php?p=943212):
   capture history is the history heuristic for captures, indexed [piece][to][captured piece type];
   strong engines score captures by capture history and/or MVV-LVA and play good-SEE captures first.
3. Talkchess, "Move ordering heuristics for captures" (https://talkchess.com/viewtopic.php?p=890740):
   one engine lost 20-50 Elo putting quiet-move heuristics on captures; a reply notes that captures
   depend on what is protected. Hence this spec keeps SEE as the split and uses history only to
   order moves inside each group.
4. Bingoat (ours; ideas only, Dolos): [piece][square][victim] table, capture score MVV x 16 - LVA +
   history / 8.

## Exact behaviour

### Table (SEARCH tables, next to HISTORY)
- `CAPT_HIST = [0] * (2 * 6 * 64 * 6)`;
  `chi = ((board.turn * 6 + attacker - 1) * 64 + m.to_square) * 6 + victim - 1`, with
  `attacker = board.piece_type_at(m.from_square)` and `victim = board.piece_type_at(m.to_square) or chess.PAWN`
  (en passant). Ints only.
- Aging: halved toward zero at the start of every search, with the same code that ages HISTORY.

### Update (negamax, in the beta-cutoff block that updates killers and history)
- Keep a `captures` list next to `quiets`: every capture (capture-promotions included) searched at
  this node before the cutoff move.
- `bonus = depth * depth` (as quiet history); gravity update with limit 16384, like `_hist_add`.
- Cutoff by a capture: `+bonus` to it, `-bonus` to every earlier capture in `captures`.
- Cutoff by a quiet move: quiet updates unchanged, plus `-bonus` to every capture in `captures`
  (they were tried first and failed).
- Non-capturing promotions: no capture-history update. qsearch: read only, never updates.
- Generic rules mode: on, like quiet history (SEE stays STANDARD-only).

### Ordering
- `order_moves`: capture score
  `s = 10 * SEE_VAL[victim] - SEE_VAL[attacker] + CAPT_HIST[chi] / CH_DIV` (integer, toward zero),
  then the existing SEE split unchanged: losing captures `-1_000_000` (after quiets), the rest
  `+2_000_000`. History only reorders moves inside each group.
- qsearch's own capture scoring gets the same `+ CAPT_HIST[chi] / CH_DIV` term; promotions keep
  their +9000.
- With CH_DIV 16 the table's +/-16384 becomes +/-1024: enough to reorder attackers on the same
  victim (LVA spread <= 880) and knight/bishop victims, not enough to lift a pawn capture over a
  rook capture.
- Evasions in check use `order_moves`, so they get it too.

## Must not
Change the SEE split; update in qsearch; key anything by Move objects.

## Acceptance
- Flag off: bench node count unchanged; check_bot 0 FAIL.
- Flag on: check_bot 0 FAIL; nodes/s within 2% of main; WAC gate (tools/epd_test.py, 10k nodes)
  no drop of more than 3 solved positions; then A1's timed SPRT, CH_DIV by SPSA/CLOP afterwards.

## Report (max 6 lines)
commit; bench off/on; nodes/s; WAC; SPRT result.
