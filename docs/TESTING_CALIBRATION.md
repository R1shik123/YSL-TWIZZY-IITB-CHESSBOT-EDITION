# Test-farm calibration (B1)

## C5: timed games per Actions runner (p1-10, 5 Dec 2026)

Timed A/A, `versions/v3.py` vs itself, st 0.25 on the ts2 protocol (each runner's time and safety margin
scaled by its bench nodes/s), plain Chess960 starts, 16 runners x 19 pairs = 608 games per level.
Each runner is a 4-vCPU Linux VM (2 physical cores with hyper-threading).

| games per runner | games | time losses | slowest move (share of the runner's st) | median nodes/move | A/A score |
|---|---|---|---|---|---|
| 2 | 608 | 0 | 0.186 s (65%) | 7413 | 49.4% |
| 3 | 608 | 0 | 0.181 s (69%) | 5447 (-27%) | 51.2% |
| 4 | 608 | 0 | 0.200 s (70%) | 4573 (-38%) | 52.5% |

Acceptance (p1-10): 0 time losses, slowest move <= 85% of the limit, median nodes/move within 5% of the
2-per-runner level, A/A near 50%. Levels 3 and 4 keep time but lose 27% and 38% of the nodes per move
(hyper-threads share a core): the engine searches less than it would in the arena. **Adopted: 2 games
per runner** (`farm.py --actions-conc 2`, the default).

Throughput at 2 per runner, st 0.25: 4194 games/h on 16 runners (608 games in 8.7 min including
runner start-up), so about 260 games/h per runner: ~4.7k games/h for an 18-runner lane, ~8.4k games/h
for one lane on 32 runners. Wave wall time depends on how fast GitHub hands out runners, so a single
wave's games/h is noisy (the 4-per-runner wave ran faster in wall time than the 3-per-runner one).
