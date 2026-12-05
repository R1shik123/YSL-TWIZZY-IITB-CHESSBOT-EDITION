# Elo plan to submission (A1, 6 Dec) - tracks, expected gains, owners, gates

Measurement: Elo ladder vs Stockfish 1400/1600/1800/2000 on starts_holdout.txt at each milestone;
every change passes a timed SPRT (ts2) on holdout starts. Estimates are rough and not additive.

## Track A - Speed = depth (owner B1; B2 from Mon)          expected +60 to +120
A1 lazy eval (contract in SPEED_PLAN)  A2 one-pass mobility  A3 incremental PST  A4 TT eval (landed)
A5 qsearch pseudo-legal (landed)  A6 gives_check before push (landed)  A7 staged generation
A8 flat tables / locals  A9 0.200 s budget after the Docker time-loss root cause
A10 eval-term cost audit: Elo per microsecond for each term; terms that don't pay are cut or made lazy.

## Track B - Tactics at shallow depth (B1)                   expected +30 to +70
B1 quiet checks in the first qsearch ply  B2 threat-aware quiet ordering  B3 1-ply continuation history
B4 root blunder guard: when time remains after the last iteration, re-check the top two root moves with
   one extra ply + full qsearch and switch if the chosen move loses material  B5 calibrated RFP/futility
   tables + razoring (p1-11, on the current eval)

## Track C - Evaluation knowledge (A2 designs, B1 now / B2 Mon)  expected +40 to +100
C1 threats / hanging pieces from A5 attack sets  C2 cornered bishop (Chess960)  C3 passed-pawn extras
(free path, king distance, rook behind)  C4 king safety: per-piece attack weights, safe checks
C5 outposts, rook on 7th  C6 Chess960 development: minor development + castling availability by move 10
Each term: Texel-fitted (track D), lazy-eval aware, timed SPRT [0, 10].

## Track D - Learning (A2 + B1)                               expected +60 to +150
D1 Texel round 2: Stockfish depth 12 labels, TreeStrap tree samples, regularised, holdouts (tonight)
D2 SPSA #1 search params, D3 SPSA #2 eval scales + tempo (tonight, per NIGHT_PLAN)
D4 Bayesian optimisation for small parameter sets (2-6 params) of each new feature before its SPRT
   (AlphaGo: GP + expected improvement, 50 games per evaluation, observed noise passed to the model)
D5 Texel round 3 after track C terms land (Tue), SPSA #3 joint (Tue night)
D6 learning loop data: every game archived by version (DATA_ORGANISATION.md)

## Track E - Sparring and targeting (B1 + A1)
E1 lichess bot 24/7 under arena rules  E2 analyze_games on every source nightly; the top loss categories
choose the next features  E3 Stockfish ladder at each milestone

## Track F - Release safety (A3 if created, else B1 Wed)
Docker arena emulation, cross-OS timing, memory, check_bot --long, validate.py, viva docs, freeze Thu.

## Calendar
Sat night: D1, D2, D3, E1; speed verified.  Sun: A1-A3, B1-B3, C1-C2, oracle v2.  Mon (B2 back): C3-C6,
A7-A10, D4 on every new feature.  Mon night: D5 data.  Tue: D5 + SPSA #3, B4, A9.  Wed: RC1, Track F.
Thu: freeze, final ladder.  Fri 11 Dec: submit by 18:00 IST.
Targets on the ladder: Sun night +80, Tue night +180, RC1 +220 over today's baseline.
