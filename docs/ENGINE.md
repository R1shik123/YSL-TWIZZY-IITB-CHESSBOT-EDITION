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

## 2. Evaluation

(B2 writes this chapter.)
