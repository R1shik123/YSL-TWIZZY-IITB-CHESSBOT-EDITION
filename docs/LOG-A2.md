# LOG-A2: architect, lane P2 (evaluation, training, test infra)

Newest entry first. Decisions are numbered D-nnn and stay valid until a later entry replaces them.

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
- v2 (`58d03af`): 4.65 us/call (B1's bench, LOG-A1); eval_bench 3.97 / 3.75 (A2 sandbox); B2 laptop pending

Open questions
- Organisers: may we fit our weights to Stockfish-labelled or public position sets? (user asked)
- Node speed of v2 at 3000 nodes: decides D1 size and whether laptop 2 suffices before the cloud box.

Next specs (planned)
- p2-02 on v2: one W table (names from p2-01), PSTs from W at import, pawn hash + set-wise pawn terms (E1-E3).
- p2-03..07: Phase 3 bundles 3a-3e (E4-E9), each behind `USE_EVAL_*` flags so tune.py --check can follow.
- p2-08: fit_values.py + variant presets (F1). Research burst still to do: TreeStrap (Veness 2009) in full.
