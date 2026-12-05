# Self-play learning loop: what five full papers say, and our setup (A1, 6 Dec)

Read in full (every page incl. references):
1. Spall 1998, "An Overview of the Simultaneous Perturbation Method for Efficient Optimization" (APL Tech. Digest 19(4)).
2. Kocsis, Szepesvari, Winands 2005, "RSPSA: Enhanced Parameter Optimisation in Games" (ACG 11).
3. Veness, Silver, Uther, Blair 2009, "Bootstrapping from Game Tree Search" (NIPS 22) - TreeStrap.
4. Baxter, Tridgell, Weaver 1998, "KnightCap: a chess program that learns by combining TD(lambda) with game-tree search" (ICML).
5. Thrun 1995, "Learning to Play the Game of Chess" (NIPS 7) - NeuroChess.
(Coulom's CLOP paper was the intended #2 but is behind login walls on every mirror; not counted.)

## What changes in our SPSA (B1, p1-13)
- One game pair per perturbation (Kocsis: for a fixed budget the gradient error is smallest with one
  evaluation per perturbation and as many perturbations as possible). So every pair in a wave draws
  its OWN Bernoulli +/-1 vector; the coordinator sums result x delta / (2c) over all pairs of the wave.
- Common random numbers + antithetic pairs: theta+ and theta- play the same opening with colours swapped
  (variance reduction Kocsis measured at up to 4x for antithetic dealing). Our pairs already do this.
- Gains per Spall: a_k = a/(A+k)^alpha, c_k = c/k^gamma, Bernoulli +/-1 perturbations (uniform/normal are
  not allowed); per-parameter scales (c_i one meaningful step, e.g. 10 cp for a margin) because
  parameters differ in magnitude (RSPSA couples steps to scale for this reason).
- Cheaper objective for SEARCH parameters: Kocsis tuned search weights with a move-score objective
  (quality of the chosen move judged by a much deeper search on fixed positions): faster and less noisy,
  and the resulting weights played better in games (0.59 vs 0.55). Our deterministic oracle v2 is that
  objective: use it as SPSA stage 1 for search parameters once it validates, games as stage 2.
- Opponents: half of the pairs theta+/theta- vs each other, half vs a pool (Stockfish 1400-2000, v3, v4)
  with the same opponent, opening and colour for both signs (CRN) - KnightCap's self-play-only version
  scored 11% against its online-trained twin.

## What changes in eval learning (A2, Texel round 2)
- TreeStrap: train where the engine actually evaluates. Positions inside search trees are often
  unnatural and differ from game positions; training only on game positions mis-evaluates them.
  -> sample interior nodes and qsearch leaves from our own searches (plus game positions), quiet only.
- Targets from a deeper search of the SAME position (not the next game move): less sensitive to
  opponent blunders. Our labels: Stockfish depth 12 (D1-055), self-distilled as fallback.
- Start from the current weights and regularise towards them (KnightCap: starting near good weights
  converged in 300 games; from flat weights 1000 games gained only 300 Elo).
- Avoid source bias (NeuroChess learnt "queen in the centre is good" from grandmaster-game sampling):
  mix sources (our games vs the pool, Stockfish games, search-tree samples), hold out by source and by
  start position, and accept a weight set only if holdout error drops on every source.

## Sparring / anti-overfitting rules (everyone)
- Never tune against one opponent only; diverse opponents of similar strength (KnightCap).
- Diversity: all 960 starts; deterministic engines replay similar games, so vary openings, never
  repeat a start inside one SPSA run more than the pair needs.
- Holdouts: tune on starts 0-719, confirm on 720-959; ladder opponents never used in tuning.
- Speed beats knowledge (KnightCap was crushed by faster deeper searchers; NeuroChess's slow eval cost
  two orders of magnitude of search): every learned term is also judged by its time cost (timed SPRT).
