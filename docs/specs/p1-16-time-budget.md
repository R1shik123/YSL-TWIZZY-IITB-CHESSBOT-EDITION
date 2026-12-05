# p1-16 Push the thinking time to the limit, safely (A1, 6 Dec)

## Facts
- Round limits 0.25 / 0.5 / 1.0 s; the referee kills at limit + 50 ms. Today the search stops at
  min(0.70 T, T - 0.095): 0.155 / 0.35 / 0.70 s = 62% / 70% / 70% of the limit.
- The bot itself is precise: it checks the clock at every node; A1 measured 155.3 ms per move for a
  155 ms deadline (0.3 ms past it), and the post-search draw guard costs 0.24 ms per call at ply 180.
  So the time past our deadline is almost all OUTSIDE the bot (process I/O, Docker, scheduling).
- The overhead is a fixed number of milliseconds, not a share of T, so a percentage cap wastes the
  most time in Rounds 2 and 3 (0.35 s of 0.5, 0.70 s of 1.0).

## Task
1. Root-cause the single Docker time loss at the 0.200 s budget: move number, think time as fastchess
   saw it, and whether it was move 1 of a game. Suspect: uci_bot reloads bot.py on ucinewgame; if
   fastchess sends `go` before that reload finishes, the reload lands inside move 1's clock (the arena
   imports before the game, on a separate 5 s budget). Fix the harness (isready/readyok after
   ucinewgame) if so.
2. Import-time warm-up (the arena gives import its own 5 s): at the end of bot.py's import, run a short
   throwaway search (~0.2 s) on a fixed position, then reset TT/history. First moves then run warm.
   Bench node count must not change.
3. Measure the overhead distribution in the Docker arena emulation (own container per game, 1 CPU,
   256 MB, 2 games per 4-vCPU runner): for >= 10,000 moves at T = 0.25 log (a) time inside get_move and
   (b) time as fastchess sees it; overhead = (b) - (a). Report p50, p99, p99.9 and max, separately for
   move 1, forced moves and long games (ply > 150).
4. New rule: deadline = T - M, one absolute margin for all rounds, M = max(p99.9 overhead + 20 ms,
   observed max overhead - 25 ms), never below 30 ms. Worst case stays at least 25 ms inside the 50 ms
   tolerance. Expected: ~0.20-0.22 s / ~0.45-0.47 s / ~0.95-0.97 s.
5. Validate the new rule with another 10,000 Docker moves at each of 0.25, 0.5 and 1.0 s: 0 time
   losses and max observed <= T + 25 ms. Then a timed SPRT new rule vs old at 0.25, holdout starts,
   [0, 10].
Report (max 8 lines): the time-loss cause, overhead percentiles, chosen M, validation counts, SPRT line.
