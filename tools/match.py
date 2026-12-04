"""
Play a match between two bots with the kit's own referee, several games at once,
and report the result with a 95% confidence interval.

  python tools/match.py --b level2 --games 100                  # my_bot vs house level 2
  python tools/match.py --a my_bot --b versions/v3.py --games 400 --seed 7
  python tools/match.py --b stockfish1500 --games 60 --time 0.5
  python tools/match.py --report runs/one.jsonl runs/two.jsonl  # pool earlier runs

How to read it honestly
  * Decide --games before you start and look at the summary only at the end.
    The running score is printed for progress, not for deciding when to stop.
  * Twenty games is about +/-8-11% on the score at one standard error; a
    change worth a few percent needs several hundred. The interval in the summary says how sure you are.
  * Every game is appended to the log the moment it ends, so a killed run loses
    nothing, and --report rebuilds the summary from the file. There is
    deliberately no way to drop games or report "the first N".

Games come in pairs: each Chess960 position is played twice with colours
swapped, as in the competition. Positions come from --seed, so two runs with the
same seed and game count play the same openings: use the same seed when you
compare two versions against the same opponent.

Parallel games share your CPU: keep --workers below your number of physical
cores, and don't run anything heavy alongside, or time losses will be the
laptop's fault rather than the bot's.
"""

import argparse
import json
import os
import random
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import FAILURE_WORDS, KIT, label_for, resolve_bot, score_stats  # noqa: E402

from core import config, variants  # noqa: E402
from core.bot_runner import BotProcess  # noqa: E402
from core.positions import pick_positions  # noqa: E402
from core.referee import play_game  # noqa: E402


def play_one(job):
    """One game, in a worker process. Returns a plain dict (one line of the log)."""
    a = BotProcess(job["a_path"], name=job["a"], stderr=subprocess.DEVNULL)
    b = BotProcess(job["b_path"], name=job["b"], stderr=subprocess.DEVNULL)
    white, black = (a, b) if job["a_white"] else (b, a)
    r = play_game(white, black, job["position"], job["time"], variant=job["variant"],
                  max_plies=job["max_plies"], event="tools/match.py")
    a_times = r.think_times.get(job["a"], [])
    b_times = r.think_times.get(job["b"], [])
    return {
        "game": job["game"], "position": job["position"], "a": job["a"], "b": job["b"],
        "a_white": job["a_white"], "result": r.result, "reason": r.reason, "plies": r.plies,
        "a_score": r.score_for(job["a_white"]),
        "a_max_think": max(a_times, default=0.0), "b_max_think": max(b_times, default=0.0),
        "time": job["time"], "variant": job["variant"], "seed": job["seed"],
        "error": (r.error or "").strip()[-300:], "pgn": r.pgn, "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def read_logs(paths):
    games = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    games.append(json.loads(line))
    return games


def report(games):
    if not games:
        print("no games")
        return
    setups = Counter((g["a"], g["b"], g["time"], g["variant"]) for g in games)
    if len(setups) > 1:
        print("WARNING: pooling different set-ups:", ", ".join(f"{a} vs {b} @ {t}s {v}" for a, b, t, v in setups))
    a, b, limit, variant = setups.most_common(1)[0][0]
    w = sum(1 for g in games if g["a_score"] == 1.0)
    d = sum(1 for g in games if g["a_score"] == 0.5)
    l_ = sum(1 for g in games if g["a_score"] == 0.0)
    st = score_stats(w, d, l_)

    def failures(lost_by_a):
        c = Counter()
        for g in games:
            lost = g["a_score"] == 0.0 if lost_by_a else g["a_score"] == 1.0
            if lost and any(word in g["reason"] for word in FAILURE_WORDS):
                c[g["reason"].split(" (")[0]] += 1
        return ", ".join(f"{k} {v}" for k, v in c.most_common()) or "none"

    endings = Counter(g["reason"].split(" (")[0] for g in games)
    slowest = max(g["a_max_think"] for g in games)
    near_limit = sum(1 for g in games if g["a_max_think"] > 0.85 * g["time"])
    print("=" * 72)
    print(f" {a} vs {b}: {st['n']} games at {limit} s/move ({variant})")
    print(f"   {a}: +{w} ={d} -{l_}   score {st['score']:.1%}   "
          f"Elo {st['elo']:+.0f}  (95%: {st['elo_lo']:+.0f} .. {st['elo_hi']:+.0f})   LOS {st['los']:.1%}")
    print(f"   games {a} lost by failure: {failures(True)}")
    print(f"   games {b} lost by failure: {failures(False)}")
    print("   endings: " + ", ".join(f"{k} {v}" for k, v in endings.most_common()))
    print(f"   {a} slowest move (referee's clock): {slowest:.3f} s = {slowest / limit:.0%} of the limit; "
          f"games with a move over 85%: {near_limit}")
    print("=" * 72)


def main():
    ap = argparse.ArgumentParser(description="Parallel match between two bots, with a confidence interval.")
    ap.add_argument("--a", default="my_bot", help="the bot under test (default: my_bot)")
    ap.add_argument("--b", help="opponent: random, greedy, level1, level2, stockfish-skill0, "
                                "stockfish1320/1500/2100/2800, or a folder/.py file")
    ap.add_argument("--games", type=int, default=100, help="number of games, rounded up to even (default 100)")
    ap.add_argument("--time", type=float, default=config.TIME_PER_MOVE["round1"],
                    help="seconds per move (default 0.25 = Round 1)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2),
                    help="games at once (default: half your logical CPUs)")
    ap.add_argument("--seed", type=int, help="seed for the positions (default: random, printed)")
    ap.add_argument("--variant", default="standard", help="rule variant from core/variants.py")
    ap.add_argument("--max-plies", type=int, default=config.MAX_PLIES)
    ap.add_argument("--log", help="JSONL file to append to (default: runs/<a>-vs-<b>-<time>.jsonl)")
    ap.add_argument("--pgn", help="also write every game to this PGN file")
    ap.add_argument("--report", nargs="+", metavar="LOG", help="play nothing: pool these logs and report")
    args = ap.parse_args()

    if args.report:
        report(read_logs(args.report))
        return
    if not args.b:
        ap.error("--b is required (the opponent)")
    variants.find(args.variant)                      # fail fast on an unknown variant

    a_path, b_path = resolve_bot(args.a), resolve_bot(args.b)
    a_name, b_name = label_for(args.a, a_path), label_for(args.b, b_path)
    if a_name == b_name:
        a_name, b_name = a_name + " (A)", b_name + " (B)"
    games = args.games + (args.games % 2)
    seed = args.seed if args.seed is not None else random.randrange(10**6)
    positions = pick_positions(games // 2, seed)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log_path = Path(args.log) if args.log else KIT / "runs" / f"{a_name}-vs-{b_name}-{stamp}.jsonl".replace(" ", "")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    pgn_file = open(args.pgn, "a", encoding="utf-8") if args.pgn else None

    jobs = [{"game": g + 1, "position": positions[g // 2], "a_white": g % 2 == 0,
             "a": a_name, "b": b_name, "a_path": str(a_path), "b_path": str(b_path),
             "time": args.time, "variant": args.variant, "max_plies": args.max_plies, "seed": seed}
            for g in range(games)]
    print(f"{a_name} vs {b_name}: {games} games at {args.time} s/move ({args.variant}), seed {seed}, "
          f"{args.workers} at a time\nlog: {log_path}\n")

    done, points = 0, 0.0
    executor = ProcessPoolExecutor(max_workers=args.workers)
    try:
        futures = [executor.submit(play_one, job) for job in jobs]
        with open(log_path, "a", encoding="utf-8") as log:
            for fut in as_completed(futures):
                g = fut.result()
                pgn = g.pop("pgn")
                log.write(json.dumps(g) + "\n")
                log.flush()
                if pgn_file:
                    pgn_file.write(pgn + "\n\n")
                    pgn_file.flush()
                done += 1
                points += g["a_score"]
                mark = {1.0: "+", 0.5: "=", 0.0: "-"}[g["a_score"]]
                side = "White" if g["a_white"] else "Black"
                print(f"game {done:>4}/{games}  {mark}  {g['reason']:<26} pos {g['position']:>3}, "
                      f"{a_name} {side:<5}  running {points / done:.1%}", flush=True)
    except KeyboardInterrupt:
        print("\nstopped: every finished game is in the log")
        executor.shutdown(wait=False, cancel_futures=True)
    else:
        executor.shutdown()
    finally:
        if pgn_file:
            pgn_file.close()
    report(read_logs([log_path]))


if __name__ == "__main__":
    main()
