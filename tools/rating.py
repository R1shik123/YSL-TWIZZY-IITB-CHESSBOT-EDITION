#!/usr/bin/env python3
"""
Maximum-likelihood ratings in the BayesElo / Ordo style (tracking only; SPRTs still decide merges).

  python tools/rating.py ../ysl-data/games/ladder ../ysl-data/games/sfgames          # Stockfish-anchored pool
  python tools/rating.py --lichess ../ysl-data/games/lichess                          # lichess pool

Model (Coulom's BayesElo): with d = rating(White) - rating(Black) + ADV,
  P(White wins) = f(d - DRAW),  P(Black wins) = f(-d - DRAW),  P(draw) = 1 - both,  f(x) = 1 / (1 + 10^(-x / 400)).
ADV (first-move advantage) and DRAW (draw width) are fitted together with the ratings. Anchors are fixed:
stockfishNNNN players at UCI_Elo NNNN; with --lichess, every opponent at the lichess rating its PGN header
gives (so the result is "our rating in that pool"). Our players are grouped by version (ysl@<commit7>,
options kept as part of the name). Players not connected to an anchor are left out. 95% intervals come
from the inverse Hessian of the log-likelihood. Reads .pgn and .pgn.gz files or folders of them.
"""

import argparse
import gzip
import math
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

TAG = re.compile(r'\[(\w+) "([^"]*)"\]')


def games_from(paths):
    for p in paths:
        p = Path(p)
        files = sorted(p.rglob("*.pgn*")) if p.is_dir() else [p]
        for f in files:
            text = (gzip.open(f, "rt", encoding="utf-8", errors="replace") if f.suffix == ".gz"
                    else open(f, encoding="utf-8", errors="replace")).read()
            for g in re.split(r"\n\s*\n(?=\[\w+ \")", text):
                h = dict(TAG.findall(g))
                if h.get("Result") in ("1-0", "0-1", "1/2-1/2") and "White" in h:
                    yield h


def main():
    ap = argparse.ArgumentParser(description="BayesElo-style maximum-likelihood ratings.")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--lichess", action="store_true", help="anchor every non-ysl player at its PGN Elo header")
    ap.add_argument("--ours", default="ysl@|YSL_TWIZZY|my_bot", help="regex for our players")
    ap.add_argument("--adv", type=float, help="fix the first-move advantage (Elo) instead of fitting it")
    ap.add_argument("--draw", type=float, help="fix the draw width (Elo) instead of fitting it")
    args = ap.parse_args()
    ours = re.compile(args.ours)
    raw = []
    anchors = {}
    for h in games_from(args.paths):
        w, b = h["White"], h["Black"]
        if args.lichess:                         # opponents are distinct per rating snapshot: anchor each game
            for side, other in (("White", "Black"), ("Black", "White")):
                if not ours.search(h[side]) and h.get(f"{side}Elo", "?").isdigit():
                    name = f"{h[side]}@{h[side + 'Elo']}"
                    anchors[name] = float(h[f"{side}Elo"])
                    if side == "White":
                        w = name
                    else:
                        b = name
            if ours.search(h["White"]):
                w = h["White"]
            if ours.search(h["Black"]):
                b = h["Black"]
        r = {"1-0": 0, "1/2-1/2": 1, "0-1": 2}[h["Result"]]
        raw.append((w, b, r))
        for name in (w, b):
            m = re.fullmatch(r"stockfish(\d{4})", name)
            if m:
                anchors[name] = float(m.group(1))
    # keep the players connected to an anchor
    adj = {}
    for w, b, _ in raw:
        adj.setdefault(w, set()).add(b)
        adj.setdefault(b, set()).add(w)
    seen, stack = set(), [a for a in anchors if a in adj]
    while stack:
        x = stack.pop()
        if x not in seen:
            seen.add(x)
            stack += list(adj[x] - seen)
    games = [(w, b, r) for w, b, r in raw if w in seen and b in seen]
    free = sorted(p for p in seen if p not in anchors)
    if not free:
        sys.exit("no free players connected to an anchor")
    idx = {p: i for i, p in enumerate(free)}
    W = np.array([idx.get(w, -1) for w, _, _ in games])
    B = np.array([idx.get(b, -1) for _, b, _ in games])
    AW = np.array([anchors.get(w, 0.0) for w, _, _ in games])
    AB = np.array([anchors.get(b, 0.0) for _, b, _ in games])
    R = np.array([r for _, _, r in games])
    f = lambda x: 1 / (1 + 10 ** (-x / 400))

    nfix = (args.adv is not None) + (args.draw is not None)

    def nll(theta):
        rat = theta[:len(free)]
        rest = list(theta[len(free):])
        adv = args.adv if args.adv is not None else rest.pop(0)
        draw = abs(args.draw if args.draw is not None else rest.pop(0))
        rw = np.where(W >= 0, rat[np.maximum(W, 0)], AW)
        rb = np.where(B >= 0, rat[np.maximum(B, 0)], AB)
        d = rw - rb + adv
        pw, pl = f(d - draw), f(-d - draw)
        pd = np.clip(1 - pw - pl, 1e-12, 1)
        p = np.where(R == 0, pw, np.where(R == 2, pl, pd))
        return -np.log(np.clip(p, 1e-12, 1)).sum()

    start = np.concatenate([np.full(len(free), np.mean(list(anchors.values()))),
                            [30.0] * (args.adv is None), [100.0] * (args.draw is None)])
    res = minimize(nll, start, method="L-BFGS-B")
    th = res.x
    # numerical Hessian for the intervals
    k = len(th)
    Hm = np.zeros((k, k))
    eps = 1.0
    for i in range(k):
        for j in range(i, k):
            e_i, e_j = np.eye(k)[i] * eps, np.eye(k)[j] * eps
            v = (nll(th + e_i + e_j) - nll(th + e_i - e_j) - nll(th - e_i + e_j) + nll(th - e_i - e_j)) / (4 * eps * eps)
            Hm[i, j] = Hm[j, i] = v
    se = np.sqrt(np.clip(np.diag(np.linalg.pinv(Hm)), 0, None))
    rest = list(th[len(free):])
    adv = args.adv if args.adv is not None else rest.pop(0)
    draw = abs(args.draw if args.draw is not None else rest.pop(0))
    count = Counter()
    for w, b, _ in games:
        count[w] += 1
        count[b] += 1
    print(f"{len(games)} games, {len(free)} rated players, {len([a for a in anchors if a in seen])} anchors; "
          f"first-move advantage {adv:.0f}{' (fixed)' if args.adv is not None else ''}, draw width {draw:.0f}"
          f"{' (fixed)' if args.draw is not None else ''} (Elo units)")
    order = sorted(range(len(free)), key=lambda i: -th[i])
    for i in order:
        if ours.search(free[i]) or not args.lichess:
            print(f"  {free[i]:40} {th[i]:7.0f} +/- {1.96 * se[i]:3.0f}   ({count[free[i]]} games)")


if __name__ == "__main__":
    main()
