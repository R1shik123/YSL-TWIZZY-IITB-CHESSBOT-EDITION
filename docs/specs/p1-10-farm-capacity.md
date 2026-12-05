# p1-10 More farm capacity: all free runner slots + 3 timed games per runner (if safe)

Owner: B1. A2 informed via LOG-A1 (datagen keeps priority on its 4 slots while it runs).

## 1. Use every free slot (40 concurrent jobs: the account is now GitHub Pro via the Student Pack)
- Before each wave, farm.py counts running jobs: `gh run list --workflow datagen.yml --status in_progress`
  and in-progress farm waves of the OTHER lane (B2), then sizes its wave to the free slots:
  40 - 4 (datagen, while it runs) - 4 (A3, if running) - the other lane's shards, capped at 32 per lane, minimum 4.
- When both lanes test at once they split the free slots evenly (16 + 16 with datagen and A3 running).
  Print the shard count chosen for every wave.

## 2. Three timed games per 4-vCPU runner, only if it stays realistic (calibration C5)
On one wave of 16 runners, plain Chess960 starts, st 0.25, v3 vs v3 (timed A/A), 600+ games each at
concurrency 2, 3 and 4 games per runner. For each level report, from the PGN comments:
- time losses (must be 0), slowest move as seen by fastchess (must be <= 0.21 s, i.e. under 85% of
  the limit with the 50 ms tolerance unused), median nodes per move (must be within 5% of the
  concurrency-2 median: fewer nodes per move = a weaker, less realistic engine), A/A score (~50%).
Adopt the highest level that passes all four; stay at 2 otherwise. Expected: 3 passes on 4 vCPUs
(2 physical cores with hyper-threading) only if nodes/move holds up; 4 almost certainly fails.

## Report (max 6 lines)
the C5 table (concurrency, time losses, slowest move, median nodes/move, A/A score), the level
adopted, games/hour now (timed st 0.25, full farm).
