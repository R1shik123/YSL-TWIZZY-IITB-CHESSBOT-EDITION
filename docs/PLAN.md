# PLAN: four agents, two lanes, one bot (4 Dec 2026, deadline 11 Dec 23:59 IST)

## Who does what

| Agent | Kind | Lane | Owns |
|---|---|---|---|
| A1 | chat architect (research + specs + review, sandbox) | Search & Runtime | `docs/specs/p1-*`, `docs/LOG-A1.md` |
| B1 | Claude Code builder, laptop 1 | Search & Runtime | bot.py: constants (search), SEARCH, get_move; `tools/bench.py` |
| A2 | chat architect (research + specs + review, sandbox) | Evaluation, Training & Test infra | `docs/specs/p2-*`, `docs/LOG-A2.md` |
| B2 | Claude Code builder, laptop 2 (+ cloud box) | Evaluation, Training & Test infra | bot.py: constants (eval), EVALUATION; `tools/` (except bench.py) |

Humans relay: architect spec -> builder ("git pull; implement docs/specs/X.md; report"), builder
report -> architect. Architects never edit `my_bot/bot.py`. Builders never invent scope: anything
not in BUILD_SPEC.md or a spec file goes back to their architect as a question.

## Code ownership inside my_bot/bot.py (so two builders don't collide)

Banner comments split the file: `# ===== CONSTANTS: SEARCH =====` (B1), `# ===== CONSTANTS: EVAL =====`
(B2), `# ===== EVALUATION =====` (B2), `# ===== SEARCH =====` (B1), `# ===== ENTRY POINT =====` (B1).
The only interface between lanes is `evaluate(board) -> int` (side to move's view, colour-symmetric)
plus its speed budget: B2 reports microseconds per call from `tools/bench.py --eval` with every change.
B1 adds the banners when Phase 1 lands (v2); until then B2 works only in `tools/`.

## Git workflow (both builders)

1. `git pull --rebase`; `git switch -c p1/<feature>` (or `p2/...`).
2. Baseline = current main: `git show origin/main:my_bot/bot.py > runs/base.py`.
3. Implement; `python tools/check_bot.py` = 0 FAIL; `python tools/bench.py` (speed-only changes must
   keep the node count identical).
4. Screen: `python tools/sprt.py --b runs/base.py --nodes 3000 --adjudicate --elo1 10` on all cores.
5. Confirm (bundles, and anything touching time or endgames): `python tools/sprt.py --b runs/base.py --st 0.25`.
6. H1 -> rebase on main, rerun check_bot, fast-forward merge to main, push, one line in
   `versions/CHANGELOG.md`. H0 -> delete the branch, one line in CHANGELOG ("rejected: ...").
7. Milestones only (v2 = Phase 1, v3 = Phase 2, v4 = Phase 3, v5 = release candidate) are copied to
   `versions/vN.py` and tagged.
Daily at 22:00 IST: integration test, main vs yesterday's milestone at st=0.25 (B1 runs it).

## The feature pipeline (every idea goes through all stages)

SUPERSEDED 5 Dec by docs/PROTOCOL.md (fit before test). Read that first.

PROPOSED (architect, with the evidence) -> SPECIFIED (`docs/specs/...`: exact behaviour, where in the
code, flag name, acceptance) -> BUILT behind a flag on a branch -> VERIFIED (check_bot, bench, self-tests)
-> SCREENED (node SPRT) -> CONFIRMED (time SPRT) -> MERGED -> TUNED (SPSA/Texel later) -> DOCUMENTED
(`docs/ENGINE.md`, for the viva). The registry with priorities and evidence is `docs/FEATURES.md`.
Every feature gets an UPPERCASE flag or constant (e.g. `USE_ETC = True`, `RFP_MARGIN = 90`) so
`tools/sprt.py --a-opt USE_ETC=1 --b-opt USE_ETC=0` can A/B it in one file and `tools/spsa.py` can tune it.

## Test and training throughput (how we run the most games)

- Node-limited screening (`--nodes`): independent of CPU speed and load, so it uses every hyperthread
  and any cloud machine. About 6-8x more games per hour than 0.25 s games on the same laptop.
- Adjudication for screening only (`--adjudicate`): cuts decided and dead games short.
- SPRT stops each test as soon as it is decided; pentanomial statistics (game pairs) are tighter.
- Feature flags + UCI options: A/B and tuning without copying files (tools/uci_bot.py).
- `tools/bench.py`: deterministic node counts catch accidental behaviour changes in speed work with
  zero games.
- Parallel hardware: laptop 1 = B1's tests, laptop 2 = B2's tests, cloud box (Student Pack credits)
  = long jobs (SPSA, data generation, confirmation runs). Time-based runs on cloud machines:
  concurrency <= vCPUs / 2.
- Training: `tools/datagen.py` (fast Chess960 games -> quiet labelled positions), `tools/tune.py`
  (Texel, B2 builds it), `tools/spsa.py` (search and nonlinear constants).

## Schedule

| Day (IST) | Pair 1 (search) | Pair 2 (eval, training, infra) |
|---|---|---|
| Thu 4 | Phase 0-1 (core engine -> v2) | infra on laptop 2 + cloud; eval trace + tuner scaffolding in tools/ |
| Fri 5 | Phase 2a-2c (PVS/aspiration, NMP, LMR+IIR) | take over EVALUATION on v2: linear weights, pawn hash, bitboard pawn terms |
| Sat 6 | 2d-2e (LMP/RFP/futility, SEE), NODE_LIMIT + tunables | 3a-3c (pawns, mobility+king attack, shelter); start data generation |
| Sun 7 | smart algorithms: staged move generation, ETC, eval cache | 3d-3e; first Texel round |
| Mon 8 | v3 milestone; MTD(f) experiment; SPSA of search constants (cloud) | v4 milestone; Texel round 2; finals tools (fit_values.py, variant presets) |
| Tue 9 | Phase 4a-4c (draw guard, generic variants mode, long-game safety) | endgame rules, TreeStrap/self-distillation experiment if time |
| Wed 10 | FEATURE FREEZE 12:00; release candidate v5; full validation | ENGINE.md + README; Stockfish ladder report |
| Thu 11 | only fixes for FAILs/timeouts; team submits by 12:00 | same |
| 12-13 | (rounds run) | analyse published PGNs with blunder_check |
| 13-14 | finals: adapt search to the new rules | finals: fit piece values, presets, tuning under new rules |

## Hard rules for everyone

The arena constraints in TEAM.md; no public engine code or tables (Dolos); no networks or data files
in bot.py; bot.py readable for the viva; never put a token in the repo; never submit (humans do).
