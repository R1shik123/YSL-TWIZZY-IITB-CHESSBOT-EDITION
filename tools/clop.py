#!/usr/bin/env python3
"""
CLOP (Coulom 2011, "CLOP: Confident Local Optimization for Noisy Black-Box Parameter Tuning") for a NEW
feature's 1-5 parameters, played on the farm against main (A1, docs/research/DATA_AND_TUNERS.md).

  python tools/clop.py --params tools/clop_qs.json --fixed USE_QS_CHECKS=1 --samples 400 --st 0.25

params file: {"QS_CHECK_MARGIN": {"min": 0, "max": 600, "int": true}, ...}

Each sample is one setting x drawn from the current weight function, played as engine A (bot.py with x and
--fixed) against engine B (bot.py as on main) for --farm-pairs game pairs on random tune starts (timed ts2,
2 games per runner). The model is a quadratic logistic regression of the game score on x (scaled to
[-1, 1]), weighted by the samples' weights exp((estimate - weighted mean) / (H sigma)) capped at 1, H = 3:
samples the model is confident are below the mean count for little. Refit every 1 + N/10
samples; new samples come from the box, accepted with the weight function's probability. The recommendation is the
weighted mean of the samples. State is saved after every wave (--resume). Then confirm with a timed SPRT.
"""

import argparse
import json
import random
import subprocess
import sys
from pathlib import Path

import numpy as np

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "tools"))
H = 3.0


def features(x):
    """[1, x_i, x_i * x_j for i <= j] for one scaled point x (1-D array)."""
    d = len(x)
    return np.array([1.0, *x, *[x[i] * x[j] for i in range(d) for j in range(i, d)]])


def fit(X, y, n, w, ridge=1e-3):
    """Weighted logistic regression of score fractions y (n games each) on quadratic features: Newton steps.
    Returns (beta, covariance)."""
    F = np.array([features(x) for x in X])
    beta = np.zeros(F.shape[1])
    cw = np.asarray(w) * np.asarray(n)
    for _ in range(50):
        p = 1 / (1 + np.exp(-F @ beta))
        g = F.T @ (cw * (y - p)) - ridge * beta
        Hm = (F * (cw * p * (1 - p))[:, None]).T @ F + ridge * np.eye(F.shape[1])
        step = np.linalg.solve(Hm, g)
        beta += step
        if np.abs(step).max() < 1e-8:
            break
    p = 1 / (1 + np.exp(-F @ beta))
    Hm = (F * (cw * p * (1 - p))[:, None]).T @ F + ridge * np.eye(F.shape[1])
    return beta, np.linalg.inv(Hm)


def weights(X, beta, cov):
    """Coulom's weight: exp((q - mean) / (H sigma)), capped at 1. A sample whose estimate q is H standard
    deviations below the weighted mean of the estimates counts e^-1 as much; far below, almost nothing."""
    F = np.array([features(x) for x in X])
    q = F @ beta
    sd = np.sqrt(np.maximum(1e-12, np.einsum("ij,jk,ik->i", F, cov, F)))
    w = np.ones(len(q))
    for _ in range(10):                        # weighted mean and weights depend on each other: iterate
        mean = (w * q).sum() / w.sum()
        w = np.minimum(1.0, np.exp((q - mean) / (H * sd)))
    return w, q, sd


def draw(rng, d, model):
    """A new scaled point: uniform in the box, kept if the model doesn't call it confidently below the mean."""
    for _ in range(10000):
        x = np.array([rng.uniform(-1, 1) for _ in range(d)])
        if model is None:
            return x
        beta, cov, mean = model
        f = features(x)
        if rng.random() < min(1.0, np.exp((f @ beta - mean) / (H * np.sqrt(max(1e-12, f @ cov @ f))))):
            return x
    return x


def to_value(spec, x):
    v = spec["min"] + (x + 1) / 2 * (spec["max"] - spec["min"])
    return int(round(v)) if spec.get("int") else round(float(v), 4)


def main():
    ap = argparse.ArgumentParser(description="CLOP tuning of a new feature's parameters on the farm.")
    ap.add_argument("--params")
    ap.add_argument("--fixed", action="append", default=[], metavar="NAME=VALUE", help="options for engine A only")
    ap.add_argument("--samples", type=int, default=400)
    ap.add_argument("--st", type=float, default=0.25)
    ap.add_argument("--nps-ref", type=int, default=29000)
    ap.add_argument("--farm-groups", type=int, default=16, help="samples per wave (one workflow run each)")
    ap.add_argument("--farm-shards", type=int, default=1)
    ap.add_argument("--farm-pairs", type=int, default=2, help="game pairs per sample")
    ap.add_argument("--save-pgn", action="store_true")
    ap.add_argument("--resume")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    from spsa import farm_wave
    rng = random.Random(args.seed)
    if args.resume:
        state = json.loads(Path(args.resume).read_text())
        args.state = args.resume
    else:
        ref = subprocess.run(["git", "rev-parse", "--verify", "HEAD^{commit}"], cwd=KIT, capture_output=True,
                             text=True).stdout.strip()
        state = {"params": json.loads(Path(args.params).read_text()), "fixed": args.fixed, "ref": ref,
                 "nps_ref": args.nps_ref, "bot": "my_bot", "samples": [], "N": args.samples}
        args.state = str(KIT / "runs" / f"clop-{Path(args.params).stem}.json")
    names = list(state["params"])
    d = len(names)
    model, last_fit = None, 0
    while len(state["samples"]) < state["N"]:
        xs = [draw(rng, d, model) for _ in range(args.farm_groups)]
        groups = []
        for x in xs:
            a = {n: to_value(state["params"][n], x[i]) for i, n in enumerate(names)}
            a.update({k: (float(v) if "." in v else int(v)) for k, v in (o.split("=", 1) for o in state["fixed"])})
            groups.append((a, {}))
        for x, res in zip(xs, farm_wave(groups, args, state)):
            if res:
                w, l, dr = res
                state["samples"].append({"x": [float(v) for v in x], "w": w, "l": l, "d": dr})
        S = state["samples"]
        N = len(S)
        if N and (model is None or N - last_fit >= 1 + N // 10):
            X = [np.array(s["x"]) for s in S]
            n = np.array([s["w"] + s["l"] + s["d"] for s in S], float)
            y = np.array([(s["w"] + 0.5 * s["d"]) / max(1, s["w"] + s["l"] + s["d"]) for s in S])
            wts = np.ones(N)
            for _ in range(3):
                beta, cov = fit(X, y, n, wts)
                wts, q, sd = weights(X, beta, cov)
            mean = float((wts * q).sum() / max(1, wts.sum()))
            model, last_fit = (beta, cov, mean), N
            rec = (np.array(X) * wts[:, None]).sum(0) / max(1, wts.sum())
            state["recommendation"] = {n: to_value(state["params"][n], rec[i]) for i, n in enumerate(names)}
            state["kept"] = round(float(wts.sum()), 1)
        Path(args.state).write_text(json.dumps(state, indent=1))
        games = sum(s["w"] + s["l"] + s["d"] for s in S)
        score = sum(s["w"] + 0.5 * s["d"] for s in S) / max(1, games)
        print(f"[{len(S):>4}/{state['N']}] {games} games, A scores {score:.1%}; recommendation "
              f"{state.get('recommendation')} ({state.get('kept')} effective samples)", flush=True)
    print("final:", " ".join(f"{k}={v}" for k, v in state["recommendation"].items()), "-> confirm with a timed SPRT")


if __name__ == "__main__":
    main()
