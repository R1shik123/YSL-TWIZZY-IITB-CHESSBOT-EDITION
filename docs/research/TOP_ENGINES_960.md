# What the strongest Chess960 engines and the strongest Python engine do, mapped to us (A1, 6 Dec)

Top Chess960 engines are the top engines (Stockfish, Leela, Berserk, Obsidian...): Chess960 support is
a castling/move-encoding detail plus a few eval terms; their strength is NNUE + deep C++ search, which
we can't use. Two sources transfer: Stockfish's classical (hand-crafted) evaluation, the strongest HCE
ever written, and Sunfish, the strongest well-known pure-Python engine (2000+ on lichess).

## Chess960-specific
- Cornered bishop: Stockfish's classical eval penalises a bishop on a1/h1 (a8/h8) blocked by its own
  pawn on b2/g2 (b7/g7): `CorneredBishop = 50`, applied only in Chess960. Starting positions with a
  bishop in a corner are common in 960 and our mobility term alone doesn't free it. -> B2 (eval).
- Every Chess960 start favours White (mean +0.33 pawns at depth 30, 959 of 960 positive; arXiv 2512.14319).
  -> optional: colour-aware contempt (accept draws a bit more readily as Black).

## Sunfish (pure Python, 2000+ on lichess) - the closest analogue to our regime
- Speed comes from its own board (10x12 mailbox in a string) and an evaluation updated incrementally
  during make-move, not from search tricks: PST-only eval, MTD-bi search, null move only.
- Its NNUE version plays better positionally but worse tactically "since the implementation is still
  not fast enough" - exactly our situation after A4-A8 (depth 2-3 in openings).
- Lesson: in Python, nodes per second buys more than knowledge per node once the eval is decent.

## Stockfish classical eval terms we don't have (cheap ones reuse attack sets we already build in A5)
Threats by minor/rook on more valuable or undefended pieces (ThreatByMinor/ThreatByRook), hanging
pieces, outposts, king protector (minor distance to own king), bishop-pawns on the bishop's colour,
weak (pinned) queen, passed-pawn extras (blocked, king proximity), space. And lazy evaluation
(LazyThreshold): skip the expensive terms when material+PST is already far outside the window.

## Ranked plan (protocol v2: fit before test)
1. Eval speed (B2 via A2): lazy eval; cache static eval in the TT entry (25% of evaluations repeat;
   with a ~13 us eval that now pays, unlike at 4.6 us); reuse A5's attack sets for threat terms.
2. Depth where we're weakest (B1): quiet checks in the first qsearch ply; 1-ply continuation history;
   static eval stored in TT (same as 1, B1 owns TT layout).
3. Eval knowledge (B2): cornered bishop (960), threats/hanging pieces from existing attack sets.
4. Not this week: a custom Sunfish-style board (2-3x nodes/s but every rule re-implemented: illegal
   move = instant loss; only with perft parity vs python-chess on 10^6 positions).
