# ENGINE: how YSL TWIZZY's bot works (for the viva)

One file, `my_bot/bot.py`, python-chess for the rules, no other engine code. Sections in the file:
CONSTANTS: SEARCH, CONSTANTS: EVAL, EVALUATION, SEARCH, ENTRY POINT. Measured gains come from
`versions/CHANGELOG.md` (fastchess SPRT, Chess960 openings, 0.25 s/move unless stated).

## 1. Search

**Entry point and safety (`get_move`).** The answer is always a legal move: `result["move"]` starts
as the first legal move and is only replaced by a fully searched root move; anything else falls
back to a legal move. Any exception inside the search is caught, and the board is popped back to
its original length. The search raises `OutOfTime` from inside the tree; the deadline is
`min(70% of the limit, limit - 0.095 s)` because the referee's clock also counts process overhead
(0.155 s at 0.25 s; slowest referee time measured 0.172 s alone, 0.250 s with the machine loaded).

**Iterative deepening.** Search depth 1, 2, 3, ... until time runs out. Each iteration fills the
transposition table, killers and history, so the next one is cheaper and better ordered, and there
is always a finished answer. Time cannot be banked between moves, so every move uses the whole
budget. A root move that finishes at the new depth with a better score is adopted at once, so a
cut-off iteration still helps; an interrupted move is never adopted.

**Negamax alpha-beta (fail-soft).** One function for both sides: a position's score for the side to
move is minus the best score of the replies. Alpha-beta stops searching a node as soon as one move
proves it is too good for the opponent to allow (beta cutoff). Fail-soft returns the best score
found even outside the window, which gives tighter bounds to the TT.
*Gain: v2 (the whole core engine) vs the one-ply skeleton: +990 Elo, 149 of 150 games won.*

**Quiescence search.** At depth 0 we don't evaluate in the middle of an exchange: only captures and
queen promotions are searched until the position is quiet. Stand pat: the side to move may decline
all captures, so the static eval is a lower bound. Delta pruning skips captures that can't reach
alpha even with a 200 cp margin. In check, every evasion is searched (no stand pat).

**Transposition table.** 2^18 slots (about 55 MB full), indexed by a hash of the position key;
entries are tuples of ints (key, depth, bound, score, move, generation), never Move objects, so the
garbage collector has nothing to scan (it is disabled anyway). Replacement prefers deeper and newer
entries. Mate scores are stored relative to the node. The table lives for the whole game. Keys on
standard boards are our own tuple with "no en passant" = 64, because on Python 3.11 `hash(None)`
depends on the memory address and made test node counts vary between runs.

**Move ordering.** TT move first (tried before the move list is even generated), then captures by
MVV-LVA (most valuable victim, least valuable attacker), queen promotions, two killer moves per ply
(quiet moves that caused a cutoff at this depth in a sibling), then quiet moves by the history
heuristic (a score per side/from/to that grows with depth^2 when a quiet move cuts off and shrinks
for the quiet moves tried before it; "gravity" keeps it within +/-16384). Good ordering is what
makes alpha-beta cut early.

**Draws in the tree.** A position that occurred earlier in the game since the last capture or pawn
move, or earlier on the current search path, scores as a draw. So do the 50-move rule and the
200-ply limit, but only after checking for mate: the referee checks checkmate first, so a mate on
the move that reaches the limit still wins (A1 found v2 missed these; fixed in p1-02). Draws score
-10 for the side to move at the root (contempt), so we avoid draws when about level.

**Check extension and mate distance pruning.** A node in check is searched one ply deeper, so a
series of checks can't hide a threat beyond the horizon. Mate distance pruning stops searching
lines that can't beat a mate already found closer to the root.

**Forced moves.** With one legal move we play it, but first spend the time searching the opponent's
replies, which fills the TT for our next move.

**Null-move pruning** (`USE_NMP`, row 1). Let the opponent move twice: if a reduced search
(R = 2 + depth / 4) still fails high, a real move would too, so cut. Not in check, not right after
another null move, not with pawns only (zugzwang), standard rules only. A mate score from a null
line is not trusted. *Bench -18% nodes; SPRT pending.*

**Reverse futility, futility and late move pruning** (`USE_RFP`, `USE_FUT`, `USE_LMP`, row 2).
Near the leaves (depth <= 6) a static eval that beats beta by 90 cp per ply cuts at once. At
depth <= 3 a quiet move that doesn't give check is skipped if the static eval plus 120 cp per ply
can't reach alpha. At depth <= 4 only the first 3 + depth^2 quiet moves are tried (half that when
the eval is not "improving" compared with two plies ago). *Pending.*

**Principal variation search** (`USE_PVS`, row 3). After the first move, each move is searched
with a null window (alpha, alpha + 1), which only proves "not better"; a move that turns out
better is re-searched with the full window. *Pending.*

**Late move reductions and internal iterative reduction** (`USE_LMR`, `USE_IIR`, row 4). Quiet
moves late in the ordering are first searched less deeply: R from a table
`0.75 + ln(depth) * ln(move number) / 2.25`, one less for killers, checks, improving positions
and PV nodes; a fail high is re-searched at full depth. A node with no TT move is searched one ply
shallower (it would be badly ordered anyway). *Pending.*

**Aspiration windows** (`USE_ASP`, row 6). From depth 4, the root is searched with a window of
+/-40 cp around the last score; a miss widens it x4, the third miss uses the full window. *Pending.*

**Static exchange evaluation** (`USE_SEE`, row 7). For a capture by a piece worth more than its
victim, simulate the whole exchange on that square (least valuable attacker first, x-rays seen by
recomputing attackers with the moved pieces removed) and back up the result; captures that lose
material are skipped in quiescence and ordered after the quiet moves in the main search. Checked
by 8 exact cases in `tools/bench.py --selftest`. *Pending.*

**Generic rules mode.** In the finals the board may be a variant class. Every node with no legal
moves, and every node where `board.is_variant_end()` (an exploded king, a king on the hill), is
scored by `board.outcome()` rather than by chess assumptions; null move, RFP, futility, LMP and SEE
are off unless the board is a plain `chess.Board`.

**Root draw guard.** When the search says we're winning by 800+, we don't play a move that draws
at once (stalemate, dead position, threefold repetition, 50-move rule) if another root move from
the last finished iteration scored within 250 cp of the best and doesn't draw.

## Code notes moved from bot.py (6 Dec, size budget)

The full explanations behind one-line comments in `my_bot/bot.py`, kept here for the viva.

- **HARD_MARGIN** (0.060): seconds the search stops before time_limit. The time outside the bot is a fixed number of ms, not a share of the limit. 0.060 (night 1, 6 Dec): 4,416 Docker games, ~590k moves at 0.25 / 0.5 / 1.0 s incl. 4 games per container, 0 time losses, worst move 13 ms over T (referee tolerance 50 ms). 0.190 / 0.440 / 0.940 s at 0.25 / 0.5 / 1.0 s.
- **_key_std (position key)**: Position key for standard boards: the same fields as python-chess's _transposition_key(), but "no en passant" is 64 instead of None, because on Python 3.11 hash(None) depends on the memory address and would make bench node counts vary by run. Python hashes an int modulo 2^61 - 1, so bits 61-63 of a bitboard (f8, g8, h8) would hash like bits 0-2 (a1, b1, c1): a rook on h8 and one on c1 gave the same key. The top three bits of every bitboard therefore go in as one extra number (black's pieces are implied).
- **search() contract**: Find the best move, keeping result["move"] up to date as you go. Contract with get_move(): result["move"] always holds the best legal root move found so far, so stopping at any moment still leaves a good answer. Raises OutOfTime once time.perf_counter() passes hard_deadline (or NODES reaches NODE_LIMIT). Puts "depth", nodes" and "score" in result for the tools. soft_deadline is unused: time can't be banked between moves, so every move searches until the hard deadline.
- **_warm_up (import warm-up)**: p1-16: one short search at import time on a fixed middlegame position, so Python's first run through the search and evaluation code (and anything built lazily) happens outside a timed move. Every table the search touched is then reset to its import-time state, so the real game starts exactly as without it (bench node counts don't change).
- **see (static exchange evaluation)**: Static exchange evaluation: the material result of the capture sequence on m's target square, each side recapturing with its least valuable attacker and free to stop when continuing would lose. Sliders hidden behind a capturing piece join in (x-rays), because the attackers are recomputed with that piece removed from the occupancy.
- **qsearch (quiescence)**: Quiescence search: only captures and queen promotions, so the static evaluation is never taken in the middle of an exchange. In check, every evasion is searched. qply counts plies inside quiescence; with USE_QS_CHECKS its first ply also tries quiet checking moves, so a short check-then-capture tactic at the horizon isn't missed.
- **_draw_guard (root draw guard)**: Root draw guard (BUILD_SPEC 4a): when clearly winning, never throw it away with a move that draws at once; take the best other move from the last finished iteration that scored within GUARD_LOSS of the best and doesn't draw. (Non-best root scores are fail-soft bounds, good enough to rank the alternatives.)
- **terminal_score (no legal moves)**: Score of a position with no legal moves, under whatever rules this board has. Asks python-chess for the outcome instead of assuming "mated if in check, else stalemate": in antichess running out of moves wins, and in atomic or king of the hill the loser has no moves without being in check.
- **gives_check (check test without push)**: board.gives_check(m) without pushing the move (standard rules; m must be legal). A move checks if its piece lands on a check square for its type, or if it was a discovered-check blocker and leaves the line. Castling, en passant and promotions (rare) ask python-chess.
- **Static eval in the TT**: The static eval is kept in the TT entry and reused on a revisit. evaluate() depends on the position alone while the halfmove clock is <= 20 (above that the 50-move fade joins in), so it is stored and reused only then: the reused value is exactly what evaluate() returns.
- **Null-move pruning**: Null-move pruning: let the opponent move twice. If a reduced search still fails high, our real move would too, so cut. Skipped right after a null move and with pawns only (zugzwang, where passing would be an advantage, is common there).
- **Late move pruning**: Late move pruning: near the leaves, after enough quiet moves have failed to raise alpha, the remaining (worse-ordered) quiet moves are skipped. Whether the move gives check is decided before it is played (check_info once per node), so a pruned move costs no push/pop.
- **Late move reductions**: Late move reductions: quiet moves late in the ordering are searched less deeply first; a fail high is re-searched at full depth. Conservative (p1-07): quiet moves only, from the 4th move at PV nodes and the 3rd elsewhere, never killers or checking moves, at most one ply below depth LMR_SHALLOW.

## 2. Evaluation

(B2 writes this chapter.)
