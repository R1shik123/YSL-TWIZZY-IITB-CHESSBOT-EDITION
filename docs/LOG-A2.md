# LOG-A2: architect, lane P2 (evaluation, training, test infra)

Newest entry first. Decisions are numbered D-nnn and stay valid until a later entry replaces them.

## 6 Dec 2026 (Sun): T-b, Texel round 1, the continuous loop

- T-b (A5 off vs main, ts2 st 0.25): H0, Elo -57.2 +/- 15.4, 1550 games: mobility stays (be0a705).
- Texel round 1 (p2-03) on D1-A + D2: C1 lam 0.5 H1 +29.3 +/- 13.8 (1984 games), merged 584ae00;
  C2 results-only H0 -5.8 (1984 games). K = 0.00533; holdout MSE 0.03607 -> 0.03507; vs result 0.1231 -> 0.1207.
- D-025 Search-score labels beat results-only for us (C1 vs C2): the loop tries lam 0.5 and 0.25.
- D-026 docs/prompts/B2-loop.md: B2 runs Texel rounds on its own until the freeze (Wed 10 Dec 12:00 IST):
  fresh games from current main (Actions, datagen's 4 slots) -> two newest game sets relabelled by current main at
  8000 nodes -> two candidates (lam 0.5 / 0.25, warm start from main's W) -> offline gate (holdout down,
  vs-result not up, |change| <= 60) -> timed farm SPRTs vs main -> merge the better H1. Two rounds without H1
  stop the loop. Needs new tune.py options --init / --step / --max-change (tune.py starts from features.W today).
- Open for the user / A1: D1-080 proposes Track R (lean board) for B2 from Monday. The loop runs mostly on
  machines, so B2 can do both; B2-loop.md puts Track R after the loop, eval_bias and p2-04 unless A1 assigns it.

## 5 Dec 2026 (Sat), 15:30 UTC: T-a H1, review of B2's burst, D2 started

- T-a (A4-A8 all on vs off, timed ts1 st 0.25, Actions, [0, 20]): H1, Elo +76.9 +/- 28.3, 496 games, LLR +5.96,
  0 time losses (ef22270). All five eval terms are on in main. B2 also pushed: speed pass + void lines
  (7ab6584), eval_bias.py (6155b96), relabel.py (150e5cf, 2baabac).
- A2 checks on main: tune.py --check 2000/2000 with all flags; mirror 0 mismatches; eval_bias --selftest
  PST_N 0.502, mobility 1.998-2.001 (max family error 0.006); relabel.py identical output on two runs
  (60 rows, 2000 nodes, ~13 rows/s on one sandbox core; depths 1-4 there).
- Eval cost after the speed pass (sandbox, cumulative): off 3.32, A4 3.83, A5 9.82, A6 12.29, A7 13.85,
  A8 14.77 us. No gain from the speed pass within sandbox noise; A6 grew +1.6 us from the castling term.
- D-023 `board.clean_castling_rights()` costs 0.92 us a call (raw attribute 0.05 us). Raw `castling_rights`
  equalled the clean value in all 34,783 positions of 400 random Chess960 playouts (A2 test). B2: use the raw
  attribute in A6 and features.py.
- D-024 T-b next: A5 off vs main (H1 = removal pays -> drop A5; H0 = keep). Then Texel round 1 (p2-03) on
  D1-A + D2.
- D2 on Actions: run 47535221242, 8 shards x 750 games, 3000 nodes, seed 7000, main 686305b (eval on, LMR, IIR).

Cross-lane, for A1 / B1
- `_key_std` (SEARCH) calls `b.clean_castling_rights()` for every key: ~0.9 us per node. `b.castling_rights`
  gives the same value in played positions (D-023), so the swap is a pure speed change (bench node counts may
  shift because keys change). A1's call.

## 5 Dec 2026 (Sat), afternoon: new protocol, eval-bias diagnostic

- D-020 Adopted A1's p1-07 for P2: eval decisions only from timed Actions SPRTs (st 0.25, plain Chess960
  starts, no adjudication, [0, 20], <= 8 shards). My random-6-ply book is A1's prime suspect for the
  several-fold overstated screens: it stays for datagen (positions only) and determinism checks, not for
  decisions. My amendment-1 protocol (node knowledge screens) is withdrawn.
- D-021 Eval re-run order (p2-02 amendment 3): all five terms together first (one ~1 h test), then
  leave-mobility-out on H1, or cheap terms / mobility / shelter+endgame separately on H0.
- D-022 p2-05 eval_bias.py: Stockfish's score regressed on our evaluation's FAMILY contributions (one
  multiplier per family, bootstrap by game) plus candidate missing terms, on analyze_games.py moves.csv
  (no extra Stockfish time). Diagnostics only; weights still from Texel on our data or timed SPRTs (D-001).
- A1's review (docs/reviews/2026-12-05-A1-full-review.md) independently confirms B2's A4-A8 code: mirror
  symmetric with all terms (586 positions), parity 2000/2000, no exceptions in any variant under fuzzing.

## 5 Dec 2026 (Sat): Actions slot split with A1's farm

- D-018 datagen.yml capped at `max-parallel: 4` (LOG-A1 D1-023: farm-batch.yml takes 16 of the account's 20
  job slots). Extra shards queue. D1-A (run 47391086550) had already finished 18:11-18:32 UTC on 4 Dec, all 10
  shards successful, so it never overlapped the farm.
- D-019 The repo is public now (user decision, LOG-A1 D1-022). datagen artifacts are self-play PGNs, readable by
  any GitHub user while they exist: retention cut from 14 to 3 days for new runs. D1-A's artifacts were made
  with 14 days: B2 downloads them (`gh run download 47391086550 -D data/actions/`), then deletes them
  (`gh api -X DELETE repos/R1shik123/YSL-TWIZZY-IITB-CHESSBOT-EDITION/actions/artifacts/<id>` per artifact).

## 4 Dec 2026 (Fri), late: compute on GitHub Actions, opening-book wrap

- D-016 `.github/workflows/datagen.yml` (manual dispatch only, never on push): sharded node-limited datagen, up to
  20 jobs x 2 vCPU, one PGN artifact per shard (`gh run download <id> -D data/actions/`). Tested twice
  (runs 47390370804, 47390869183: success). A2 started D1-A: run 47391086550, 10 shards x 500 games,
  3000 nodes, seed 5000, bot my_bot (main c81cfce = v2 eval, flags off). Expected ~250-300 runner-minutes.
- D-017 Book wrap: 11,520 openings < 20,000 games, and fastchess cycles the shuffled book, so a 20k-game D1 on
  the r6 book replays ~8,500 identical games. Fixed in c81cfce: datagen builds a fresh book with 1.25 x games
  distinct openings by default (8 random quiet plies, same seed as fastchess's order); each Actions shard
  builds its own 19,200-line book. Safety net: `datagen extract` now drops duplicate games (same start + moves).
- Verified depth per setting on 12 middlegames (A2 sandbox): st 0.1 default margin = depth 1-2; st 0.1 with
  HARD_MARGIN 0.03 = depth 3-4; st 0.25 = depth 3-5 (Round 1).

## 4 Dec 2026 (Fri), night: p2-02 review, void SPRTs, p2-03 and p2-04 written

B2 delivered p2-02 Part 0 (7705fa4) and Part 2 (9bcd975), then five H0s (3a-3e) at st=0.1 within an hour.
A2 re-ran `tune.py --check my_bot --sections` for all six cumulative sets: 2000/2000 each (the code matches
features.py exactly). Eval cost in A2's sandbox (us/call, 2000 sample positions): flags off 3.01 (the refactor
is faster than v2's 3.97), +A4 3.17, +A5 9.46, +A6 10.35, +A7 11.76, +A8 12.96; alone: A5 9.0, A6 3.9, A7 4.2,
A8 3.8. A5 costs 6 us where A2's prototype needed ~4 (module-attribute lookups and branches in the loop).

- D-012 The five H0s are VOID: st=0.1 with HARD_MARGIN 0.095 gives each move min(70, 5) = 5 ms of search.
  A2's p2-02 omitted the `HARD_MARGIN=0.03` override that A1's p1-03 already prescribes. Own error.
- D-013 Eval protocol (p2-02 amendment): node-limited knowledge screen per flag (cost excluded), speed pass,
  then a cumulative time test at st=0.1 + HARD_MARGIN=0.03 (70 ms), phase confirm at st=0.25.
  A flag failing at Appendix A weights is retried after Texel round 1.
- D-014 T1 (p2-03): relabel D1 positions with main's best search at 8000 nodes (fresh search state per row),
  three candidates (all sections lam 0.5; all sections lam 1.0; screened sections lam 0.5), an overfitting gate
  before any games, then node SPRT (weight changes keep cost per node, so a node SPRT decides).
- D-015 F1 (p2-04): fit_values.py gen/fit (ianfab's method: material difference + side to move, positions
  after material changes dropped, bootstrap by game); test on D1 must give ~1:3:3:5:9. Variant presets for
  crazyhouse/atomic from ianfab's fits; pockets, KotH, 3check terms behind a per-board-type switch.

Cross-lane, for A1 / B1
- BUILD_SPEC 4b's evaluate parts (king None, pockets) move to B2 (EVALUATION), spec p2-04. 4b's search parts
  (variant end, disabling null move/pruning) stay with B1.
- Same pitfall for any st=0.1 screen: without `--a-opt HARD_MARGIN=0.03 --b-opt HARD_MARGIN=0.03` the bot
  searches 5 ms a move (p1-03 already says so; repeated here because B2 hit it).

## 4 Dec 2026 (Fri), evening: review of B2's p2-01, data pipeline audit

B2 pushed p2-01 directly to main (73774d2 P2-0, bcda9bf + 9dbdc92 P2-1; author shows as "Codex").
Re-run in A2's sandbox: `tune.py --check my_bot` 2000/2000 on v2; exact_eval mirror test 0 mismatches with
A4-A8 on; `--selftest` holdout MSE 0.001297 -> 0.000003, correlation 0.971 over 240 weights; eval_bench v2
3.97 cold / 3.75 warm us (sandbox; v1 skeleton 1.10). features.py read line by line against Appendix A: correct.
cloud_setup.sh: token handling correct (command-local header, credential helper off, traces off). Minor: no
fastchess Linux arm64 asset exists, so ARM boxes fail at download (build from source there).
End-to-end test on v2: 24 games at 1000 nodes in 49 s (1 core), extract 228 positions, tune runs.

Bugs found (fixed or specified)
- Node-limited games replay identically from the same opening (A2 test: game0 == game2). 960 starts = at most
  1920 distinct node-limited games; datagen's -repeat made both games of each pair identical. FIXED by A2 in
  58fb392: tools/make_book.py + tools/books/chess960_r6.epd (11,520 balanced positions), default for --nodes
  in sprt.py, spsa.py, datagen.py; datagen plays one game per opening. Time-based runs keep chess960.epd.
- uci_bot reports mates and forced moves as `score cp 0`, which datagen turns into 0 labels. Spec: p2-02 Part 0.
- A2 spec error: PST file-mirror tying must exclude K and R (castling squares c/g, d/f are not mirrors).
- tune.py tunes every section even when the bot lacks it: p2-02 adds --sections.
- data/ was not git-ignored: fixed with this commit.

Decisions
- D-008 D1 starts now on v2 (laptop 2 idle while B2 codes): 20,000 games, 3000 nodes, randomised book,
  10 positions/game. Positions and results are kept; scores will be relabelled by the strongest version before
  each Texel round (Ethereal: labels from a deeper search of the sampled positions).
- D-009 Eval flags are `USE_EVAL_A4` .. `USE_EVAL_A8` (B2's tune.py convention); `bot.W` is a dict keyed by
  features.NAMES. features.py is the reference implementation: every flag set must pass --check 2000/2000.
- D-010 Eval bundles are SPRTed by time (st 0.1, [0, 10]), not nodes: they add cost per node (agrees D1-005).
- D-011 Mobility uses python-chess's attack tables directly (2.1x faster than attacks_mask in A2's sandbox).

Cross-lane, for A1 / B1
- Any node-limited SPRT run before 58fb392 that went past ~1920 games counted duplicate game pairs. From
  58fb392 on, `sprt.py --nodes` uses the 11,520-position book automatically (no flag needed).
- p2-02 will raise evaluate's cost roughly 2-3x with all flags on (sandbox estimate 4 -> 9-12 us). Evaluate was
  18% of search time in A1's profile, so B1's eval cache (S12) and qsearch stand-pat paths matter more.

## 4 Dec 2026 (Fri), later

Checked origin: no B2 commits or p2 branch yet (B2 told to push only after acceptance). v2 is on main
(`58d03af`, SPRT vs v1 H1 +990, 150 games; then p1-01/p1-02 at `161049c`). Banners present.
v2 review (EVALUATION, CONSTANTS: EVAL): A1-A3 match Appendix A, except the taper rounds toward zero
instead of flooring, so mirrored positions are exactly opposite. Kept: better than the spec.
- D-007 All eval divisions round toward zero (taper, A8 fade). p2-01 exact_eval amended to match.

## 4 Dec 2026 (Fri)

State read: main `a784e09`, bot.py = v0 skeleton (material only), B1 on Phase 1, no v2 yet, no p2 work.
Spec pushed: `docs/specs/p2-01-tuning-tools.md` (P2-0 env + cloud_setup.sh, P2-1 features.py,
tune.py, eval_bench.py, datagen game/ply columns). B2 works only in tools/ until v2 banners land.

Decisions
- D-001 Data source: our own engine only (`datagen.py gen --engine my_bot`) until the organisers answer
  RESEARCH.md section 7 Q1 (engine-labelled / public positions). Asked the user to get the answer.
- D-002 First campaign D1 waits for v2 (skeleton games are 1-ply material play: useless labels).
  Recipe then: calibration run of 200 games at `--nodes 3000` to measure games/hour, then >= 10,000
  games, `extract --per-game 10 --skip-plies 8` (few positions per game: Grant 2.2).
- D-003 Labels: `lam = 0.5` blend of result and sigmoid(our search score). The search score at
  3000 nodes is a deeper-than-static teacher (self-distillation, T3 / RootStrap-like, Veness 2009);
  the result keeps it honest. Always also report holdout MSE vs result alone (common yardstick
  when comparing lam values).
- D-004 Overfitting control: holdout split by game, early stopping on holdout loss, material frozen,
  PST file-mirror tying; nothing merges without an SPRT (node screen, then st=0.25).
- D-005 Eval speed number = `tools/eval_bench.py` cold and warm us/call (PLAN.md's "bench.py --eval").
  Every B2 report carries it; A2 tracks it below.
- D-006 King attack (A5) and mop-up (A8) are offsets, not Texel weights, in round 1. Candidate for
  Ethereal's linear-safety-plus-final-function method (Grant 1.4) once the linear tune works.

Eval speed history (us/call, cold / warm)
- v1 skeleton: 1.10 / 1.03 (A2 sandbox)
- p2-02 9bcd975 (A2 sandbox, min of 4 passes): flags off 3.01; cumulative A4 3.17, A5 9.46, A6 10.35, A7 11.76, A8 12.96
- main ef22270 (all on, speed pass + castling term): off 3.32; A4 3.83, A5 9.82, A6 12.29, A7 13.85, A8 14.77; eval_bench 22.1 cold / 14.9 warm
- v2 (`58d03af`): 4.65 us/call (B1's bench, LOG-A1); eval_bench 3.97 / 3.75 (A2 sandbox); B2 laptop pending

Open questions
- Organisers: may we fit our weights to Stockfish-labelled or public position sets? (user asked)
- Node speed of v2 at 3000 nodes: decides D1 size and whether laptop 2 suffices before the cloud box.

Next specs (planned)
- p2-02 on v2: one W table (names from p2-01), PSTs from W at import, pawn hash + set-wise pawn terms (E1-E3).
- p2-03..07: Phase 3 bundles 3a-3e (E4-E9), each behind `USE_EVAL_*` flags so tune.py --check can follow.
- p2-08: fit_values.py + variant presets (F1). Research burst still to do: TreeStrap (Veness 2009) in full.
