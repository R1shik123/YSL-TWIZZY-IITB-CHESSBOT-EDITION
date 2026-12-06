# CHANGELOG (one line per bundle: kept or rejected, with the test that decided it)

v2 P1: core engine (ID alpha-beta, qsearch, TT, ordering, draws, tapered PST eval, forced move, NODE_LIMIT + tunables, bench.py) (SPRT st=0.25 vs v1: H1, Elo +990, 150 games; level2 40-0)
p1-01 B: HARD_MARGIN = 0.095 s (deadline min(70%, limit - 0.095)); safety fix, no SPRT. Referee slowest at 0.25 s: 0.172 s alone, 0.250 s under 8-way load
p1-02: mate on the move that reaches the 50-move/200-ply limit + cheap insufficient-material guard; bug fix, no SPRT. bench 609904 unchanged, 57.8k -> 59.3k nodes/s; selftest 2/2 (v2: 0/2)
p2-02 3a void: st=0.1 with HARD_MARGIN 0.095 = 5 ms search
p2-02 3b void: st=0.1 with HARD_MARGIN 0.095 = 5 ms search
p2-02 3c void: st=0.1 with HARD_MARGIN 0.095 = 5 ms search
p2-02 3d void: st=0.1 with HARD_MARGIN 0.095 = 5 ms search
p2-02 3e void: st=0.1 with HARD_MARGIN 0.095 = 5 ms search
p2-02 T-a: A4–A8 enabled (Actions ts1 st=0.25 [0, 20]: H1, Elo +76.9 +/- 28.3, 496 games, LLR +5.96, 0 time losses).
p2-02 T-b: A5 retained (A5 off vs main, Actions ts2 st=0.25 [0, 20]: H0, Elo -57.2 +/- 15.4, 1550 games, LLR -18.54, 0 time losses).
rejected row 1 2b null move (USE_NMP=False, code kept behind the flag): SPRT st=0.25 vs main H0, Elo -28 +/- 28, 434 games (+156 =87 -191); both engines had 11-12 time losses
p1-06 screens (nps-scaled 10000 nodes, no adjudication, [0, 20], Actions; A/A exact): NMP H1 Elo +11.7 +/- 9.0 (3072 games); RFP H1 +67.9 +/- 11.0 (2880); FUT H1 +49.0 +/- 10.6 (2848) -> USE_NMP/USE_RFP/USE_FUT default True, bench 260911
rejected LMP: H0 -386 +/- 96 (128 games); conservative LMP_DEPTH=2 LMP_BASE=5 H0 -255 +/- 74 (128); suspected bug (WAC 10000 nodes 97/300 vs 157/300 without, same mean depth). Row 2 bundle RFP+FUT+LMP H0 -187 (LMP's loss)
rejected PVS (code kept behind the flag): H0 Elo -13.8 +/- 10.6 (2848 games)
v3 = v2 + NMP + RFP + FUT: confirmed st 0.25 timed on Actions vs versions/v2.py [0, 20]: H1 Elo +12.8 +/- 7.9, nElo +14.3, 5952 games, 0 time losses, slowest move 0.211 s
ts1 p1-07 LMR + IIR (conservative LMR: quiets, depth >= 3, after 3/2 moves, R <= 1 below depth 6, never killers or checks): st 0.25 vs main H1, Elo +28.3 +/- 15.3, nElo +32.8, 1488 games -> USE_LMR/USE_IIR default True, bench 129092
ts1 calibration RFP only vs v2 (p1-07): H0, Elo -33.7 +/- 28.8, 496 games (screen said +67.9)
v4 = main 5af38cb (v3 + p1-08 fixes + LMR/IIR + eval A4-A8, p1-11 code off): fixed reference for confirmations; bench 133480 nodes, 33.9k nodes/s, selftest 12/12
p2-03 C1: Texel round 1 weights on D1-A + D2, K=0.00532611584, holdout MSE 0.036065 -> 0.035065, result MSE 0.123111 -> 0.120686 (Actions ts2 st=0.25 [0, 20]: H1, Elo +29.3 +/- 13.8, 1984 games, LLR +7.37, 0 time losses).
p2-03 C2: results-only weights dropped (Actions ts2 st=0.25 [0, 20]: H0, Elo -5.8 +/- 14.0, 1984 games, LLR -5.35, 0 time losses).
ts2 base 06b0ef7 v4 ablation RFP off vs main: H0, Elo -30.0 +/- 17.0, 1116 games -> RFP stays on
ts2 base 06b0ef7 v4 ablation LMR+IIR off vs main: H0, Elo -28.8 +/- 13.5, 1984 games -> LMR+IIR stay on
ts2 base 06b0ef7 rejected p1-11 RFP table (USE_RFP_TABLE): H0, Elo -6.1 +/- 12.8, 1984 games
ts2 base 06b0ef7 rejected p1-11 futility table (USE_FUT_TABLE): H0, Elo -3.9 +/- 9.6, 1984 games
ts2 base 06b0ef7 rejected p1-11 razoring (USE_RAZOR): H0, Elo -8.1 +/- 10.1, 1984 games
ts2 base 06b0ef7 rejected p1-11 threat-aware ordering (USE_THREAT_ORDER): H0, Elo -10.9 +/- 11.3, 1984 games
ts2 base 06b0ef7 rejected p1-11 continuation history (USE_CONT_HIST): H0, Elo +1.7 +/- 8.7, 3968 games
ts2 base 06b0ef7 rejected countermove (USE_CM): H0, Elo -0.9 +/- 11.1, 1984 games
docker base 55cf8f9 p1-12 budget min(0.80 T, T - 0.050): not adopted (1 time loss in 608 Docker games, slowest 0.301 s; old budget 0 losses, slowest 0.162 s)
speed base 19f7f79 (pure, bench 156843 unchanged): 1 pseudo-legal qsearch captures +2.4%, 3 gives_check before push +1.5%, 4 TT-stored static eval +0.6% (31.9k -> 33.3k nodes/s); staged generation and flat history tables ~0, not kept
ts2 base dfd18be TT key fix (correctness, D1-065): hash() folds bits 61-63 onto 0-2, so h8/c1-type positions shared a key; top bits added. SPRT [0, 10] stopped at Elo -3.0 +/- 7.9, 3720 games (interval includes 0) -> merged as a correctness fix; bench 156843 -> 157328; TT-eval assert (D1-057) 38,458 reused evals == evaluate()
docker base b89e686 p1-16 deadline T - 0.076 s (0.174 / 0.424 / 0.924) vs min(0.70 T, T - 0.095), holdout starts, [0, 10]: H1, Elo +44.7 +/- 13.3, 1984 games, 0 time losses; validation 0.5 s / 1.0 s: 0 losses in 35.5k / 13.3k moves, max 0.458 / 0.930 s; import warm-up 0.15 s
night base f6f5a05 USE_SEE=1 (SEE pruning/ordering) vs main, holdout starts, ts2 st=0.25 [0, 10]: H1, Elo +123.3 +/- 29.5, nElo +139.4, 496 games, LLR 4.80, 0 time losses -> USE_SEE default True; bench 157328 -> 118200
night base a10290a p1-14 QS checks (USE_QS_CHECKS=1, QS_CHECK_MARGIN=453 from CLOP) vs main, holdout starts, ts2 st=0.25 [0, 10]: H1, Elo +10.2 +/- 7.8, nElo +11.9, 5580 games, LLR 3.18, 0 time losses -> defaults True / 453; bench 118200 -> 141879
night base f6f5a05 aspiration windows (USE_ASP=1, ASP_WINDOW=81 from CLOP) on top of SEE + QS checks, holdout starts, ts2 st=0.25 [0, 10]: H1, Elo +16.1 +/- 10.6, nElo +20.9, 2480 games, LLR 3.25, 0 time losses -> defaults True / 81; bench 141879 -> 140811
night base f6f5a05 rejected trapped pieces (USE_TRAPPED=1, CORNERED_BISHOP=63, TRAPPED_ROOK_MG=54 from CLOP) on top of SEE, holdout starts, ts2 st=0.25 [0, 10]: H0, Elo -44.7 +/- 19.4, nElo -50.5, 992 games, LLR -4.45, 0 time losses -> code deleted (dead code modelled on Stockfish 11 = similarity-check risk)
night base f6f5a05 rejected PVS (USE_PVS=1) on top of SEE + QS checks + aspiration, holdout starts, ts2 st=0.25 [0, 10]: H0, Elo -56.2 +/- 19.6, nElo -63.0, 992 games, LLR -5.38, 0 time losses -> stays behind its flag (off)
switches (off, bench 140811 unchanged): LMP never prunes a checking move (check test last, only when LMP would prune; WAC 10k nodes with USE_LMP=1 227/300 vs main 208/300, was 97/300 before); USE_TT_KEEP (UPPER-bound store keeps the slot's old move for the same position; WAC 208/300, same positions as main; bench with it 134831)
docker night 1 (6 Dec) HARD_MARGIN 0.076 -> 0.060 (deadline 0.190 / 0.440 / 0.940 s): all 7 M = 60 Docker runs (0.25 s x2, 0.25 s with 4 games per container x2, 0.5 s x2, 1.0 s), 4,416 games, ~590k timed moves, 0 time losses, 3 moves over T (worst +13 ms; rule: <= 25 ms over T); bench 140811 unchanged; check_bot now WARNs on moves > 75% of T (0.190 s = 76%), 0 FAIL
switches (off, bench 140811 unchanged; branch p1/history): p3-02 capture history USE_CAPT_HIST (CH_DIV 16; bench on 141155, WAC 10k 208/300 = main, same positions) and p3-01 pawn correction history USE_CORR (CORR_WMAX 128, CORR_LIMIT 64, CORR_PCT 100; bench on 152151, WAC 206/300, -2: WAC.041, WAC.146; TT keeps the raw eval, DEBUG_TT_EVAL clean; after bench |entry| <= 12955 of 16384)
trim (branch p1/trim, for the FastBoard merge's size budget): rejected code deleted - PVS (H0 -13.8, -56.2), countermove (H0 -0.9), continuation history (H0 +1.7), threat-aware ordering (H0 -10.9), RFP/futility depth tables and razoring (H0 -6.1 / -3.9 / -8.1); out-of-date file header rewritten. bench 140811 unchanged, and unchanged with each remaining switch on (CAPT_HIST 141155, CORR 152151, LMP 71045, TT_KEEP 134831); 85,600 -> 79,183 bytes; long search comments and docstrings moved to docs/ENGINE.md ("Code notes moved from bot.py"), one-line comments kept: -> 75,652 bytes (main + FastBoard ~95.2 KB)
R2_PARAMS (branch p1/r2params, on p1/trim): empty dict of Round 2 values for the 17 SPSA parameters, applied once per game by get_move when time_limit >= 0.45 (globals + on_options_changed, 0.9 ms, inside the move's own clock); empty = identical play, bench 140811 unchanged; tested: untouched at 0.25 s, applied at 0.5 s, LMR table rebuilt
