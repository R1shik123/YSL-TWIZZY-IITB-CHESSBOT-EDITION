# LOG-A1: architect, lane P1 (search and runtime)

Newest entry first. Decisions are numbered D1-nnn and stay valid until a later entry replaces them.

## 4 Dec 2026 (Fri)

v2 landed on main (58d03af, "v2 P1: core engine", SPRT st=0.25 vs v1: H1, +990 Elo, 150 games).
check_bot 0 FAIL / 0 WARN, validate PASSED, peak 25 MB, bench 609,904 nodes at 57.9k nodes/s (depth 5,
8 positions, deterministic), eval 4.65 us/call, level2 40-0-0. EVALUATION and CONSTANTS: EVAL are B2's
from now on (PLAN.md). Spec for B1: docs/specs/p1-01-phase2.md.

Decisions
- D1-001 Phase 1 depth gate (middlegames >= 4 at 0.25 s) waived for v2: measured middlegames reach
  depth 2-3 because an open middlegame needs ~28k nodes for depth 4 without pruning (0.5 s at 58k n/s).
  Pruning (Phase 2) is the fix; targets moved to Phase 2 (>= 4 after LMR, >= 5 at v3).
- D1-002 Position keys: B1's _key_std (same fields as _transposition_key, en passant "none" = 64) is
  accepted: Python 3.11's hash(None) is address-based, which made bench non-deterministic. Variants
  keep hash(_transposition_key()), whose None is consistent within one process.
- D1-003 Time safety: deadline = min(HARD_STOP * T, T - HARD_MARGIN), HARD_MARGIN = 0.095 s. Unloaded
  the referee measured 0.209 s with the search stopping at 0.175 s (about 34 ms of overhead); under
  overload it reached 0.302 s (would be a loss: kill at 0.30 s). Costs about 11% of Round 1 search time.
  Open question for the organisers (user asked): how many games run at once on the arena laptop?
- D1-004 Phase 2 order changed to front-load the biggest depth gains: NMP, RFP/futility/LMP, PVS,
  LMR+IIR, then aspiration (Vrzina: neutral, may stay off), SEE, speed.
- D1-005 Test modes: node-limited screening only for changes that keep the cost per node (pruning,
  reductions, PVS); anything adding work per node (SEE, ETC, eval terms) is screened by time.
  Apple Silicon: time-based concurrency <= performance cores - 1 (efficiency cores skew time tests).

### 4 Dec, A1 deep review of v2 (sandbox: Python 3.12, 1 core)
- Reproduced bench exactly (609904 nodes, deterministic); 69.7k nodes/s here vs 57.9k on B1's Mac.
- Profile, 3 middlegames depth 5: python-chess move generation 31% (generate_legal_moves cumulative),
  evaluate 18% (4.7 us/call), push 15%, is_check/checkers 6%, order_moves 6%, insufficient-material 3%.
- D1-006 BUG (fixed by p1-02): mates delivered by the move reaching halfmove 100 or ply 200 were scored
  as draws (referee scores the mate first). Prototype fix verified on both FENs, bench nodes unchanged.
- D1-007 Insufficient-material guard (pawns|rooks|queens present -> skip the call), standard boards:
  +3-4% nodes/s, identical nodes.
- D1-008 Staged move generation (S5) prototyped: TT move, captures+queen promotions, killers, quiets.
  Only ~1% faster at v2 (double generation at all-nodes eats the savings at cut-nodes). Deprioritized;
  re-measure after PVS/LMR, when null-window cut nodes dominate.
- D1-009 Capping check extensions at ply < 2*root_depth changed nothing at depth 5 (identical nodes):
  not needed now.
- D1-010 Referee overhead: Linux sandbox 4 ms (slowest 0.179 s vs internal 0.175 s); B1's Mac 34 ms.
  Platform-dependent, so HARD_MARGIN = 0.095 stays (covers ~145 ms of overhead incl. tolerance).
- D1-011 NMP default R: Heinz (1999, CPW "Depth Reduction R"): R=2 below depth 7, R=3 above; fixed R=3
  is aggressive at our depths. NMP lands with NMP_BASE = 2, then A/B NMP_BASE=3 vs 2 by option.
- Known gap for Phase 4b: qsearch stands pat on a position whose game already ended by variant rules
  (atomic king explosion, king of the hill), so 4b must add the is_variant_end() check to qsearch too.

### 4 Dec, A1 prototypes on v2 (bench depth 5; WAC first 60 positions at 10k nodes)
| variant | bench nodes | nodes/s | bench time | WAC 60 |
|---|---|---|---|---|
| v2 + p1-02 fix | 609904 | 65.8k | 9.27 s | 44 |
| + NMP (R = 2 + d/4) | 502242 | 73.0k | 6.88 s | 45 |
| + NMP (R = 3 + d/4) | 502242 (depth 6: 1321739 vs 1324349 for R=2) | 74.1k | 6.78 s | 45 |
| + NMP + RFP + futility + LMP | 76837 | 37.3k | 2.06 s | 43 |
- D1-012 NMP R=2 vs R=3 is irrelevant at depth <= 6 (null searches reach qsearch either way):
  dropped the planned NMP_BASE A/B; keep NMP_BASE = 2 (Heinz: safer tactically).
- D1-013 The shallow-pruning bundle is the big one (-85% nodes, -70% time at fixed depth) but it adds
  a static evaluate() at every interior node, so nodes/s halves. CORRECTION to D1-005: NMP and the
  RFP/futility/LMP bundle change the cost per node, so they are screened by TIME (st=0.25, elo1 20);
  node-limited screening stays for PVS and LMR only.
- D1-014 New tool tools/epd_test.py + tools/books/wac.epd (Win At Chess, 300): deterministic tactical
  solve rate at a node budget, parallel, --compare two bots. v2: 44/60 at 10k nodes. Pushed by A1
  (tested; B2 busy); A2 informed via this log.

### 4 Dec, B1 throughput
- D1-016 B1's Mac gives 3 performance cores to timed SPRTs, so time is the bottleneck. p1-03: B1 codes
  rows 2-7 + 4a/4b behind flags while SPRTs run (no CPU-heavy commands then), tests are flag A/Bs on
  one file, run back to back. Time screens at st=0.1 with HARD_MARGIN=0.03 on both engines (the
  0.095 s margin leaves 5 ms at 0.1 s); confirmations stay at 0.25 s with the real margin.

### 4 Dec, testing-speed research (docs/TESTING_RESEARCH.md) -> spec p1-04
- D1-017 SPRT budget math (Van den Bergh, normalized Elo): worst case ~1.05M/(elo1-elo0)^2 games;
  [0,10] ~10k games, [0,20] ~2.6k, [0,40] ~650. Screens use [0,20]; [0,10] only on big machines.
- D1-018 Keep balanced Chess960 starts: efficiency ~ sqrt(d(1-d)) peaks at 50% draws; our shallow
  engine draws far less, so fishtest-style biased books would hurt. Measure (C2) before any change.
- D1-019 Pentanomial pairs must stay together in any distributed setup (accounting identity);
  vendored vdbergh LLRcalc.py (MIT) as the single LLR implementation for the farm.
- D1-020 Compute: Codespaces (120 core-hours free per account, up to 32 cores, blocked not billed at
  quota) is the best immediate source; Actions minutes stay with A2's datagen; OpenBench too heavy.
- D1-021 Realism: devcontainer parity (bench node counts identical across machines), timed games
  only on physical cores, OpenBench-style time scaling by measured nodes/s when pooling machines,
  two-stage testing (screen, then 0.25 s confirmation without adjudication).

### 4 Dec, repo goes public for the testing experiment (user decision)
- D1-022 Pre-publication secret scan of ALL history (every branch and tag): neither shared token string,
  no token-shaped strings (ghp_/github_pat_/AWS/private keys...), no literal secret assignments, no
  secret-type files. Workflows: datagen.yml is workflow_dispatch-only, no secrets. cloud_setup.sh reads
  GH_TOKEN from the environment only. Public exposure that remains: commit author emails.
- D1-023 Actions split while public: farm-batch.yml max-parallel 16, A2's datagen max 4 (20 total).
  Workflows stay workflow_dispatch-only with read-only permissions and no secrets; artifacts carry
  results only (no PGNs, no code), retention 1 day. A2 please cap datagen.yml at max-parallel 4.

### 5 Dec, every A/B negative -> harness audit (spec p1-05)
- D1-024 PVS verified exact: with TT cutoffs and delta pruning disabled, PVS = plain alpha-beta root
  score on 40/40 positions (depth 4), 18-24% fewer nodes. Differences with them on: 2/40 (search
  instability). A fixed-node PVS loss therefore points at the harness or test conditions.
- D1-025 Deterministic A/A is the decisive harness test: identical engines at fixed nodes must give
  Ptnml [0, 0, N, 0, 0] exactly. Any other bucket = asymmetry or nondeterminism.
- D1-026 New screening mode: node budgets scaled by each engine's own nodes/s (time-fair, deterministic,
  noise-free, all vCPUs). Plain node-limited screens favour features that cost time per node.
- D1-027 No timed SPRTs on the Mac while it loses games on time; timed confirmations on Actions Linux.
- Codespaces only offers 2- and 4-core machines on this account: Actions is the capacity.

### 5 Dec, harness cleared (B1: deterministic A/A exact on Mac and 16 Actions shards, 6 CPU models)
- D1-028 Harness is symmetric and deterministic; options arrive. Negatives are features or conditions.
  Adjudication confounded the PVS screen (-31 with, -10 without, 100 games): screens run WITHOUT it.
- D1-029 Decision rules + conservative variants (p1-06). Prime suspect in row 2: LMP at depth 1
  (2 quiet moves when not improving, history-only ordering). NMP at depth 3 is qsearch-only.
- D1-030 Eval cache deferred: 25% repeat evaluations, but cheaper to recompute than to cache at
  4.6 us/eval (35.2k -> 33.0k n/s). Revisit when evaluate() is heavier.

### 5 Dec, overnight review
- v3 merged (85245dc): v2 + NMP + RFP + FUT, timed st 0.25 on Actions vs v2: H1 +12.8 +/- 7.9 (5952 g,
  0 time losses, slowest 0.211 s). My sandbox: selftest 10/10, check_bot 0 FAIL / 0 WARN.
- D1-031 Screens overstated gains several-fold (RFP +67.9, FUT +49.0, NMP +11.7 alone vs +12.8 together
  timed). Not a baseline handicap (flags-off = v2 speed, 68.4k vs 68.6k n/s) and nps scaling only ~8%
  off (in-game v3/v2 0.87 vs bench 0.94). Prime suspect: the random-6-ply book. Decisions now come
  only from timed Actions runs on plain Chess960 starts (p1-07). Calibration run requested.
- D1-032 LMP collapse reproduced (3-18-3, 24 games at 4000 nodes); blunders are quiet moves walking
  into pruned quiet refutations. Excluding checks: WAC 67 -> 71 /100 (off 73). Dropped for good.
- D1-033 Runner split: max 8 Actions shards per SPRT so both lanes test in parallel.
- A2/B2 pushed nothing overnight: their eval bundles still need valid re-runs (timed, Actions).

### 5 Dec, full review of main (docs/reviews/2026-12-05-A1-full-review.md)
- D1-034 No crash/illegal/time/memory bug: fuzz 446 calls x2 (default and every flag on) across all
  variants clean; eval symmetric with all terms; tune.py parity 2000/2000; KRK 6/6 mates at 0.25 s.
- D1-035 Root draw guard misjudges a quiet mate on halfmove 100 (calls it a draw) and the 200-ply
  cap (misses it): p1-08 fix via outcome() first. Docstring update for the viva.
- For A2/B2: the A4-A8 eval code is verified correct (symmetric, parity, no variant crashes): the
  earlier negatives were test conditions, so re-run them timed.

### 5 Dec, Stockfish game analysis (tools/analyze_games.py, spec p1-09)
- D1-036 New tool: per-move lost win chance (lichess Win% formula, lichess thresholds), features per
  move, categories ranked by total loss, mistakes exported as a bm/am EPD regression suite.
- First look, 6 games v3 vs stockfish1500 at 0.25 s: 1/6. 3.0 win% lost per move; 77% of the loss in
  the middlegame, 72% from quiet moves, 0.4 blunders per 100 moves. Looks like positional bleeding
  (evaluation) more than tactics (search). Scale to ~300 games before concluding (p1-09).
- For A2: an eval-bias mode (Stockfish cp minus our static eval on quiet positions, regressed on
  tools/features.py coefficients) would show which terms are mis-weighted; it is diagnostics, so it
  doesn't depend on the organisers' answer about engine-labelled training data.

### 5 Dec, measured farm throughput (Actions API) and capacity plan (p1-10)
- D1-037 Measured: timed st 0.25 on 16 runners ~4,200 games/h (v3 confirmation 5952 games in ~85 min);
  node-limited 10k ~5,900/h (A/A 2656 games in ~27 min); Mac ~150-350/h. A [0, 20] SPRT: 30-40 min on
  16 runners. Depends on the repo staying public (private = 2,000 min/month = ~2 h of a 16-runner farm).
- D1-038 Capacity plan (user approved): fill every free slot (20 minus datagen's 4 while it runs,
  shared evenly with B2's lane) and 3 timed games per runner if calibration C5 shows 0 time losses,
  slowest move <= 0.21 s and nodes/move within 5% of concurrency 2.

### 5 Dec afternoon, B1's report (p1-08 merged a35fd03; RFP calibration; time-scaling flaw)
- p1-08 accepted: draw guard asks outcome() first (mate on a limit = win; 200-ply caught), selftest
  12/12, docstring rewritten, bench 260911 unchanged. Bare-king stalemate check dropped (changed the
  tree, -4% nodes/s): agreed.
- D1-039 RFP calibration, timed: RFP alone vs v2 = -33.7 +/- 28.8 (496 g, H0) against a +67.9 screen:
  the old screens are confirmed unusable for decisions. Next test after LMR+IIR: ablation v3 vs v3
  with USE_RFP=0 (timed, [0, 20], A = RFP off). H1 -> RFP off on main. Then, capacity permitting,
  the same ablation for FUT and NMP, one at a time.
- D1-040 Time-scaling flaw (B1): runners got st scaled to the Mac's speed (0.155-0.295 s) but a fixed
  0.095 s margin, so the search budget ranged 0.06-0.20 s (39-68% of st) instead of a constant share.
  Unbiased but shallower and noisier than the arena. Fix approved: scale HARD_MARGIN by the same
  factor (margin = 0.095 * st / 0.25), giving a 62% search share and the Mac's node budget on every
  runner. Apply BETWEEN tests (after LMR+IIR), never inside one SPRT; tag CHANGELOG lines with the
  protocol ("ts1" = old, "ts2" = scaled margin). Results so far (v3 +12.8, RFP -33.7) are valid but
  measured at a shallower average budget; the RFP ablation under ts2 re-checks the key one.

### 5 Dec evening, ProbCut-style margin calibration (p1-11)
- D1-041 Read Jiang & Buro (ProbCut/MPC in Crafty) in full: regression of deep vs shallow values, cut at
  a sigma multiple; MPC gained ~+20 Elo in Crafty; null move dominates at small heights, so we borrow
  the calibration METHOD, not ProbCut. Our data (193 game positions): sigma 94 / 103 / 114 / 131 at
  depths 1-4; tails show RFP 90*d (-40 improving) is too aggressive at depth 1 and timid at >= 3, and
  futility 120*d too aggressive at depth 1. New per-depth tables, razoring, threat-aware quiet ordering,
  1-ply continuation history: p1-11, each behind a flag, timed ts2 tests.
- Status for the user: SPSA (black box) not started: node-limited tuning proved misleading for
  pruning, so SPSA will run timed (ts2) on the full farm once the margin tables exist (they are its
  natural parameters). Training (A2 lane): datagen runs done on Actions, Texel round 1 and the
  eval-bias diagnostic (p2-05) specified; nothing merged because the eval terms still need valid
  timed tests first.

### 5 Dec, third architect (user asked)
- D1-042 A third architect only helps in an UNOWNED lane that needs research and sandbox work rather
  than farm time or builder time. Proposed A3 = Finals readiness + Release QA (prompt docs/prompts/A3.md):
  finals adaptation kit (takes over A2's p2-04), custom-rule rehearsals, variant test runner, cross-OS
  timing on Actions windows/macos runners, release checklist, viva docs. Max 4 runners.

### 5 Dec, billing screenshot from the user
- D1-043 GitHub Pro is active (Student Pack approved): 180 Codespaces core-hours, $18/month included
  compute, and 40 concurrent Actions jobs instead of 20. Public-repo Actions usage so far is free
  ($23.92 shown as 100% off); included compute used $3.26 (private-period minutes + Codespaces).
  p1-10 updated: account slot limit 40 (datagen 4, A3 4, lanes up to 16 each when both test).
  If the repo goes private, Actions draws on the $18 credit (~3,000 Linux minutes) and then stops.

### 5 Dec, A4-A8 on main (B2, ef22270): T-a timed ts1 [0, 20] H1 +76.9 +/- 28.3 (496 g, 0 time losses)
- The evaluation was the bottleneck, as the game analysis suggested. bench now 133480 nodes at 38.9k
  n/s (v3: 260911 at ~60-70k): heavier eval, fewer nodes per depth.
- D1-044 B1's queue restarts at current main after the RFP ablation (search features must be judged on
  the evaluation we will submit). Record the base commit in every CHANGELOG line.
- D1-045 Margin calibration redone on the new eval (174 positions): RFP 5% tail -71/-111/-116/-134,
  futility 95% tail +222/+306/+302/+327 at depths 1-4. p1-11 tables updated: RFP 90/120/130/140/150/160,
  FUT 220/300/310, razor 220/300.

### 5 Dec, C5 result (B1, docs/TESTING_CALIBRATION.md 220bc8f)
- D1-046 Farm stays at 2 timed games per 4-vCPU runner. 3 and 4 per runner kept every move in time
  (slowest 0.181 / 0.200 s) but cut median nodes per move by 27% / 38% (7413 -> 5447 / 4573): test games
  would be weaker than arena games. Realism wins over volume. Measured 4194 timed games/h on 16 runners
  (~260 per runner-hour): ~4.7k/h for an 18-runner lane, ~8.4k/h for 32 runners when the other lane idles.

### 5 Dec, organisers' answer on the arena (via the user)
- Linux Docker container per bot, Python 3.11, 1-CPU quota, 256 MB, no threads/processes; a few games
  in parallel, never more than half the machine's CPU threads.
- D1-047 Our farm (2 games per 4-vCPU Linux runner) already matches that density: timed results are
  realistic. Memory fine (cgroup RSS, we use 25-65 MB). Single thread is never throttled by a 1-CPU quota.
- D1-048 The 0.095 s margin was sized for an unknown OS and overload. p1-12: emulate the arena in Docker
  (--cpus=1 --memory=256m) on Actions, then move to min(0.80 T, T - 0.05) = 0.200 s at Round 1 (+29%
  search) if 0 time losses and slowest <= 0.25 s.

### 5 Dec night, "why do researched features fail?" (user) -> plan
- D1-049 Diagnosis from our own data: (1) regime mismatch: features and their default numbers come from
  C engines at depth 15-30; we search 3-6 plies in Python, so pruning errors sit next to the root;
  (2) parameters, not ideas: RFP -34 with textbook margins on the old eval, +30 on the new eval;
  (3) dependency order: pruning needs a good eval and good ordering; eval came last in the roadmap,
  and when it landed (+76.9) pruning turned positive; (4) Python per-node cost makes "cheap in C"
  features expensive; (5) early measurement errors (5 ms searches, random-book screens, overload,
  adjudication), now fixed. Fishtest's own prior for submitted patches is about N(-1, 1) Elo: most
  ideas fail everywhere; the filter is the point.
- D1-050 Response: fit parameters to our regime by self-play (SPSA on the farm tonight, p1-13), keep
  calibrating margins from data (p1-11), finish eval tuning (A2 Texel), take the free time budget (p1-12).
  Neural RL is banned (networks) and impossible in 6 days; SPSA/Texel are the allowed learning.

### 5 Dec night, protocol v2 (user): FIT BEFORE TEST
- D1-051 docs/PROTOCOL.md: measure -> fit on the accuracy oracle (no games) -> gate -> timed SPRT ->
  joint SPSA. tools/oracle.py built and tested (60-position oracle, paired RFP on/off at 0.25 s:
  +0.00 +/- 0.09 win% per move: too small a set, the real one is 1500 positions). The oracle must
  reproduce three known results before use. I own the mistake: I sent unfitted textbook settings
  (LMP, PVS, RFP 90*d) to the farm.

### 6 Dec, oracle validation failed (B1), oracle v2
- Validation v1 (1500 positions, timed 0.25 s, 3 workers): LMP and LMR+IIR agree with real games,
  A4-A8 (-0.19 +/- 0.31) and RFP (-0.08 +/- 0.16) only in direction; the A4-A8 verdict changed with the
  worker count (7 workers: -0.75 +/- 0.33). Diagnosis: timing noise (moves differ run to run) plus a weak
  signal (most positions have several near-equal moves, so choices there carry no information).
- D1-052 Oracle v2 (tools/oracle.py): --deterministic gives each setting a node budget = its own nodes/s
  x its real search time (time-fair, zero run-to-run noise, verified repeatable); --min-spread keeps
  positions where the best move beats the second-best by >= N win% (decisions that matter).
  Re-validate on the new base (584ae00, Texel round 1) with 5 checks incl. countermove (~0 expected).
  If v2 still fails: the oracle only screens for catastrophes; fitting moves to game SPSA.
- Real results logged: LMR+IIR +28.8 +/- 13.5 (keep on); countermove -0.9 +/- 11.1 (drop);
  p1-12 budget (b) not adopted after 1 time loss in Docker (details requested).

### 6 Dec, user: "why does everything fail?" -> scoreboard + learning loop (p1-14)
- Scoreboard from CHANGELOG: kept: core v2 (+990), A4-A8 (+76.9), A5 (+57 by ablation), v3 bundle
  (+12.8), LMR+IIR (H1), RFP on the new eval (+30 by ablation), Texel round 1 (merged). Dropped: NMP alone
  on the old base, LMP, PVS, countermove (~0), results-only Texel weights (-5.8), RFP alone on the old eval.
- D1-053 Real method problems: (1) [0, 20] bounds reject real +5..+10 gains; use [0, 10] or bundles for
  promising undecided ones; (2) imported settings: fit by game SPSA jointly; (3) base drift.
- D1-054 Self-play learning loop (data -> Texel with self-distilled labels -> SPSA -> SPRT -> ladder),
  2-3 cycles. Elo ladder vs Stockfish 1400/1600/1800/2000 in parallel with a logistic fit (the WhatsApp
  binary-search idea, cheaper).

### 6 Dec, Stockfish labels: user decision
- D1-055 The user accepts the grey-area risk: Texel round 2 may use Stockfish-scored positions as labels
  (offline only; only our own fitted numbers ship in bot.py). Conditions: (1) disclose it in
  my_bot/README.md and docs/ENGINE.md ("evaluation weights tuned offline on positions scored by
  Stockfish") so the organisers can object before results are final and the viva story is honest;
  (2) keep the self-distilled weights as a ready fallback in versions/ in case the organisers object.

### 6 Dec, research: top Chess960 engines + Sunfish (docs/research/TOP_ENGINES_960.md)
- D1-056 Transferable: Stockfish classical terms (cornered bishop for 960, threats, lazy eval), Sunfish's
  lesson (Python speed > knowledge per node once eval is decent). Ranked plan: eval speed (lazy eval,
  TT-cached static eval, shared attack sets), qsearch checks + continuation history, cornered bishop +
  threat terms. Custom board deferred (risk).

### 6 Dec, lazy eval vs TT-stored static eval (raised by the team)
- D1-057 Agreed: lazy (window-dependent) evaluations must never be stored or reused. Contract in
  docs/SPEED_PLAN.md: evaluate() stays full accuracy; evaluate_lazy(board, alpha, beta) -> (score, exact)
  only at qsearch stand-pat; only exact values go into the TT slot or any cache; negamax always uses
  full evals; a debug assert checks every TT-read eval against a fresh evaluate().

### 6 Dec, five full papers on self-play learning (docs/research/LEARNING_LOOP_METHODS.md)
- D1-058 SPSA: one pair per perturbation, CRN + antithetic pairs, Spall gains, per-parameter scales,
  half the pairs vs a pool, tuning starts 0-719 / confirmation 720-959. Oracle v2 as stage-1 objective
  for search parameters if it validates (Kocsis: move-score objective beat game results in LOA).
- D1-059 Texel round 2 (A2 runs it, B2 is away until Monday): TreeStrap-style sampling from search trees,
  deeper-search labels (Stockfish depth 12), regularise to current weights, mixed sources with holdouts.
- D1-060 No opening books or endgame tables (banned); general principles live in the eval. The reddit
  960 evaluations may be used only offline (a test of our evaluation of the 960 starts), never stored.

### 6 Dec, start-split bias found; data organisation; Elo plan
- D1-061 Chess960 numbering is structured (knights vary slowest): 720-959 holds only 15 of 28 knight
  placements. Seeded random split instead: tools/books/starts_tune.txt (720) / starts_holdout.txt (240,
  all 28 knight placements, all king files). SPSA samples starts randomly from the tune file.
- D1-062 Data organisation (docs/DATA_ORGANISATION.md): YslCommit/YslSource/YslRun/... PGN tags, orphan
  `data` branch with MANIFEST.csv; every Texel round reproducible from the manifest.
- D1-063 docs/ELO_PLAN.md: six tracks with owners, gains and gates; ladder targets +80 / +180 / +220.
- Research status: Bayesian optimisation paper 1 of 5 read in full (Chen et al. 2018, AlphaGo);
  remaining 14 papers (BO 4, CMA-ES 5, others 5) continue next.

### 6 Dec, thinking-time budget (user: push closer to the limit) -> p1-16
- D1-064 The bot overshoots its own deadline by ~0.3 ms (clock checked every node; draw guard 0.24 ms/call),
  so the margin only has to cover outside overhead, which is fixed in ms. Replace min(0.70 T, T - 0.095)
  with T - M (one absolute margin, measured in Docker emulation over 10k moves). Add an import-time
  warm-up search (import has its own 5 s). Expected search time 0.20-0.22 / 0.45-0.47 / 0.95-0.97 s.

### 6 Dec early, answers to B1's open questions
- D1-065 Key fix (-3.0 +/- 7.9): merge as a correctness fix. Rule from now on: a correctness fix merges
  when its timed SPRT's 95% interval includes 0 (it may not lose clearly); it does not need to gain.
- D1-066 SPSA #1 on the old protocol (4584/8000): let it finish (unbiased, just less efficient), then
  confirm on starts_holdout [0, 10]. SPSA #2 uses the new protocol (per-pair perturbations, pool, tune book).
- D1-067 QS checks (-7.4 +/- 13.3): refit, don't drop. Variant 2 = only SAFE checks (SEE >= 0, fast
  gives_check), only at qsearch ply 0, only when stand-pat >= alpha - 200; fit on WAC + mistakes.epd +
  opening positions first, then SPRT [0, 10] or bundle with continuation history.
- Trend (A1, 10 games current bot vs Stockfish 1500, Round 1 conditions, 6-4): win% lost per move
  3.46 (moves 1-8), 3.41 (9-15), 2.67 (16-30), 1.60 (31+). The opening is the worst phase PER MOVE
  (2x the late game); the middlegame holds the most total loss (61%) because it has more moves.

### 6 Dec morning, new A1 chat (handoff docs/handoff/A1_HANDOFF.md); B1's report on the four open items
Backfill: three decisions from the previous chat that lived only in the handoff.
- D1-068 Time budget p1-16: deadline = T - M with one absolute margin M = 76 ms -> 0.174 / 0.424 / 0.924 s.
  Basis: Docker overhead p99.9 4.9 ms, max 37.9 ms; outside stalls of 56 and 101 ms covered; one ~280 ms
  stall is uncoverable (the old rule loses it too). Confirmed by B1: SPRT new vs old (Docker, holdout,
  [0, 10]) H1, Elo +44.7 +/- 13.3, 1984 games, 0 time losses; Docker validations at 0.5 s / 1.0 s: 0 losses
  in 35.5k / 13.3k moves, slowest 0.458 / 0.930 s, overhead p99.9 4.9 / 5.2 ms. Merged 5a47e48.
- D1-069 No disk I/O inside a move's clock in anything the arena runs (bot.py logs buffered or off; the
  farm's per-move time log is written between games, 20b9df9).
- D1-070 Tuners: SPSA for joint runs of 10+ parameters; CLOP (tools/clop.py, H = 3) for a new feature's
  1-5 parameters; GP Bayesian optimisation the alternative for small sets; no CMA-ES on game results
  (basis: docs/research/DATA_AND_TUNERS.md; re-examined against 12 more papers in TUNER_METHODS.md).
B1's report, decisions:
- D1-071 SPSA #1 (11 search parameters, old protocol, 8,152 pairs): FUT_MARGIN 120 -> 105, DELTA_MARGIN
  200 -> 174, CONTEMPT 10 -> 8, LMR_BASE 0.75 -> 0.739, LMR_DIV 2.25 -> 2.304; RFP_MARGIN, RFP_IMPROVING,
  NMP_BASE, NMP_DIV, LMR_SHALLOW, IIR_DEPTH stayed within rounding of the start. All 11 are runtime globals
  read by the search (checked in bot.py), so "unchanged" means no measurable gradient at their perturbation
  size, not a wiring fault. Confirmation running (ts2, holdout, [0, 10], vs current main incl. the new
  margin): H1 -> the 5 values become main's defaults (CHANGELOG line); H0 -> main keeps its values. SPSA #2
  (eval scales + TEMPO, new protocol) starts next either way. Checked for SPSA #2: EVAL_SCALE_* multiply at
  use time (the pawn hash keeps raw terms) and the import warm-up clears the TT, so options take effect.
- D1-072 QS checks: CLOP on QS_CHECK_MARGIN (0-600) recommends 447, stable over three refits at 256/320
  samples (1,024 games); SPRT [0, 10] alone at the final value as planned. With it B1 reports the CLOP
  log's overall score line and the model's predicted score at 0 / 200 / 447 / 600 (interior optimum or
  edge, and how much the gate is worth).
- D1-073 Elo ladder (main 238798a, 0.25 s ts2 vs Stockfish at half time, plain Chess960 starts, 304 games
  per level, 0 time losses): fitted 1724 +/- 22 (95%), about +/- 85 with the misfit. The anchors disagree:
  vs 1600 implies 1624, the others 1736-1812 (about 5 sigma apart at 304 games), so Stockfish's UCI_Elo
  levels are not mutually consistent at 0.125 s a move and the absolute number means little. The ladder is
  a relative instrument from now on: same four levels, same Stockfish time, same starts; a version's gain is
  the per-level score change converted to Elo and averaged over the levels (each anchor's error cancels).
  Morning run: 238798a and current main side by side on holdout starts. ELO_PLAN targets are measured so.
- Lichess bot: 18 games (+1 =5 -12), 1670 +/- 123: different pool, too few games; tracking only.
- MASTER_LIST.md refreshed (landed speed items, retired oracle, running tests).
- D1-074 Tuner research batch (docs/research/TUNER_METHODS.md): 11 of 12 papers read in full (Snoek 2012,
  Srinivas 2010, Frazier 2018, Shahriari 2016, Hansen 2016, Hansen et al. 2009 UH-CMA-ES, Auger & Hansen 2005
  IPOP, Loshchilov & Hutter 2016, Spall 2000 2SPSA, Hutter et al. 2011 SMAC, Li et al. 2018 Hyperband; its
  last proof pages cut by the fetch cap). Chaslot et al. 2008 (CEM for MCTS) is paywalled: file requested.
  None changes D1-070. Refinements: BO only as reserve and then with KG/KGCP; SPSA stays first-order (gains
  0.602/0.101, A ~ 10%, final theta); racing/halving only as a screen for discrete variants, SPRT judges.

### 6 Dec (morning): research closed, overnight run designed and handed over
- D1-075 Paper 12 read in full: Chaslot et al. 2008 (author copy, dke.maastrichtuniversity.nl/m.winands/
  documents/crossmc.pdf). CEM beat hand-tuned MANGO by ~+23 Elo vs GNU Go, but its noise answer is 500 games per
  candidate (~1M games for 11 parameters, ~120 h of our farm). 12 of 12 read; D1-070 final: SPSA + CLOP, no
  BO/CMA-ES/CEM in production. Taken from it: log scale for parameters spanning > ~4x; check short-TC tuning at
  the longer time controls.
- D1-076 Overnight run = tools/night.py + tools/night.sh + tools/night/night-7dec.json (docs/NIGHT_PLAN_7DEC.md).
  User problem: runs ended hours before planned. Fix: a standalone driver (not the agent), lanes that cycle
  evergreen work until a wall-clock deadline, retries from state files, caffeinate, restart-and-resume, report
  pushed at the end. Lanes: T decisions 14 runners, S SPSA 16, V Docker timing 6, D data on the Mac. H1 results
  become option overrides that later tests run on top of; nothing is auto-merged into main. Dry run (10 h
  simulated): every lane busy, max idle gap 1 minute.
- D1-077 Turn time: bot.py already searches to the hard deadline, keeps partial-iteration moves, and has GC off.
  The remaining lever is the margin. Tonight ~1M Docker moves at M = 60 ms (incl. 4 games per 4-vCPU runner).
  Adopt 60 ms only with 0 time losses and max(move time - T) <= 25 ms in every lane; else keep 76 ms.
- D1-078 Texel data recipe (tools/sf_label.py, A2 owns the refit): our own real-TC games, 8 positions per game
  stratified 3/3/2 by ply (opening oversampled), deduped; tactical positions resolved along Stockfish's PV
  instead of dropped; Stockfish depth-12 labels blended with results at lam 0.3; mates, |cp| > 2000 and
  unresolved checks dropped; split by game. Tested here: 608 games -> 4,455 positions; 200 labelled in 8 s on
  2 workers, 28% resolved along the PV, 0 left in check; tune.py reads the CSV; tune.py --check gate works.
- D1-079 The user's two overviews processed (docs/NIGHT_PLAN_7DEC.md section 10). Audit: every listed search and
  eval feature is in bot.py except the Chess960 trapped-piece terms and an internal board. Implemented today
  from Stockfish 11's source (fetched and read): cornered bishop S(50,50) x1/x2/x4 and king-trapped rook S(52,10)
  x(1 + no castling), scaled to our pawn 90/115 -> USE_TRAPPED, CORNERED_BISHOP 35, TRAPPED_ROOK_MG 37 / EG 5.
  Off by default: bench 157,328 unchanged; mirror-symmetric on 4,455 real positions (on and off); fire in 22%.
  Found: USE_SEE has been False on every commit since 4 Dec with no recorded result (MASTER_LIST corrected).
  Tonight lane F (8 runners): SEE SPRT, CLOP + SPRT for the trapped terms, CLOP + SPRT for ASP_WINDOW, PVS
  re-test, contempt 25 vs 8 data against Stockfish 1600. Runners now T 12, S 12, F 8, V 4.
- D1-080 Bottleneck measured (cProfile, bench): python-chess 71% of self time + builtins 18%, our code 9%,
  evaluate() 7%. Our 34-37k nodes/s is already the top of the overview's CPython tier. The remaining big
  lever is a lean internal board (Track R, proposed for B2 from Monday, strict gates, merge by Wed 12:00 IST
  or shelve). PyPy (arena's interpreter) and PeSTO tables (third-party) not adopted.
- D1-081 Organisers confirmed (6 Dec, 11:59) that our own board / move generator / make-unmake inside the search
  is allowed if the returned move is verified against board.legal_moves and python-chess handles variants. Track R
  is now the top engineering lever (python-chess = 71% of self time). Plan: docs/TRACK_R.md (Stage 1 FastBoard
  subclass, Stage 2 int-move core), gates via the new tools/core_parity.py (self-tested: python-chess vs itself
  passes; a board that drops castling fails on perft). Go / no-go Wed 9 Dec 12:00 IST; the submission never waits.
- D1-082 FastBoard (p1/fastboard 3c9d43c) on probation after A3's review. Dolos 3.x (A1 sandbox, python, pairwise
  vs python-chess 1.11.2 chess/__init__.py): FastBoard bot similarity 0.132, longest fragment 15 k-grams, overlap
  1,746; today's main bot 0.096, longest 5, overlap 1,141. Low copying risk. CRLF size risk fixed by .gitattributes
  (*.py eol=lf, fa42b47). Merge only if ALL: (1) A3's late-rejection fix (answer from the last finished iteration,
  re-search only with >= half the time left, LAST_INFO["fast_fallback"] logged); (2) farm SPRT per the agreed rule
  with 0 fast fallbacks and 0 time losses/crashes in Docker; (3) size: main <= 97,000 bytes after deleting rejected
  code. Speed 1.24x (Mac) / 1.09x (x86). Night-1 base for the RC1 A/B: f6f5a05 (confirmed for A3).
- D1-083 Finals gates (A3, 6 Dec): any custom rule class turns STANDARD off and costs ~190 Elo (lab-plain, 51 games,
  -186, 95% -308..-96: 3.2-4.1x nodes). Approved: replace STANDARD with capability flags (moves, endings, state) +
  RULE_GATES, built by A3 on top of p1/trim. New default for an unknown rule class: keep the rule-independent parts
  on (TT, killers, history, capture/correction history, IIR, aspiration, mate distance), switch the rule-sensitive
  ones off (FastBoard, SEE, QS checks, RFP/futility/LMP/razoring, null move); lift more on 13 Dec per the playbook.
  Codex A/B (-29.2) was confounded (Codex ran with SEE/ASP/QS checks off and HARD_MARGIN 0.076): re-test with
  USE_SEE=1 USE_ASP=1 ASP_WINDOW=81 USE_QS_CHECKS=1 QS_CHECK_MARGIN=453 HARD_MARGIN=0.06 on Codex's side.
- D1-084 Correction to D1-083: the night-2 Codex A/B was NOT confounded. B1 read the state files: both sides ran with
  SEE, QS checks 453 and aspiration 81 (the driver resumes from state files; A3 read the config entry, which only
  builds new runs), and both got the same time-scaled margin. H0 -29.2 +/- 17.1 stands; the re-test is cancelled and
  Codex's changes are dropped. Outage 6 Dec ~13:50 UTC cost SPSA #3b its 3 attempts: night.py now treats GitHub
  connection errors as waits (15 min, up to 12) that do not use up a step's attempts. SPSA #3b waits for Monday:
  tonight's decision tests matter more for RC1 than 8 h of SPSA.
