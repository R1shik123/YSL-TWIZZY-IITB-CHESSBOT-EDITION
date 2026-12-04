# LOG-A2: architect, lane P2 (evaluation, training, test infra)

Newest entry first. Decisions are numbered D-nnn and stay valid until a later entry replaces them.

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
- v0 skeleton: pending (p2-01 report)
- v2 (`58d03af`): 4.65 us/call (B1's bench, LOG-A1); eval_bench cold/warm pending

Open questions
- Organisers: may we fit our weights to Stockfish-labelled or public position sets? (user asked)
- Node speed of v2 at 3000 nodes: decides D1 size and whether laptop 2 suffices before the cloud box.

Next specs (planned)
- p2-02 on v2: one W table (names from p2-01), PSTs from W at import, pawn hash + set-wise pawn terms (E1-E3).
- p2-03..07: Phase 3 bundles 3a-3e (E4-E9), each behind `USE_EVAL_*` flags so tune.py --check can follow.
- p2-08: fit_values.py + variant presets (F1). Research burst still to do: TreeStrap (Veness 2009) in full.
