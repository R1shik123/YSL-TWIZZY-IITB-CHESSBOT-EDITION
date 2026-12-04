#!/usr/bin/env python3
"""
SPSA tuning of bot constants (search margins, reductions, eval weights) by self-play.

  python tools/spsa.py --params tools/spsa_params.json --nodes 3000 --iterations 2000
  python tools/spsa.py --params tools/spsa_params.json --st 0.1 --pairs 16     # time-based
  python tools/spsa.py --params ... --resume runs/spsa-<name>.json            # continue a run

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
    args = ap.parse_args()

    fc = find_fastchess(args.fastchess)
    ensure_book()
    args.pairs = args.pairs or args.concurrency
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
    N = state["N"]
    A = 0.1 * N
    params = state["params"]
    print(f"SPSA on {state['bot']}: {len(params)} parameters, {N} pairs, {args.pairs} per batch, "
          f"{'nodes=' + str(args.nodes) if args.nodes else 'st=' + str(args.st)}\nstate: {args.state}\n", flush=True)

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
