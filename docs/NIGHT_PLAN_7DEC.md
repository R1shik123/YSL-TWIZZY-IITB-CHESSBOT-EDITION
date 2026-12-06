# Night plan 7 Dec (A1): one unattended 10-hour farm run for the most Elo by morning

Tools (A1, tested here): `tools/night.py` (driver), `tools/night.sh` (keep-awake + restart),
`tools/night/night-7dec.json` (the whole plan as data), `tools/sf_label.py` (Stockfish labels for Texel).
B1 does NOT orchestrate by hand tonight: fill the config, dry run, 15-minute smoke test, launch, close the session.

## 0. Why the run used to "finish early", and what fixes it
| cause | fix in this run |
|---|---|
| SPRTs stop as soon as they decide; SPSA ends at N; the queue runs dry | every lane cycles EVERGREEN work (chunked, always useful) until the deadline |
| the agent's session ends, so nobody starts the next step | a standalone driver; the Claude session can be closed after launch |
| the Mac sleeps | `caffeinate -dimsu` for the whole run (needs the power adapter) |
| a tool crashes / API hiccup / job timeout | each step retries twice from its state file; rate-limit errors wait 15 min; the driver itself is restarted by night.sh and resumes from runs/night/state.json |
| batches over the 90-min job timeout lose their games | per-runner batches sized to ~15-25 min (pairs per runner set per time control) |
Measured in the dry run (10 h simulated): no lane idles more than a minute between steps; lanes stop
launching 10 minutes before the deadline; at the deadline everything gets Ctrl-C (counts kept) and the
report is written and pushed.

## 1. Before launch (B1, ~20 minutes, in this order)
1. `git pull`; working tree clean; `git rev-parse HEAD` = the `ref` you will put in the config (must be pushed).
2. Stop your own running farm.py / spsa.py / clop.py processes with Ctrl-C. Their state files keep the counts
   and the driver resumes them (never run two processes on one state file).
3. Fill `tools/night/night-7dec.json` (only the fields marked FILL; the driver refuses to start otherwise):
   - `until`: launch time + 10 h, ISO with offset, e.g. `2026-12-06T16:30:00+05:30`.
   - `ref`: the SHA from step 1.
   - `nps_ref`: leave `null` = read from runs/spsa-*.json (the value SPSA #1 used). Never let a tool bench
     the Mac tonight: lane D keeps 6 cores busy with Stockfish, and a busy Mac benches low (the 5k nodes/s
     incident).
   - `adopt[0].name`: the farm name of the running SPSA #1 confirmation (runs/farm-NAME.json). Its a_opts
     are pre-filled with SPSA #1's final values (FUT 105, DELTA 174, CONTEMPT 8, LMR_BASE 0.739, LMR_DIV 2.304);
     correct them if your confirmation used different values.
   - `adopt[1]`: CLOP params file and state path (runs/clop-<stem>.json), and the same state path in
     `on_done.step.a_opts_from_clop`. If the QS-checks SPRT is ALREADY running, put its farm name in
     `on_done.step.name` instead of `night-qs-checks`, so the driver resumes it rather than starting a twin.
   - `data.stockfish`: output of `which stockfish`.
   - Optional: lane V `ladder-base` / `ladder-final` commands (your exact 238798a ladder command; `{ref}`
     and `{accepted}` are filled in). Left as FILL they are skipped. `texel.extra_csv`: paths of the Texel
     round-1 CSVs (D1-A, D2) if they are on the Mac.
4. `python3 tools/night.py --config tools/night/night-7dec.json --dry-run | tail -40` (15 s, no farm).
5. Smoke test, real, stops itself: `python3 tools/night.py --config tools/night/night-7dec.json --minutes 15 --fresh`.
   Check, then fix only `farm_cmd` / `spsa_cmd` / `clop_cmd` in tools/night.py if a flag differs:
   - Actions shows runs for lanes T, S and V; `runs/night/logs/*.log` show games, no argparse errors.
   - `--a versions/<file>.py` and `--b stockfish1600` are accepted by farm.py.
   - Docker steps run on the arena's real clock (no `--ts`, real 0.25 s). If your p1-16 Docker validation used
     other flags, put them in `"extra": [...]` of the four `dock-*` templates.
   - Lane D: `runs/night/data/sf12-1.csv` grows (first sweep = every PGN already under runs/).
6. `rm -rf runs/night` (clears the smoke state; runs/farm-*.json and runs/spsa-*.json stay and resume).
7. Mac: power adapter in; Battery > Options > "Prevent automatic sleeping when the display is off" ON;
   Low Power Mode off; no macOS update tonight; lid open. `gh api rate_limit --jq .rate.remaining` >= 3000.
8. Launch: `nohup tools/night.sh tools/night/night-7dec.json >/dev/null 2>&1 &`
   After 5 minutes: `tail -n 30 runs/night/night.log`. Then close Claude Code; the run does not need it.
   Stop early only with `touch runs/night/STOP` (the report is still written).

## 2. Lanes (36 runners of the 40; 4 left for lichess and A2; runner counts updated with lane F, section 10)
| lane | runners | queue (in order) | evergreen until the deadline |
|---|---|---|---|
| T decisions | 12 | SPSA #1 confirmation (resume) -> CLOP QS last samples -> QS-checks SPRT [0, 10] at the CLOP value; then triggers jump the queue: SPSA #2 confirmation, Texel candidate | accepted set vs main at 0.5 s and 1.0 s (non-regression [-10, 0], once each, only if something was accepted); then data games (accepted set vs Stockfish 1600 / 1800 / v4, 800-game chunks, tune starts) |
| S tuning | 12 | SPSA #2: 5 eval scales + TEMPO, 6,000 pairs, pool Stockfish 1600/1800 + v4, pool share 0.5 | SPSA #3 joint: 11 search + 6 eval parameters, starting from the accepted SPSA #1 values and SPSA #2's final theta, N = 60,000 (runs until stopped; its theta is Tuesday's starting point) |
| V turn time | 4 | (optional) ladders at >= 6.5 h: 238798a and tonight's final set | Docker timing study, arena clock, rotating chunks: M = 76 ms (today) at 0.25 s; M = 60 ms at 0.25 s; M = 60 ms at 0.25 s with 4 games per 4-vCPU runner (overload, worse than the arena's half-load rule); M = 60 ms at 0.5 s and 1.0 s |
| F features | 8 | SEE pruning SPRT (coded 4 Dec, never switched on) -> CLOP 320 samples on the 960 trapped-piece terms (USE_TRAPPED=1) -> their SPRT -> CLOP on ASP_WINDOW (USE_ASP=1) -> its SPRT -> PVS re-test | contempt 25 vs 8, each vs Stockfish 1600, 400-game chunks on the same tune starts (data for Round 1, which is against house bots) |
| D data (Mac) | 0 | every 45 min: new PGNs -> positions -> Stockfish depth-12 labels; at >= 5 h with >= 200k rows and >= 3 h left: Texel fit -> candidate -> gates -> push -> priority SPRT in lane T | the same loop |
Every farm game is saved (`--save-pgn`), so lanes T, S and V also feed lane D (~80k games tonight).

## 3. Automatic decisions (main is never changed overnight)
- An SPRT H1 adds its options to `accepted` (state file). Every later test runs ON TOP of the accepted set
  (both sides), so the night compounds: QS checks are tested on SPSA #1's values if those passed, SPSA #2 on
  both, the Texel candidate on all three.
- H0 adds nothing. Timeouts or failed steps are retried twice, then skipped and reported.
- SPSA #2 done -> its final theta (integers rounded) becomes the SPSA #2 confirmation SPRT, which pre-empts
  lane T's evergreen work (Ctrl-C, resumed afterwards from its counts).
- Texel candidate: only after its gates pass (tune.py --check parity on 2,000 positions; WAC smoke run).
- B1 merges the accepted values in the morning (section 9). Nothing is auto-merged.

## 4. Turn time: what is already maximal, and the one lever left
Already maximal (checked in bot.py today): every move searches to the hard deadline (time cannot be banked,
so no early stop), the best root move found so far is always kept (a partial last iteration still counts),
garbage collection is off for the whole game (no collector pauses), import warm-up runs outside the move.
The one lever left is the margin M (deadline = T - M; the referee forfeits at T + 50 ms). Each 16 ms is
+9% search at 0.25 s. Tonight's lane V collects ~1M Docker-timed moves at M = 60 ms, including an overload
run. Morning rule (B1 applies, A1 confirms): adopt M = 60 ms if, over all M = 60 Docker games, there are
0 time losses AND the largest (move time - T) is <= 25 ms (>= 25 ms left before the forfeit line) in every
lane, including overload. Otherwise keep 76 ms. Use your p1-16 analysis on runs/farm/night-dock-*.

## 5. Training data: the recipe tonight (better than what we had)
| choice | tonight | why |
|---|---|---|
| positions | our own games at the real time control (every farm game tonight + every PGN already in runs/), opponents: self, v4, Stockfish 1600/1800 | the eval is used where OUR search goes; games vs stronger opponents carry our mistakes (TD-Gammon / Buro lessons) |
| sampling | 8 per game, stratified: 3 from plies 4-30, 3 from 31-80, 2 from 81+; deduped across the night | many games, few positions each (Grant); the opening is our worst phase per move (3.46% win per move lost in moves 1-8) |
| tactics | KEPT and resolved: if the side to move is in check or Stockfish's best move is a capture/promotion, play Stockfish's PV until quiet (max 8 plies) | removing such a filter gained +39 in Texel's tuning, dropping captures cost Zurichess 23-49; datagen.py's extract drops them instead |
| labels | Stockfish depth 12 score (White's view) + game result, blended lam = 0.3 (30% result) | strong, cheap teacher (~0.05 s a position on the Mac); results alone failed (C2, -5.8) |
| drops | mate scores, abs(score) > 2,000 cp, unresolved checks | saturated labels teach nothing |
| split | by game (tune.py uses the game column) | no leakage between train and holdout |
| volume | ~0.6-0.9M labelled positions by morning (Mac, 6 workers) | ~800 weights, so roughly 750-1,100 positions per weight |
Files: runs/night/data/pos-N.csv (sampled), sf12-N.csv (labelled: fen,result,score,game,ply,src).
A2 owns the morning refit; tonight's automatic fit is a first candidate the farm can judge overnight.

## 6. Failure handling (what the driver does on its own)
- Step exits without a result: retry from its state file after 60 s, then 300 s; then skipped and reported.
- "rate limit" / 403 in the step log: wait 15 minutes before the retry.
- Driver crash: night.sh restarts it after 60 s; the interrupted step is resumed first.
- A pre-empted or stopped step goes back to the front of its lane and resumes from its counts.
- Deadline: Ctrl-C to every step, Kill after 4 minutes if needed, report to docs/night/REPORT-*.md, git push.
- STOP file: same as the deadline, any time.

## 7. Expected night (10 h, estimates)
| hour | T (14) | S (16) | V (6) | D (Mac) |
|---|---|---|---|---|
| 0-1 | SPSA #1 confirmation finishes | SPSA #2 | Docker M76 / M60 | sweep 1: every old PGN (~150-250k rows) |
| 1-3 | CLOP last 64 samples, QS SPRT | SPSA #2 | Docker overload, 0.5 s, 1.0 s | sweeps |
| 3-5 | 0.5 s / 1.0 s non-regression or data games | SPSA #2 ends (~3.5 h) -> SPSA #3 | Docker rotation | sweeps |
| 4-6 | SPSA #2 confirmation (pre-empts) | SPSA #3 | Docker rotation | Texel fit at ~5 h |
| 6-9 | Texel candidate SPRT (pre-empts) | SPSA #3 | ladders if configured | sweeps |
| 9-10 | evergreen | SPSA #3 | Docker rotation | sweeps; report |
Elo if the candidates pass (honest ranges): SPSA #1 +3-10, QS checks +0-10, SPSA #2 +5-15, Texel candidate
+5-30, margin 60 ms +5-10 at Round 1 only. SPSA #3 is not confirmed tonight; it feeds Tuesday's joint run.

## 8. What is deliberately NOT tonight
New search features (mate-threat extension, root blunder guard, lazy eval, one-pass mobility, incremental
PST) are day work for B1: pure speed changes need only bench (identical nodes, faster), the others need a
CLOP fit first (protocol), then they join the next night's config as lane T steps. B2's eval terms (Monday)
go into Texel round 3 with tonight's data.

## 9. Morning (B1), in order
1. Read docs/night/REPORT-*.md (pushed by the driver). Do not delete runs/: every unfinished SPRT resumes.
2. Accepted values -> constants in bot.py (bench changes only where expected), one CHANGELOG line each with
   the SPRT numbers from the report; push.
3. Texel candidate H1 -> copy its W block into bot.py (A2 reviews first), CHANGELOG line.
4. Margin: apply section 4's rule; if it passes, HARD_MARGIN 0.076 -> 0.060, CHANGELOG line with the counts.
5. Data: push runs/night/data/sf12-*.csv where A2 can read them (data branch or a release asset), tell A2.
6. Report to A1 (paste back): the report table, Docker timing summary (moves, time losses, max move time
   minus T, per lane), SPSA #3 theta and pairs, data rows, anything retried or skipped.

## 10. The two overviews the user sent (6 Dec): audit, what changed tonight, and the real bottleneck
Audit of bot.py against every feature they list:
| feature | status |
|---|---|
| iterative deepening, TT + hash move, null move, LMR, futility + reverse futility, IIR | in (tuned by SPSA #1) |
| MVV-LVA, 2 killers, history, continuation history | in |
| quiescence (captures + promotions, no depth cap, delta pruning), check extension, mate-distance pruning | in; QS checks fitted (lane T) |
| tapered PSTs, Texel-tuned | in (round 1 +29.3; tonight's candidate in lane T) |
| king shelter relative to the king's actual square (Chess960) | in (_shelter_masks uses the king's square) |
| SEE pruning of losing captures | coded 4 Dec, OFF on every commit since, no result recorded (MASTER_LIST wrongly said on): SPRT tonight, lane F |
| aspiration windows | coded, OFF, never fitted: CLOP + SPRT tonight, lane F |
| PVS | coded, measured -13.8 +/- 10.6 at our depth: re-test on today's engine, lane F |
| Chess960 cornered bishop, king-trapped rook | MISSING: implemented today from Stockfish 11's source (USE_TRAPPED, off by default, bench unchanged at 157,328; mirror-symmetric on 4,455 real positions; fires in 22% of them): CLOP + SPRT tonight, lane F |
| PyPy JIT | not ours to choose: the arena runs bot.py in its own interpreter |
| PeSTO tables | not adopted: third-party tables; ours are Texel-fitted to our own eval and Chess960 data |
| internal board instead of python-chess inside the search | MISSING: the biggest lever left (below) |

Where we stand: the second overview puts CPython bots at ~15k nodes/s at 1550-1700 (10-15% vs Stockfish
2000) and PyPy bots at ~60k at 1750-1900 (20-30%). Ours: CPython, 34-37k nodes/s, ~6k nodes a move at
0.174 s, 24% against our Stockfish-2000 setting, lichess ~1670 (18 games). That is already the top of the
CPython tier; the 2,100-2,500 bots in the first overview are compiled engines searching ~1M nodes a move.

What we were overlooking (measured today, cProfile of bench): python-chess takes 71% of all self time and
C builtins another 18% (mostly called by python-chess); our own search and eval code is 9%, evaluate() 7%.
Move generation is ~25%, push/pop ~18%, legality filtering ~5%. So eval terms are almost free, and the
ceiling is python-chess's general-purpose board, which the second overview names as the reason fast Python
bots keep their own board and convert only at the root.

Track R, lean core ("wash the code"), proposed owner B2 from Monday (A1 reviews the gates):
- FastBoard: bitboards as ints, moves as ints (from | to << 6 | promo << 12 | flags), make/unmake with a small
  undo tuple, incremental Zobrist key, pseudo-legal generation into lists (no generators, no Move objects),
  legality checked lazily (own king attacked after make, only for moves actually searched), Chess960 castling
  from the castling-rights squares, en passant, promotions, repetition from the key history, 50-move rule,
  200-ply limit.
- It exposes the attributes evaluate() reads (pawns ... kings, occupied_co, occupied, turn, castling_rights,
  king(), attacks_mask()), so evaluate() runs unchanged. Root: chess.Board -> FastBoard -> search -> int move
  -> chess.Move; if that move is not in board.legal_moves, fall back to today's search (never an illegal move).
- Gates, all required: perft equal to python-chess on 300 Chess960 starts to depth 4 and 2,000 game positions
  to depth 3; 1M random plies with equal legal-move sets; evaluate() identical on 50k positions; bench >= 1.4x
  nodes/s with the same best move on >= 90% of 100 fixed-depth positions; Docker timing; timed SPRT [0, 10].
- Merge only if every gate passes by Wed 9 Dec 12:00 IST (RC1); otherwise shelve. Estimate, not measured:
  1.5-2x nodes/s, about +0.5-1 ply, roughly +40-80 Elo.
