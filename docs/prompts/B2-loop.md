# B2: continuous training loop (lane P2), from Sun 6 Dec to the feature freeze

Run this loop on your own, round after round, until the feature freeze (Wed 10 Dec 12:00 IST, docs/PLAN.md).
Do not wait for A2 between rounds: A2 reviews `docs/reports/p2-loop.md` and writes in `docs/LOG-A2.md` if
the recipe must change. Your ownership is unchanged: EVALUATION and CONSTANTS: EVAL in my_bot/bot.py, and
tools/ except bench.py. Never edit SEARCH, ENTRY POINT or CONSTANTS: SEARCH. Never put Stockfish (or any engine
but ours) into training data or W (D-001). Tokens only as one-off git headers, never in files or output.

## Where we are (A2, 6 Dec)
main = v4 + Texel round 1 (p2-03 C1: lam 0.5, relabelled at 8000 nodes, Elo +29.3 +/- 13.8, 1984 games).
Results-only labels (C2, lam 1.0) lost. Eval A4-A8 on (T-a +76.9); removing mobility costs 57 Elo (T-b).
Data so far: D1-A (5,000 games, v2) and D2 (6,000 games, v3 + LMR + eval).

## Round 0, once (about 30 minutes)
1. tune.py: `--init BOT` (start from BOT's W and report "before" for those weights; default features.W),
   `--step S` (final = init + S x (best - init), default 1.0), `--max-change C` (clip each |final - init|
   to C, default off). `--selftest` must still pass.
2. A round driver (`tools/loop_round.py` or a shell script) that runs steps 3-6 below for round k and prints
   only the summary lines. It keeps your context small.

## Every round k (k = 2, 3, ...)
1. Games (Actions, datagen's 4 slots): `gh workflow run datagen.yml -f shards=8 -f games=750 -f nodes=3000
   -f seed=$((20000 + 100*k)) -f bot=my_bot` on current main. When it finishes: `gh run download <id> -D data/actions/r$k`,
   then delete that run's artifacts (the repo is public), then
   `python tools/datagen.py extract data/actions/r$k/*/*.pgn --per-game 10 --skip-plies 8 --out data/r$k.csv`.
   Dispatch round k+1's games as soon as round k's are downloaded (pipelining).
2. Window: the two newest game sets, `data/r$((k-1)).csv` + `data/r$k.csv` (older games came from weaker engines).
   For k = 2 that is yesterday's D2 extract + r2.
3. Relabel everything in the window with current main: `relabel.py <window csvs> --bot my_bot --nodes 8000
   --workers <logical cores - 1> --out data/win${k}_r.csv`.
4. Tune two candidates on the same split (`--seed $k`), both `--init my_bot` (defaults keep --freeze mat, --pst-sym):
   A: `--lam 0.5` (round 1's winner).  B: `--lam 0.25` (leans more on our search score; lam 1.0 lost).
5. Gate each candidate before any game: holdout loss below the init weights', holdout "vs result" MSE not above
   theirs, no non-material weight beyond +/-250, no change beyond +/-60 (else rebuild with `--max-change 60`).
   A candidate failing the gate is dropped.
6. Build `runs/cand${k}A.py` / `runs/cand${k}B.py` = main with W replaced; `tune.py --check <cand>` 2000/2000;
   `check_bot.py <cand>` 0 FAIL.
7. Test both against main in parallel with the farm, by A1's rules (p1-07 / p1-10): ts2, st 0.25,
   tools/books/chess960.epd, no adjudication, [0, 20], your lane's slot share.
8. Decide. One H1: merge it. Both H1: merge the larger Elo. Both H0: next round widens the window to three
   generations and adds a half-step candidate (`--step 0.5`) of the better one. Two rounds in a row without any H1:
   stop the loop and report; A2 changes the recipe.
9. Merge: only the W dict. `git pull --rebase` first; on the rebased main `tune.py --check my_bot` 2000/2000,
   `check_bot.py` 0 FAIL, bench (the node count changes with W: put the new number in the CHANGELOG line).
   CHANGELOG: `p2-loop r<k><A|B>: data (games, positions), relabel 8000 nodes, K, holdout a -> b,
   vs-result a -> b, SPRT line, merged | dropped`.
10. Append at most 10 lines to `docs/reports/p2-loop.md` (data counts, relabel rows/hour, both candidates'
   gate numbers and largest 5 changes, SPRT lines, decision) and push.

A round takes about 4-5 hours with pipelining (games ~1.5 h, relabel ~1-2 h on laptop 2, tune ~10 min,
SPRTs ~1-2 h on Actions), so about 2-3 rounds a day.

## Between rounds (while games, relabels and SPRTs run), in this order
1. Anything new in docs/LOG-A2.md addressed to B2, or a "TO B2" message from the user.
2. eval_bias: whenever a new analyze_games `moves.csv` appears (B1/A1 runs), run `tools/eval_bias.py ... --bot my_bot`
   and append its summary to `docs/reports/p2-eval-bias.md`. A2 turns it into specs for new terms.
3. p2-04 (finals: fit_values.py + variant-aware evaluation): done and tested by Tue 8 Dec 23:59 IST.
   Read A3's docs/FINALS_PLAYBOOK.md first and follow it where it differs from p2-04.
4. Track R (docs/TRACK_R.md) only if A1 assigns it to you there.

## Hard stops (stop the loop, report in docs/reports/p2-loop.md, wait for A2)
- Feature freeze Wed 10 Dec 12:00 IST: no W merge after it unless A1/A3 ask in writing; a round whose SPRT
  has not finished by then is dropped.
- `tune.py --check` below 2000/2000 after any rebase (for example a board change from Track R).
- Any crash, illegal move or time loss in a loop SPRT.
- Never: engine labels in training, edits outside your sections, data or artifacts in git, printed CSV rows.
