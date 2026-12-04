# p1-04 Test farm: Linux Codespaces + distributed SPRT + calibration (B1, ~8 hours)

Owner: B1. Evidence and reasoning: docs/TESTING_RESEARCH.md (read it first, 5 minutes).
Goal: 20-50x more trustworthy games per hour than the Mac alone, without making tests less
realistic. Let the running NMP SPRT finish on the Mac; build this alongside (light CPU only).

## T0 Prerequisites (ask the user, they take 2 minutes)
- On the Mac: `gh auth login` (if needed), then `gh auth refresh -h github.com -s codespace`
  (browser device-code step: the user clicks through).
- Spending safety: personal accounts with no payment method are BLOCKED at the free quota
  (120 core-hours/month, 180 with Pro), never billed. Ask the user to confirm there is no payment
  method, or to set a $0 Codespaces budget.
- `gh api /repos/R1shik123/YSL-TWIZZY-IITB-CHESSBOT-EDITION/codespaces/machines` lists the machine
  types this repo may use: pick the largest (32-core if listed, else 16-core).

## T1 Reproducible environment (`.devcontainer/`)
- `devcontainer.json`: image `mcr.microsoft.com/devcontainers/python:1-3.11-bookworm`
  (Python 3.11 = arena), `postCreateCommand: bash .devcontainer/setup.sh`, no extensions needed.
- `setup.sh` (idempotent): `pip install -r requirements.txt`; fastchess 1.8.3-alpha linux tar into
  tools/bin/; Stockfish sf_19 linux build (`stockfish-ubuntu-x86-64-avx2.tar`) into tools/bin/stockfish;
  print versions; `python tools/bench.py --quiet`.
- Works the same in local VS Code Dev Containers (Docker) and in Codespaces.
- C1 parity gate: bench node count in the Codespace == on the Mac (identical, e.g. 502242 with
  NMP on), and `python tools/check_bot.py` = 0 FAIL there.

## T2 Codespace driver `tools/farm/cs.py` (thin wrapper over gh)
`create [--machine M]` (`gh codespace create -R <repo> -b main -m M --idle-timeout 30m`, prints the
name), `run NAME -- CMD` (`gh codespace ssh -c NAME -- "cd /workspaces/<repo> && git pull -q && CMD"`),
`get NAME REMOTE LOCAL` (`gh codespace cp -e -c NAME remote:REMOTE LOCAL`), `stop NAME`,
`list`. Long commands run under `nohup` remotely with output in runs/, polled with tail.
RULE: stop every codespace the moment its work is done (quota is core-hours; a 32-core box
burns 32 an hour). Record core-hours used in versions/CHANGELOG.md lines.

## T3 Distributed SPRT `tools/farm/farm.py`
- Workers file (`tools/farm/workers.json`, example committed as workers.example.json):
  `[{"name": "mac", "kind": "local", "timed": 3, "nodes": 8},
    {"name": "cs1", "kind": "codespace", "codespace": "<name>", "timed": 15, "nodes": 30},
    {"name": "vm1", "kind": "ssh", "host": "user@ip", "timed": 7, "nodes": 16}]`
  (`timed` = concurrency for timed games = physical cores - 1; `nodes` = all vCPUs).
- A test = A, B, their --a-opt/--b-opt flags, mode (`--st S` or `--nodes N`), nElo bounds
  (default [0, 20]), alpha = beta = 0.05, batch size (default 2 x concurrency pairs per worker).
- Each worker runs fastchess batches back to back through `tools/sprt.py --no-sprt` (same
  adapter, margin, 200-ply cap), each batch on a DISJOINT slice of the opening book: a global
  counter hands out `-openings ... order=sequential start=K`, so no opening repeats anywhere
  (node-limited games are deterministic). Timed: tools/books/chess960.epd; nodes: A2's random book.
- Parse each batch's final `Ptnml(0-2): [a, b, c, d, e]`; sum over all batches; LLR =
  `LLRcalc.LLR_normalized(elo0, elo1, counts)` (tools/farm/LLRcalc.py, vendored fishtest
  reference, MIT); bounds ln(beta/(1-alpha)) and ln((1-beta)/alpha) (= -2.94, +2.94). Decide as
  soon as a bound is crossed; cancel running batches; print games, W/D/L, pentanomial, logistic Elo
  +/- 95%, normalized Elo, LLR, games per worker. State saved after every batch (resumable).
- Time scaling for timed tests across different CPUs: each worker measures bench nodes/s once
  (`tools/bench.py --quiet`, cached per worker); its `st` = st_ref x (nps_ref / nps_worker) with
  nps_ref = the Mac's (configurable). For st < 0.2 pass HARD_MARGIN=0.03 to both engines.
- Must-have checks: (a) a farm run vs a single-machine fastchess run of the same test agree within
  noise; (b) killing the coordinator and `--resume` continues without losing pair counts.

## T2b GitHub Actions workers (the repo is PUBLIC for this experiment: standard runners are free
and unlimited, Linux runners have 4 vCPU / 16 GB, 20 concurrent jobs on the account, 6 h per job)
- `.github/workflows/farm-batch.yml`: trigger `workflow_dispatch` ONLY; `permissions: contents: read`;
  no secrets (public checkout needs none). Inputs: `ref` (exact commit SHA under test), `a`, `b`,
  `a_opts`, `b_opts`, `mode` (st|nodes), `value`, `pairs` (per shard), `shards` (<= 16),
  `start` (first opening index). Matrix `shard: fromJSON(...)`, `max-parallel: 16`,
  `fail-fast: false`, `timeout-minutes: 90`. Steps: checkout `ref`; setup-python 3.11 with pip
  cache; cache tools/bin (fastchess, stockfish) keyed by version; then `tools/sprt.py --no-sprt`
  on openings `start + shard * pairs` .. (disjoint); write `results.json` (Ptnml counts, W/D/L,
  games, slowest move, runner CPU model, bench nodes/s); `upload-artifact` with
  `retention-days: 1`. Never upload PGNs or code; results only.
- Per runner: timed concurrency 2 (4 vCPU = 2 physical cores), node-limited concurrency 4
  (confirm with C5 on a runner).
- `farm.py --actions`: dispatch a wave (`gh workflow run farm-batch.yml -f ...`), find its run id,
  poll `gh run view RUN --json status,conclusion` every 60 s, `gh run download RUN -D runs/farm/...`,
  add the shards' pair counts to the same LLR as local/codespace workers, next wave on fresh opening
  offsets until decided; `gh run cancel` the wave in flight once decided. Size waves so a shard runs
  15-25 min (startup is ~1 min). Expected: 16 runners x 2 timed games at st 0.1 ~ 10,000 games/h.
- Exact code: every wave runs the same `ref`; A/B by flags on that one file, or `versions/vN.py`.
- If the repo goes private again, Actions falls back to the 2,000-minute quota: farm.py must
  refuse `--actions` unless `gh repo view --json visibility` says PUBLIC.

## T4 Calibration (about 1-1.5 h of compute; write docs/TESTING_CALIBRATION.md, one table each)
- C1 Parity (T1 gate).
- C2 Draw ratio and pair distribution at st 0.1, st 0.25 and nodes 10000 (current main vs v2,
  400 games each). If the draw ratio is below 50%, keep balanced Chess960 starts (research: biased
  books only help above 50%).
- C3 Screen vs confirmation: the NMP result at st 0.1 on the farm vs B1's 0.25 s Mac run:
  same sign, comparable size?
- C4 Adjudication bias: 400 node-limited games on fixed openings with and without --adjudicate
  (deterministic, so compare game by game): % of games whose result changes; time saved.
- C5 Safe timed concurrency in the Codespace: think-time maxima at concurrency 8 / 15 / 24 at
  st 0.25 (from the fastchess log or check_bot --long runs): highest level with every move
  under 85% of the limit wins.
- C6 nodes/s of each worker (bench), for the time scaling.

## T5 Put the farm to work
Run the p1-03 queue (rows 2-7, then the row 5/9 confirmations) on the farm: screens with
[0, 20] bounds at st 0.1 (or nodes 10000 for PVS/LMR), confirmations at 0.25 s, no adjudication.

## Must not
Use more than 16 of the 20 concurrent Actions jobs (A2's datagen keeps 4). Add any secret, token or
`pull_request`/`pull_request_target` trigger to a workflow. Leave a codespace running idle.
Change bot.py behaviour while building the farm (flag defaults only change after an SPRT).

## Report (max 15 lines, after T3 and after T4)
codespace machine and core-hours used; parity result; farm vs single-machine agreement; C2-C6
numbers; games per hour achieved (timed and nodes); next queue item.
