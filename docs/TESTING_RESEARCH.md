# TESTING_RESEARCH: getting the most trustworthy games per hour (A1, 4 Dec 2026)

Question: how do we test far faster without making the tests less realistic? Two levers only:
(1) more information per game (statistics, openings, pairing), (2) more games per hour (cores,
time control, overhead). Realism constraints: Chess960 starts, Python 3.11 + python-chess 1.11.2,
our real time policy, one core per bot, the arena's draw rules.

## 1. Information per game (papers read in full)

- Van den Bergh, "Comments on Normalized Elo": games needed to separate two engines scale with
  1/(normalized Elo)^2. Worst-case expected SPRT length (alpha = beta = 0.05) is about
  1,046,535 / (elo1 - elo0)^2 games in normalized Elo, and about 639,770 / (elo1 - elo0)^2 when the
  true value sits on a bound. So [0, 10] costs ~6,400-10,500 games, [0, 20] ~1,600-2,600, [0, 40]
  ~400-650. Big real gains end far sooner. CONSEQUENCE: with ~6 days left, screens use wide bounds
  ([0, 20] or [0, 30]); [0, 10] only on a big machine; [0, 5] never.
  The same paper gives the LLR used by fishtest: LLR ~ N/2 log((1+(t-t0)^2)/(1+(t-t1)^2)) on
  normalized t-values, with pentanomial pair statistics; reference code vendored in
  tools/farm/LLRcalc.py (vdbergh/pentanomial, MIT).
- Van den Bergh, "The accounting identity": with paired games (same opening, colours reversed),
  per-game variance drops by the mean squared opening bias: V3 - V5 = E(b^2). Pentanomial statistics
  are never worse than trinomial and better the more the openings differ. fastchess already reports
  pentanomial; any distributed setup must keep pairs together and aggregate pair counts.
- Van den Bergh, "From the draw ratio to normalized Elo": under the BayesElo model, normalized Elo is
  proportional to sqrt(d(1-d)), maximal at a 50% draw ratio. Fishtest's unbalanced opening books
  help because strong engines draw ~90%; pushing d to 50% cut games by ~80% in his example.
  CONSEQUENCE for us: shallow Python engines draw far less than 50%, so biased openings would make
  things WORSE (fewer draws -> smaller sqrt(d(1-d))). Keep balanced Chess960 starts; measure our draw
  ratio before ever changing the book (calibration C2 below).
- Schaeffer-style determinism: node-limited games are deterministic, so a repeated opening replays
  the same game (A2 found this; fixed with a large randomised book). Pairs must use distinct
  openings or the effective sample is smaller than the game count.

## 2. Games per hour (platform research)

| Source | What you get | Free amount | Notes |
|---|---|---|---|
| B1's Mac | 3 performance cores for timed games, 8 for node-limited | already used | efficiency cores distort timed games |
| GitHub Codespaces | Linux VMs, 2-32 cores (32 cores = 128 GB) | 120 core-hours/month per personal account (Pro: 180) | 32-core: 3.75 h free; blocked (not billed) at quota without a payment method; each teammate has their own quota |
| GitHub Actions | 2 vCPU / 8 GB runners on private repos | 2,000 min/month (Pro 3,000); 20 concurrent jobs (Pro 40); 6 h per job | A2 already uses this for datagen shards: shared budget |
| Student credits (pending) | DigitalOcean $200, Azure for Students $100 | | tens of hours of a 16-32 vCPU VM each |
| OpenBench (AndyGrant) | distributed SPRT server + workers, FRC books, nps-scaled time controls | free software | needs a hosted Django server and engines built by `make`: too heavy for 6 days |

Throughput estimates (games about 120 plies):
- Mac, timed 0.25 s, 3 cores: ~350 games/h. Timed 0.1 s (+ margin override): ~1,000 games/h.
- 32-core Codespace (16 physical): timed 0.1 s at concurrency 15: ~5,000 games/h; 0.25 s: ~1,700/h;
  node-limited (10k nodes) at concurrency 30: ~3,000-4,000/h.
- So one free 32-core quota (3.75 h) is ~15-20k screening games: more than the Mac does in a week.

## 3. Realism safeguards (keep the tests honest while going faster)

- Same environment everywhere: a devcontainer pinned to Python 3.11, chess 1.11.2, numpy 2.4.4,
  fastchess 1.8.3, Stockfish 19 (Linux). Cross-machine check: bench node counts must be IDENTICAL on
  the Mac and in the Codespace (they depend only on code, not CPU speed).
- Timed games only on physical cores: concurrency <= physical cores - 1 (Codespaces vCPUs are
  hyperthreads: 32 vCPU = 16 physical). Node-limited games may use every vCPU.
- Same thinking budget on different CPUs (OpenBench's trick: scale the time control by measured
  speed): each worker measures bench nodes/s and scales `st` so the bot gets the reference
  machine's node budget per move. Needed when pooling games from different machines.
- Linux referee overhead is ~4 ms vs ~34 ms on the Mac (A1 measured): Linux timed results are
  slightly optimistic for a Mac/Windows arena; final confirmations still run with the real margin.
- Two-stage testing like fishtest/OpenBench: fast screen (st 0.1 or nodes), then confirmation at
  0.25 s with no adjudication; final release checks with no adjudication at all.

## 4. Decision

Best return for the next 8 hours, in order (B1 builds, spec p1-04):
1. Reproducible Linux devcontainer + one large Codespace driven from the Mac with `gh` (huge, simple).
2. A small distributed SPRT coordinator: fastchess batches on several workers (Mac, Codespaces, any
   SSH VM), pentanomial pair counts summed, fishtest LLR, stop all workers when decided, per-worker
   time scaling by measured speed.
3. Calibration runs that decide our settings with data (draw ratio, screen vs confirm agreement,
   adjudication bias, safe concurrency).
4. Then the Phase 2 SPRT queue moves to the farm.
UPDATE (user decision): the repo is public for this testing experiment, so standard Actions runners are
free and unlimited with 4 vCPU / 16 GB each: the farm gets up to 16 of the 20 concurrent jobs (A2's
datagen keeps 4). OpenBench is still not worth the setup time.

Sources: Van den Bergh, Comments on Normalized Elo; The Accounting Identity; From the Draw Ratio to
Normalized Elo (fishtest mathematics); vdbergh/pentanomial; GitHub Codespaces billing docs and
2026 pricing pages; GitHub Actions limits docs; OpenBench README and wiki; A2's book finding.
