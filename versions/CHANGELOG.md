# CHANGELOG (one line per bundle: kept or rejected, with the test that decided it)

v2 P1: core engine (ID alpha-beta, qsearch, TT, ordering, draws, tapered PST eval, forced move, NODE_LIMIT + tunables, bench.py) (SPRT st=0.25 vs v1: H1, Elo +990, 150 games; level2 40-0)
p1-01 B: HARD_MARGIN = 0.095 s (deadline min(70%, limit - 0.095)); safety fix, no SPRT. Referee slowest at 0.25 s: 0.172 s alone, 0.250 s under 8-way load
p1-02: mate on the move that reaches the 50-move/200-ply limit + cheap insufficient-material guard; bug fix, no SPRT. bench 609904 unchanged, 57.8k -> 59.3k nodes/s; selftest 2/2 (v2: 0/2)
p2-02 3a: rejected A4 pawn structure (SPRT st=0.1 [0, 10]: H0, Elo -20.55 +/- 13.90, 948 games).
p2-02 3b: rejected A5 mobility and king attack (SPRT st=0.1 [0, 10]: H0, Elo -98.12 +/- 34.87, 338 games).
p2-02 3c: rejected A6 king shelter (SPRT st=0.1 [0, 10]: H0, Elo -54.78 +/- 22.67, 454 games).
p2-02 3d: rejected A7 bishop pair, rook files and development (SPRT st=0.1 [0, 10]: H0, Elo -41.97 +/- 20.47, 574 games).
p2-02 3e: rejected A8 endgame rules (SPRT st=0.1 [0, 10]: H0, Elo -15.17 +/- 14.52, 1558 games).
rejected row 1 2b null move (USE_NMP=False, code kept behind the flag): SPRT st=0.25 vs main H0, Elo -28 +/- 28, 434 games (+156 =87 -191); both engines had 11-12 time losses
p1-06 screens (nps-scaled 10000 nodes, no adjudication, [0, 20], Actions; A/A exact): NMP H1 Elo +11.7 +/- 9.0 (3072 games); RFP H1 +67.9 +/- 11.0 (2880); FUT H1 +49.0 +/- 10.6 (2848) -> USE_NMP/USE_RFP/USE_FUT default True, bench 260911
rejected LMP: H0 -386 +/- 96 (128 games); conservative LMP_DEPTH=2 LMP_BASE=5 H0 -255 +/- 74 (128); suspected bug (WAC 10000 nodes 97/300 vs 157/300 without, same mean depth). Row 2 bundle RFP+FUT+LMP H0 -187 (LMP's loss)
rejected PVS (code kept behind the flag): H0 Elo -13.8 +/- 10.6 (2848 games)
v3 = v2 + NMP + RFP + FUT: confirmed st 0.25 timed on Actions vs versions/v2.py [0, 20]: H1 Elo +12.8 +/- 7.9, nElo +14.3, 5952 games, 0 time losses, slowest move 0.211 s
ts1 p1-07 LMR + IIR (conservative LMR: quiets, depth >= 3, after 3/2 moves, R <= 1 below depth 6, never killers or checks): st 0.25 vs main H1, Elo +28.3 +/- 15.3, nElo +32.8, 1488 games -> USE_LMR/USE_IIR default True, bench 129092
ts1 calibration RFP only vs v2 (p1-07): H0, Elo -33.7 +/- 28.8, 496 games (screen said +67.9)
