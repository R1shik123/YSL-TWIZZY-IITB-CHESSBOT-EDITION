# p1-12 Arena emulation (organisers' answer) and a bigger thinking budget

Owner: B1. Organisers' answer (5 Dec): each bot runs in its own Linux Docker container (Python 3.11)
with a 1-CPU quota and 256 MB RAM, no threads or multiprocessing; a few games run in parallel, never
more than half the machine's CPU threads.

## What it means
- Our farm already matches the density: 2 timed games per 4-vCPU runner = half the threads busy,
  Linux. Timed results so far are realistic. Memory is a cgroup limit (resident memory, not
  address space): we use ~25-65 MB, safe.
- A 1-CPU quota cannot throttle a single-threaded process that never exceeds 1 CPU; wall-clock
  deadlines (perf_counter) are unaffected.
- The fixed overhead on Linux is small (A1 measured ~4 ms outside the search). Our deadline
  min(0.70 T, T - 0.095) = 0.155 s at Round 1 leaves ~140 ms unused before the 0.30 s kill. That
  margin was sized for an unknown OS and heavy overload; both are now ruled out.

## Task
1. Arena emulation on Actions: run each engine inside Docker exactly like the arena:
   `docker run -i --rm --cpus=1 --memory=256m --network=none -v $PWD:/r -w /r python:3.11-slim`
   with requirements pre-installed in a small image built once per wave (`docker build`, tagged,
   cached). fastchess `restart=on` (a fresh container per game, like the arena). 2 games per runner.
2. Measure at Round 1 (0.25 s): time losses, slowest move as fastchess sees it, nodes per move, for
   two budgets: (a) current min(0.70 T, T - 0.095); (b) min(0.80 T, T - 0.050) = 0.200 s at 0.25,
   0.400 s at 0.5, 0.800 s at 1.0. 600 games each (timed A/A within the budget is enough: we
   measure timing, not Elo).
3. Adopt (b) if: 0 time losses, slowest move <= 0.25 s (still 50 ms under the kill point), memory peak
   < 150 MB. Then set HARD_STOP = 0.80, HARD_MARGIN = 0.050 on main (one commit, selftest + check_bot),
   and run one timed confirmation, new budget vs old, [0, 20] (expect + Elo: ~29% more search at R1).
4. Keep the Docker wrapper as `--docker` in farm.py/sprt.py for the final release confirmation.

Report (max 6 lines): both budgets' losses/slowest/nodes, decision, confirmation SPRT line.
