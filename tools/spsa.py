#!/usr/bin/env python3
"""
SPSA tuning of bot constants (search margins, reductions, eval weights) by self-play.

  python tools/spsa.py --params tools/spsa_params.json --nodes 3000 --iterations 2000
  python tools/spsa.py --params tools/spsa_params.json --st 0.1 --pairs 16     # time-based
  python tools/spsa.py --params ... --resume runs/spsa-<name>.json            # continue a run
  python tools/spsa.py --params tools/spsa_params_p1-14.json --farm --st 0.25 --iterations 8000 --save-pgn
                                                    # p1-13: one farm wave per step group on GitHub Actions

Every tuned name must be a module-level UPPERCASE int/float in the bot; tools/uci_bot.py
exposes those as UCI options. If the bot builds tables from them (an LMR table, PSTs), it
must define on_options_changed() to rebuild them.

params file (JSON):
  {"RFP_MARGIN": {"value": 90, "min": 40, "max": 200, "c_end": 10, "r_end": 0.002}, ...}
  c_end: perturbation at the end of the run, big enough to make roughly a 2-5 Elo difference;
  r_end: final learning rate (fishtest convention: a_end = r_end * c_end^2). Defaults: c_end
  = 5% of the range, r_end = 0.002.

Method (Spall's SPSA as used by fishtest): each step perturbs all parameters at once by
+/-c_k (random signs), plays game pairs between theta+ and theta- on the same openings,
and moves every parameter by a_k * (wins - losses) / c_k in the winning direction.
k counts game pairs; c_k and a_k shrink over the run. Thousands of pairs are normal:
use --nodes (hardware-independent, all cores) and a cloud machine. Confirm the result
with tools/sprt.py at the real time limit before keeping it.
"""

import argparse
import json
import math
import os
import random
import re
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "tools"))
from sprt import NODE_BOOK as BOOK, engine_args, ensure_book, find_fastchess   # noqa: E402  (node-limited: randomised book)

ALPHA, GAMMA = 0.602, 0.101


def play_batch(fc, bot, plus, minus, pairs, args, seed):
    """Play `pairs` game pairs theta+ vs theta-; return wins - losses of theta+."""
    fmt = lambda th: [f"{k}={round(v) if isinstance(v, int) else round(v, 4)}" for k, v in th.items()]
    cmd = [fc, *engine_args(bot, "plus", args.st, args.nodes, fmt(plus)),
           *engine_args(bot, "minus", args.st, args.nodes, fmt(minus)),
           "-each", "proto=uci", f"timemargin={args.margin_ms}",
           "-variant", "fischerandom",
           "-openings", f"file={BOOK}", "format=epd", "order=random", "-srand", str(seed),
           "-rounds", str(pairs), "-repeat", "-concurrency", str(args.concurrency),
           "-maxmoves", "100", "-recover", "-config", f"outname={args.state}.fc.json",
           "-resign", "movecount=4", "score=600", "twosided=true",
           "-draw", "movenumber=40", "movecount=10", "score=15"]
    out = subprocess.run(cmd, cwd=KIT, capture_output=True, text=True).stdout
    m = re.findall(r"Wins: (\d+), Losses: (\d+), Draws: (\d+)", out)
    if not m:
        sys.exit("fastchess gave no result:\n" + out[-2000:])
    w, l, d = map(int, m[-1])
    return w - l, w, l, d


def farm_wave(groups, args, state):
    """p1-13 --farm: one wave = len(groups) farm-batch.yml runs started together on Actions runners. Each group
    is one SPSA perturbation (theta+ as engine A, theta- as engine B, same file), timed st with the ts2 scaled
    margin, plain Chess960 starts, 2 games per runner, no adjudication. Returns [(w, l, d)] per group
    (None for a group whose run failed)."""
    import datetime as dt
    import time
    from farm.farm import REPO
    gh = lambda *a: subprocess.run(["gh", *a], capture_output=True, text=True)
    book = sum(1 for line in open(KIT / "tools" / "books" / "chess960_tune.epd") if line.strip())   # D1-061
    runs = []
    for i, g in enumerate(groups):
        # a group is (theta+, theta-) on the same file, or a dict {"a_opts", "b", "b_opts", "start"} (pool runs)
        if isinstance(g, dict):
            plus, minus, b, start = g["a_opts"], g.get("b_opts", {}), g["b"], g["start"]
        else:
            (plus, minus), b, start = g, state["bot"], f"t{random.randrange(book) + 1}"
        fmt = lambda th: " ".join(f"{k}={round(v) if isinstance(v, int) else round(v, 4)}" for k, v in th.items())
        fields = {"ref": state["ref"], "a": state["bot"], "b": b, "a_opts": fmt(plus), "b_opts": fmt(minus),
                  "mode": "st2", "value": f"{args.st}@{state['nps_ref']}", "pairs": args.farm_pairs,
                  "shards": args.farm_shards, "start": start}
        t0 = time.time()
        argv = ["workflow", "run", "farm-batch.yml", "-R", REPO, "--ref", "main"]
        for k, v in fields.items():
            argv += ["-f", f"{k}={v}"]
        r = gh(*argv)
        title = " ".join(f"farm {start} {state['ref']} {b} [{fields['a_opts']}] [{fields['b_opts']}]".split())
        run_id = None
        for _ in range(30 if r.returncode == 0 else 0):
            time.sleep(5)
            lst = gh("run", "list", "-R", REPO, "--workflow", "farm-batch.yml", "--limit", "40",
                     "--json", "databaseId,displayTitle,createdAt")
            for run in json.loads(lst.stdout or "[]"):
                created = dt.datetime.fromisoformat(run["createdAt"].replace("Z", "+00:00")).timestamp()
                if " ".join(run["displayTitle"].split()) == title and created >= t0 - 30:
                    run_id = run["databaseId"]
                    break
            if run_id:
                break
        if not run_id:
            print(f"  group {i}: dispatch failed: {(r.stderr or r.stdout).strip()[-200:]}", flush=True)
        runs.append(run_id)
    pending = {x for x in runs if x}
    while pending:
        time.sleep(60)
        for run_id in list(pending):
            v = gh("run", "view", str(run_id), "-R", REPO, "--json", "status")
            try:
                if json.loads(v.stdout)["status"] == "completed":
                    pending.discard(run_id)
            except (ValueError, KeyError):
                pass
    out = []
    for run_id in runs:
        if not run_id:
            out.append(None)
            continue
        dest = KIT / "runs" / "farm" / Path(args.state).stem / str(run_id)
        gh("run", "download", str(run_id), "-R", REPO, "-D", str(dest), *([] if args.save_pgn else ["-p", "results-*"]))
        w = l = d = 0
        for f in dest.glob("results-*/results.json"):
            res = json.loads(f.read_text())
            if res.get("games"):
                _, wins, losses, draws = res["games"]
                w, l, d = w + wins, l + losses, d + draws
        out.append((w, l, d) if w + l + d else None)
    return out


def main():
    ap = argparse.ArgumentParser(description="SPSA tuning through fastchess.")
    ap.add_argument("--params", required=True, help="JSON file of parameters (see module doc)")
    ap.add_argument("--bot", default="my_bot")
    ap.add_argument("--iterations", type=int, default=2000, help="total game pairs (N)")
    ap.add_argument("--pairs", type=int, default=0, help="game pairs per fastchess call (default: concurrency)")
    ap.add_argument("--nodes", type=int, help="node-limited games (recommended)")
    ap.add_argument("--st", type=float, default=0.1, help="seconds per move if --nodes is not given")
    ap.add_argument("--margin-ms", type=int, default=50)
    ap.add_argument("--concurrency", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--resume", help="state file of an earlier run")
    ap.add_argument("--fastchess")
    ap.add_argument("--farm", action="store_true", help="p1-13: play on GitHub Actions runners (timed ts2), one wave "
                    "of --farm-groups perturbations at a time; state saved after every wave")
    ap.add_argument("--farm-groups", type=int, default=8, help="perturbations per wave (one workflow run each)")
    ap.add_argument("--farm-shards", type=int, default=4, help="runners per perturbation (2 games each at a time)")
    ap.add_argument("--farm-pairs", type=int, default=8, help="game pairs per runner")
    ap.add_argument("--save-pgn", action="store_true", help="--farm: keep every game (training data)")
    ap.add_argument("--pool", help="--farm, SPSA #2 protocol (D1-066): comma-separated pool opponents (e.g. "
                    "stockfish1400,stockfish1600,versions/v4.py); a --pool-share of the perturbations play theta+ and "
                    "theta- each against the same pool opponent on the same start instead of each other")
    ap.add_argument("--pool-share", type=float, default=0.5)
    ap.add_argument("--nps-ref", type=int, help="--farm: reference nodes/s for the ts2 time scaling (default: bench "
                    "here; pass it whenever this machine is busy, or the games get far too little time)")
    ap.add_argument("--ref", help="--farm: commit the runners play (default local HEAD; must be pushed)")
    args = ap.parse_args()

    fc = None if args.farm else find_fastchess(args.fastchess)
    ensure_book()
    args.pairs = args.farm_groups * args.farm_shards * args.farm_pairs if args.farm else (args.pairs or args.concurrency)
    runs = KIT / "runs"
    runs.mkdir(exist_ok=True)
    if args.resume:
        state = json.loads(Path(args.resume).read_text())
        args.state = args.resume
    else:
        spec = json.loads(Path(args.params).read_text())
        state = {"bot": args.bot, "N": args.iterations, "k": 0, "history": [], "params": {}}
        for name, p in spec.items():
            span = p["max"] - p["min"]
            state["params"][name] = {"value": p["value"], "min": p["min"], "max": p["max"],
                                     "int": isinstance(p["value"], int),
                                     "c_end": p.get("c_end", 0.05 * span), "r_end": p.get("r_end", 0.002)}
        args.state = str(runs / f"spsa-{Path(args.params).stem}.json")
        if args.farm:
            if args.nodes:
                sys.exit("--farm plays timed games (--st), not --nodes")
            ref = args.ref or "HEAD"
            state["ref"] = subprocess.run(["git", "rev-parse", "--verify", ref + "^{commit}"], cwd=KIT,
                                          capture_output=True, text=True).stdout.strip()
            if not state["ref"]:
                sys.exit(f"unknown ref {ref}")
            bench = "" if args.nps_ref else subprocess.run([sys.executable, str(KIT / "tools" / "bench.py"), "--quiet", "--depth", "4"],
                                   cwd=KIT, capture_output=True, text=True).stdout
            state["nps_ref"] = args.nps_ref or int(re.search(r"(\d+) nodes/s", bench).group(1))
            if state["nps_ref"] < 15000:
                sys.exit(f"reference {state['nps_ref']} nodes/s looks like a busy machine: pass --nps-ref")
            state["st"] = args.st
    N = state["N"]
    A = 0.1 * N
    params = state["params"]
    print(f"SPSA on {state['bot']}: {len(params)} parameters, {N} pairs, {args.pairs} per batch, "
          f"{'nodes=' + str(args.nodes) if args.nodes else 'st=' + str(args.st)}\nstate: {args.state}\n", flush=True)

    if args.farm:
        if args.resume:
            args.st = state["st"]
        while state["k"] < N:
            groups, meta = [], []
            pool = [x for x in (args.pool or state.get("pool") or "").split(",") if x]
            state["pool"] = ",".join(pool)
            book = sum(1 for line in open(KIT / "tools" / "books" / "chess960_tune.epd") if line.strip())
            for _ in range(args.farm_groups):
                flips, plus, minus, ck = {}, {}, {}, {}
                for name, p in params.items():
                    c = p["c_end"] * N ** GAMMA
                    ck[name] = c / (state["k"] + 1) ** GAMMA
                    flips[name] = random.choice((-1, 1))
                    lo, hi = p["min"], p["max"]
                    cast = (lambda v: int(round(v))) if p["int"] else float
                    plus[name] = cast(min(hi, max(lo, p["value"] + ck[name] * flips[name])))
                    minus[name] = cast(min(hi, max(lo, p["value"] - ck[name] * flips[name])))
                if pool and random.random() < args.pool_share:
                    # common random numbers: theta+ and theta- meet the same opponent on the same start and colours
                    opp, start = random.choice(pool), f"t{random.randrange(book) + 1}"
                    groups += [{"a_opts": plus, "b": opp, "start": start}, {"a_opts": minus, "b": opp, "start": start}]
                    meta.append((flips, ck, 2))
                else:
                    groups.append((plus, minus))
                    meta.append((flips, ck, 1))
            results = farm_wave(groups, args, state)
            tot = [0, 0, 0]
            i = 0
            for flips, ck, nruns in meta:
                part = results[i:i + nruns]
                i += nruns
                if any(r is None for r in part):
                    continue
                if nruns == 1:
                    w, l, d = part[0]
                    res_wl = w - l                 # theta+ against theta- directly
                else:
                    (w, l, d), (w2, l2, d2) = part
                    # theta+ minus theta- against the same pool opponent; halved to match a direct match's scale
                    res_wl = ((w - l) - (w2 - l2)) / 2
                tot = [tot[0] + w, tot[1] + l, tot[2] + d]
                k = state["k"]
                for name, p in params.items():
                    a_end = p["r_end"] * p["c_end"] ** 2
                    ak = a_end * (A + N) ** ALPHA / (A + k + 1) ** ALPHA
                    p["value"] = min(p["max"], max(p["min"], p["value"] + ak * res_wl / ck[name] * flips[name]))
                state["k"] = k + (w + l + d) // 2
            if not any(results):
                sys.exit("a whole wave failed: stopping (resume with --resume once the farm works)")
            state["history"].append({"k": state["k"], "w": tot[0], "l": tot[1], "d": tot[2],
                                     "values": {n: round(p["value"], 3) for n, p in params.items()}})
            Path(args.state).write_text(json.dumps(state, indent=1))
            shown = ", ".join(f"{n}={p['value']:.2f}" for n, p in params.items())
            print(f"[{state['k']:>6}/{N}] +{tot[0]} ={tot[2]} -{tot[1]}  {shown}", flush=True)
    while state["k"] < N:
        k = state["k"]
        flips, plus, minus, ck = {}, {}, {}, {}
        for name, p in params.items():
            c = p["c_end"] * N ** GAMMA
            ck[name] = c / (k + 1) ** GAMMA
            flips[name] = random.choice((-1, 1))
            lo, hi = p["min"], p["max"]
            cast = (lambda v: int(round(v))) if p["int"] else float
            plus[name] = cast(min(hi, max(lo, p["value"] + ck[name] * flips[name])))
            minus[name] = cast(min(hi, max(lo, p["value"] - ck[name] * flips[name])))
        result, w, l, d = play_batch(fc, state["bot"], plus, minus, args.pairs, args,
                                     seed=random.randrange(1, 10 ** 9))
        for name, p in params.items():
            a_end = p["r_end"] * p["c_end"] ** 2
            a = a_end * (A + N) ** ALPHA
            ak = a / (A + k + 1) ** ALPHA
            p["value"] = min(p["max"], max(p["min"], p["value"] + ak * result / ck[name] * flips[name]))
        state["k"] = k + args.pairs
        state["history"].append({"k": state["k"], "w": w, "l": l, "d": d,
                                 "values": {n: round(p["value"], 3) for n, p in params.items()}})
        Path(args.state).write_text(json.dumps(state, indent=1))
        shown = ", ".join(f"{n}={p['value']:.1f}" for n, p in list(params.items())[:6])
        print(f"[{state['k']:>6}/{N}] +{w} ={d} -{l}  {shown}{' ...' if len(params) > 6 else ''}", flush=True)

    print("\nFinal values (round, paste into bot.py, then confirm with tools/sprt.py):")
    for name, p in params.items():
        v = round(p["value"]) if p["int"] else round(p["value"], 4)
        print(f"{name} = {v}")


if __name__ == "__main__":
    main()
