# FEATURES: what to build, in what order, and why (research-backed)

Our regime is unusual: Python + python-chess, 0.25-1 s a move, completed depth about 4-7. Most
published Elo numbers come from C/C++ engines searching 15-30 plies, where a feature's value is
partly eaten by other features. So the evidence below ranks features; only our SPRTs decide.

## Evidence base (read in full for this registry)

- Schaeffer 1989 (IEEE TPAMI), all combinations of alpha-beta enhancements: transposition table +
  history heuristic gave 99% of the achievable tree-size reduction up to depth 8; the other
  enhancements were insignificant on top. Our depths are exactly that regime.
- Schaeffer & Plaat, "New Advances in Alpha-Beta Searching": MTD(f) searched 9-16% fewer leaves than
  aspiration NegaScout in chess; Enhanced Transposition Cutoffs cut the tree by 28% at depth 8 (best
  done only at nodes more than 2 plies from the leaves); both together 35%. First-move cutoff rate in a
  tournament engine: 90-95%, about 90% near the leaves, where most nodes are.
- Vrzina 2023 (VU Amsterdam BSc, engine "Tesseract", ~2400): feature-by-feature ablation. Move ordering
  is the most impactful concept; quiescence search reduces total search time while fixing the horizon;
  null move buys about one ply; naive LMR and aspiration windows LOST strength with a basic evaluation;
  a pawn hash table hits about 95% so pawn terms become almost free; mobility gave the biggest
  evaluation gain after piece-square tables; castling incentive + pawn shield only helped together;
  tuning (Texel) matters as much as the terms; proper threefold detection was essential.
- Stockfish fishtest removals (STC, 20k games): "pruning at shallow depth" about 170-204 Elo, futility
  about 30-50, null move with verification about 35 (2019-2023 source comments). Marginal values in a
  very strong engine; for weak engines the classic estimates are NMP +100-150, LMR about +100.
- Veness et al. 2009 (NIPS), TreeStrap: a linear evaluation (about 1800 binary features, about 100
  active per position) learned from alpha-beta bounds over the whole search tree reached master level
  from random weights; TreeStrap(alpha-beta) rated 2157 vs RootStrap 1362 vs TD-Leaf 1068 (relative).
- Ethereal tuning (Grant 2020): linear terms + a tracing evaluation give coefficient vectors once;
  gradient descent (AdaGrad/Adam) then converges in minutes; even for strong Ethereal, retuning all
  linear terms gave about +10 Elo; data = huge numbers of very fast, heavily adjudicated games.
- SPSA of search constants (fishtest style, node-limited games) reported +40 Elo in a recent engine.
- Bingoat (ours, AI Chessathon): late move pruning + aspiration + growth-based depth start about
  +117 over 40 games; can't-mate-scores-zero, mop-up, two-sided repetition keys, mate-score verification.

## Registry (lane P1 = search, P2 = evaluation/training; order = build order inside each lane)

| ID | Feature | Lane | Evidence | Expected here | Python cost | Where |
|---|---|---|---|---|---|---|
| S1 | Iterative deepening + alpha-beta + TT (persistent) | P1 | Schaeffer 89 | foundation | low | Phase 1 |
| S2 | Quiescence (captures, promotions, evasions) + MVV-LVA | P1 | Vrzina | huge | medium | Phase 1 |
| S3 | TT move first, killers, history (bonus on cutoff, gravity) | P1 | Schaeffer 89, Vrzina | big | low | Phase 1 |
| S4 | Draws: repetition (both sides), 50-move, ply 200, insufficient | P1 | Vrzina, Bingoat | essential | low | Phase 1 |
| S5 | Staged move generation (TT move before generating; captures first) | P1 | Python-specific | 10-25% speed | saves time | after 2a |
| S6 | Null-move pruning (R = 3 + d/4, not in check, has pieces) | P1 | Vrzina, SF | +1 ply | low | 2b |
| S7 | RFP + futility + late move pruning (shallow depths) | P1 | SF 170-200 Elo block, Bingoat | big at our depths | low | 2d |
| S8 | LMR (conservative: quiets only, after 3/1 moves, log table) | P1 | SF, Vrzina warning | medium, risky | low | 2c |
| S9 | PVS | P1 | standard | small-medium | none | 2a |
| S10 | Aspiration windows | P1 | Vrzina: no gain | test, may drop | none | 2a |
| S11 | SEE pruning in qsearch, bad captures last | P1 | standard | medium (qsearch size) | high: only when attacker > victim | 2e |
| S12 | Eval cache keyed by TT key | P1 | Python-specific | speed | low | 2f |
| S13 | Enhanced Transposition Cutoff at depth >= 4 | P1 | Schaeffer & Plaat -28% nodes | test | push/pop per child | after 2f |
| S14 | MTD(f) instead of PVS+aspiration | P1 | Schaeffer & Plaat -9-16% leaves | experiment | none | experiment |
| S15 | NODE_LIMIT + UPPERCASE tunables + on_options_changed() | P1 | infra | enables fast tests, SPSA | none | Phase 1 |
| S16 | Forced move -> search the reply (warm TT) | P1 | ours | small | none | Phase 1 |
| S17 | Root draw guard (>= +800) | P1 | Bingoat | saves won games | low | 4a |
| S18 | Generic rules mode (variants) | P1 | finals | survival | low | 4b |
| E1 | Tapered material + PSTs as one linear weight table W | P2 | Vrzina, Ethereal | foundation | low | on v2 |
| E2 | Pawn hash (pawn terms cached by the two pawn bitboards) | P2 | Vrzina 95% hits | speed | saves time | first |
| E3 | Set-wise bitboard pawn terms (fills/shifts, no per-pawn loops) | P2 | standard | speed | saves time | with E2 |
| E4 | Passed pawns by rank (+ king distance in endgame) | P2 | standard | medium | in pawn hash | 3a |
| E5 | Mobility (attacks_mask, minus own pieces, minus enemy pawn attacks) | P2 | Vrzina | big | ~0.4 us/piece | 3b |
| E6 | King attack units (attackers into king zone, >= 2 attackers) | P2 | standard | medium | shares E5 loop | 3b |
| E7 | King shelter + castling-rights bonus (together) | P2 | Vrzina | medium | in pawn hash | 3c |
| E8 | Bishop pair, rooks on (semi-)open files, development | P2 | standard | small each | low | 3d |
| E9 | Can't-win -> 0, mop-up, fifty-move fade | P2 | Bingoat | saves won games | low | 3e |
| T1 | Texel tuning of W (Adam, K fit, material frozen, quiet positions) | P2 | Ethereal, Vrzina | medium-big | offline | after 3e |
| T2 | SPSA of search constants (node-limited, cloud) | P1+P2 | fishtest, +40 report | medium | offline | Mon 8 |
| T3 | Self-distillation / TreeStrap from our own search | P2 | Veness 09 | fallback if engine labels not allowed | offline | experiment |
| F1 | fit_values.py: piece values for a new rule by logistic regression | P2 | lichess/Fairy study | finals | offline | Mon 8 |

## Smart-algorithm notes for Python

- The cost centres (measured): legal move list 27 us, push+pop 4 us, evaluation 4-30 us. Avoid work at
  cut nodes: a legal TT move is searched before generating anything; captures come from
  `generate_legal_captures()`; quiets only if no cutoff yet.
- Everything static goes in tables built at import (5 s free): PSTs, masks, LMR, distances.
- Pawn terms: compute per pawn structure once, cache by `(board.pawns & white, board.pawns & black)`.
- Set-wise pawn evaluation, e.g. white front span = fill north of white pawns; black pawns passed =
  black pawns with no white pawns in their front span on the same and adjacent files; popcounts with
  `int.bit_count()`. No loops over pawns.
- Bind globals and bound methods to locals at the top of hot functions; no `piece_map()`, no
  `is_game_over()`, no `gives_check()` in the search.
