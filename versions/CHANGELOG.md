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
