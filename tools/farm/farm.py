#!/usr/bin/env python3
"""Distributed pentanomial SPRT over several machines (docs/specs/p1-04-test-farm.md, T3).

    python tools/farm/farm.py run --name nmp --a my_bot --b my_bot --a-opt USE_NMP=1 --b-opt USE_NMP=0 \
        --st 0.1 --elo1 20                        # timed screen on every worker in tools/farm/workers.json
    python tools/farm/farm.py run --name pvs ... --nodes 10000 --only mac,cs1
    python tools/farm/farm.py resume runs/farm-nmp.json     # after a crash or Ctrl-C: counts are kept
    python tools/farm/farm.py status runs/farm-nmp.json

How it works. Every worker (the Mac, a Codespace, an SSH VM) plays fastchess batches back to back through
tools/sprt.py --no-sprt (same adapter, time margin and 200-ply cap as a local run). A global counter gives
each batch its own DISJOINT slice of the opening book (`--start K`, sequential), so no opening is played
twice anywhere (node-limited games are deterministic). The coordinator sums the pentanomial pair counts
of all batches and computes fishtest's normalized-Elo LLR (tools/farm/LLRcalc.py, vendored, MIT); it
stops every worker as soon as a bound is crossed. State is saved after every batch (resumable).

Timed tests on different CPUs: each worker measures bench nodes/s once (cached in the state file) and
plays st x (nps_ref / its nps), so every machine gives the bots the same node budget per move as the
reference machine. Below 0.2 s both engines get HARD_MARGIN=0.03 (0.095 s would leave nothing at 0.1 s).

Workers file (JSON list): {"name": "mac", "kind": "local", "timed": 3, "nodes": 8},
{"name": "cs1", "kind": "codespace", "codespace": "<name>", "timed": 1, "nodes": 4},
{"name": "vm1", "kind": "ssh", "host": "user@ip", "dir": "~/YSL-TWIZZY-IITB-CHESSBOT-EDITION",
"timed": 7, "nodes": 16}. `timed` = concurrency for timed games (physical cores - 1),
`nodes` = concurrency for node-limited games (all vCPUs). Local tooling only: never submitted.
"""

import argparse
import json
import math
import os
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import LLRcalc  # noqa: E402  (vendored fishtest reference; imports scipy)

REMOTE_DIR = "/workspaces/YSL-TWIZZY-IITB-CHESSBOT-EDITION"
BOOKS = {"timed": KIT / "tools" / "books" / "chess960.epd", "nodes": KIT / "tools" / "books" / "chess960_r6.epd"}
PTNML = re.compile(r"Ptnml\(0-2\): \[(\d+), (\d+), (\d+), (\d+), (\d+)\]")
GAMES = re.compile(r"Games: (\d+), Wins: (\d+), Losses: (\d+), Draws: (\d+)")
TIMEOUTS = re.compile(r"Player: (\S+)\s+Timeouts: (\d+)")
NPS = re.compile(r"bench: (\d+) nodes, (\d+) nodes/s")


# ---------------------------------------------------------------- statistics

def summary(counts, elo0, elo1):
    """Pentanomial counts [LL, LD, DD/WL, WD, WW] of engine A -> dict of the usual numbers."""
    pairs = sum(counts)
    out = {"pairs": pairs, "games": 2 * pairs, "llr": 0.0, "elo": 0.0, "elo95": float("inf"),
           "nelo": 0.0, "nelo95": float("inf")}
    if pairs < 2:
        return out
    scores = (0.0, 0.25, 0.5, 0.75, 1.0)
    mu = sum(s * c for s, c in zip(scores, counts)) / pairs
    var = sum(c * (s - mu) ** 2 for s, c in zip(scores, counts)) / pairs
    se = math.sqrt(var / pairs)

    def elo(p):
        p = min(max(p, 1e-6), 1 - 1e-6)
        return -400 * math.log10(1 / p - 1)

    out["elo"] = elo(mu)
    out["elo95"] = (elo(mu + 1.96 * se) - elo(mu - 1.96 * se)) / 2
    if var > 0:
        nt = (mu - 0.5) / math.sqrt(2 * var)
        out["nelo"] = nt * LLRcalc.nelo_divided_by_nt
        out["nelo95"] = 1.96 * LLRcalc.nelo_divided_by_nt / math.sqrt(2 * pairs)
        try:
            out["llr"] = LLRcalc.LLR_normalized(elo0, elo1, list(counts))
        except (AssertionError, ValueError, ZeroDivisionError):
            out["llr"] = 0.0
    return out


def bounds(alpha, beta):
    return math.log(beta / (1 - alpha)), math.log((1 - beta) / alpha)


# ---------------------------------------------------------------- workers

class Worker:
    def __init__(self, spec):
        self.spec = spec
        self.name = spec["name"]
        self.kind = spec["kind"]
        self.proc = None

    def shell(self, line, ref=None):
        """argv that runs one shell line in this worker's checkout (after syncing to `ref`)."""
        if self.kind == "local":
            return ["bash", "-c", f"cd {shlex.quote(str(KIT))} && {line}"]
        sync = f"git fetch -q origin && git checkout -q --detach {ref} && " if ref else ""
        if self.kind == "codespace":
            return ["gh", "codespace", "ssh", "-c", self.spec["codespace"], "--",
                    f"cd {REMOTE_DIR} && {sync}{line}"]
        return ["ssh", self.spec["host"], f"cd {self.spec.get('dir', '~/YSL-TWIZZY-IITB-CHESSBOT-EDITION')} && {sync}{line}"]

    def run(self, line, ref=None, timeout=None):
        """Run a line, keeping the process so stop() can kill it. Returns its output."""
        self.proc = subprocess.Popen(self.shell(line, ref), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, start_new_session=True)
        try:
            out, _ = self.proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.kill()
            out = ""
        self.proc = None
        return out or ""

    def kill(self):
        proc = self.proc
        if proc and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        if self.kind != "local":      # the remote fastchess may outlive the ssh session: kill it there too
            subprocess.run(self.shell("pkill -f tools/bin/fastchess; pkill -f tools/uci_bot.py; true"),
                           capture_output=True, timeout=60)


def python_cmd(worker):
    return worker.spec.get("python", "python" if worker.kind != "local" else sys.executable)


# ---------------------------------------------------------------- the run

class Farm:
    def __init__(self, state_path, state, workers):
        self.path = Path(state_path)
        self.s = state
        self.workers = workers
        self.lock = threading.Lock()
        self.stop = threading.Event()
        t = state["test"]
        self.lo, self.hi = bounds(t["alpha"], t["beta"])

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.s, indent=1))
        tmp.replace(self.path)

    def line(self):
        t, s = self.s["test"], summary(self.s["counts"], self.s["test"]["elo0"], self.s["test"]["elo1"])
        w, l, d = self.s["wdl"]
        return (f"games {s['games']} (+{w} ={d} -{l}) ptnml {self.s['counts']} "
                f"Elo {s['elo']:+.1f} +/- {s['elo95']:.1f}  nElo {s['nelo']:+.1f} +/- {s['nelo95']:.1f}  "
                f"LLR {s['llr']:.2f} ({self.lo:.2f}, {self.hi:.2f}) [{t['elo0']}, {t['elo1']}]")

    def decide(self):
        s = summary(self.s["counts"], self.s["test"]["elo0"], self.s["test"]["elo1"])
        if self.s["test"]["sprt"]:
            if s["llr"] >= self.hi:
                self.s["result"] = "H1"
            elif s["llr"] <= self.lo:
                self.s["result"] = "H0"
        if not self.s.get("result") and s["games"] >= self.s["test"]["max_games"]:
            self.s["result"] = "max games"
        if self.s.get("result"):
            self.stop.set()

    def prepare(self, w):
        """Bring a remote checkout to the tested commit; measure nodes/s once for timed tests."""
        t = self.s["test"]
        if w.kind != "local" and t.get("ref"):
            out = w.run(f"git rev-parse HEAD", ref=t["ref"], timeout=300)
            if t["ref"] not in out:
                raise RuntimeError(f"could not check out {t['ref']}: {out.strip()[-200:]}")
        if t["mode"] == "timed" and w.name not in self.s["nps"]:
            out = w.run(f"{shlex.quote(python_cmd(w))} tools/bench.py --quiet --depth 4", timeout=900)
            m = NPS.search(out)
            if not m:
                raise RuntimeError(f"bench failed: {out.strip()[-200:]}")
            with self.lock:
                self.s["nps"][w.name] = int(m.group(2))
                self.save()

    def batch_cmd(self, w, start, pairs):
        t = self.s["test"]
        conc = w.spec["timed" if t["mode"] == "timed" else "nodes"]
        args = [python_cmd(w), "tools/sprt.py", "--a", t["a"], "--b", t["b"], "--no-sprt",
                "--games", str(2 * pairs), "--concurrency", str(conc), "--start", str(start), "--seed", "1"]
        a_opt, b_opt = list(t["a_opt"]), list(t["b_opt"])
        if t["mode"] == "timed":
            st = t["st"]
            nps_ref = t.get("nps_ref") or self.s["nps"].get("mac") or self.s["nps"][w.name]
            st_w = round(st * nps_ref / self.s["nps"][w.name], 4)
            args += ["--st", str(st_w)]
            if st < 0.2:
                for opts in (a_opt, b_opt):
                    if not any(o.startswith("HARD_MARGIN=") for o in opts):
                        opts.append("HARD_MARGIN=0.03")
        else:
            args += ["--nodes", str(t["nodes"])]
        if t["adjudicate"]:
            args.append("--adjudicate")
        if t.get("book"):
            args += ["--book", t["book"]]
        for o in a_opt:
            args += ["--a-opt", o]
        for o in b_opt:
            args += ["--b-opt", o]
        return " ".join(shlex.quote(x) for x in args)

    def work(self, w):
        t = self.s["test"]
        try:
            self.prepare(w)
        except Exception as exc:          # a worker that can't start just sits out
            print(f"[{w.name}] not used: {exc}", flush=True)
            return
        conc = w.spec["timed" if t["mode"] == "timed" else "nodes"]
        pairs = t["batch_pairs"] or 2 * conc
        failures = 0
        while not self.stop.is_set():
            with self.lock:
                start = self.s["next"] % self.s["book_size"] + 1
                self.s["next"] += pairs
            out = w.run(self.batch_cmd(w, start, pairs), ref=None)
            if self.stop.is_set():
                break
            m = PTNML.findall(out)
            g = GAMES.findall(out)
            if not m or not g:
                failures += 1
                print(f"[{w.name}] batch at {start} failed ({failures}): {out.strip()[-300:]}", flush=True)
                if failures >= 3:
                    print(f"[{w.name}] dropped after 3 failed batches", flush=True)
                    return
                continue
            failures = 0
            counts = [int(x) for x in m[-1]]
            games, wins, losses, draws = (int(x) for x in g[-1])
            touts = {name: int(n) for name, n in TIMEOUTS.findall(out)}
            with self.lock:
                self.s["counts"] = [x + y for x, y in zip(self.s["counts"], counts)]
                self.s["wdl"] = [self.s["wdl"][0] + wins, self.s["wdl"][1] + losses, self.s["wdl"][2] + draws]
                pw = self.s["workers"].setdefault(w.name, {"games": 0, "batches": 0, "timeouts": 0})
                pw["games"] += games
                pw["batches"] += 1
                pw["timeouts"] += sum(touts.values())
                self.decide()
                self.save()
                print(f"[{w.name}] +{games} games (start {start}) | {self.line()}", flush=True)

    def go(self):
        threads = [threading.Thread(target=self.work, args=(w,), daemon=True) for w in self.workers]
        for th in threads:
            th.start()
        try:
            while any(th.is_alive() for th in threads):
                if self.stop.wait(2):
                    break
        except KeyboardInterrupt:
            print("interrupted: state saved, resume with `farm.py resume`", flush=True)
            self.stop.set()
        for w in self.workers:            # cancel batches still running anywhere
            w.kill()
        for th in threads:
            th.join(timeout=30)
        self.report()

    def report(self):
        t = self.s["test"]
        print("=" * 72)
        print(f"{t['name']}: {t['a']} {t['a_opt']} vs {t['b']} {t['b_opt']}, "
              f"{'st ' + str(t['st']) if t['mode'] == 'timed' else 'nodes ' + str(t['nodes'])}")
        print(self.line())
        print("per worker: " + ", ".join(f"{k} {v['games']} games ({v['timeouts']} time losses)"
                                         for k, v in self.s["workers"].items()))
        if self.s["nps"]:
            print("nodes/s: " + ", ".join(f"{k} {v}" for k, v in self.s["nps"].items()))
        el = time.time() - self.s["started"]
        g = sum(self.s["counts"]) * 2
        print(f"result: {self.s.get('result') or 'undecided'}   {g} games in {el / 60:.1f} min "
              f"({g / max(el, 1) * 3600:.0f} games/h)")


def load_workers(path, only):
    specs = json.loads(Path(path).read_text())
    if only:
        keep = set(only.split(","))
        specs = [s for s in specs if s["name"] in keep]
    if not specs:
        sys.exit("no workers selected")
    return [Worker(s) for s in specs]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--name", required=True, help="test name: state goes to runs/farm-NAME.json")
    r.add_argument("--a", default="my_bot")
    r.add_argument("--b", required=True)
    r.add_argument("--a-opt", action="append", default=[])
    r.add_argument("--b-opt", action="append", default=[])
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--st", type=float, help="seconds per move on the reference machine")
    g.add_argument("--nodes", type=int)
    r.add_argument("--elo0", type=float, default=0.0, help="normalized Elo bounds (default [0, 20])")
    r.add_argument("--elo1", type=float, default=20.0)
    r.add_argument("--alpha", type=float, default=0.05)
    r.add_argument("--beta", type=float, default=0.05)
    r.add_argument("--no-sprt", action="store_true", help="fixed length: play --max-games games")
    r.add_argument("--max-games", type=int, default=20000)
    r.add_argument("--batch-pairs", type=int, default=0, help="pairs per batch (default 2 x concurrency)")
    r.add_argument("--adjudicate", action="store_true")
    r.add_argument("--book", help="override the opening book")
    r.add_argument("--nps-ref", type=int, help="reference nodes/s for time scaling (default: the 'mac' worker)")
    r.add_argument("--ref", help="commit the remote workers check out (default: local HEAD; must be pushed)")
    r.add_argument("--workers", default=str(HERE / "workers.json"))
    r.add_argument("--only", help="comma-separated worker names")
    s = sub.add_parser("resume")
    s.add_argument("state")
    s.add_argument("--workers", default=str(HERE / "workers.json"))
    s.add_argument("--only")
    s = sub.add_parser("status")
    s.add_argument("state")
    args = ap.parse_args()

    if args.cmd == "run":
        ref = args.ref or subprocess.run(["git", "rev-parse", "HEAD"], cwd=KIT, capture_output=True,
                                         text=True).stdout.strip()
        mode = "timed" if args.st else "nodes"
        book = Path(args.book) if args.book else BOOKS[mode]
        state = {"test": {"name": args.name, "a": args.a, "b": args.b, "a_opt": args.a_opt, "b_opt": args.b_opt,
                          "mode": mode, "st": args.st, "nodes": args.nodes, "elo0": args.elo0, "elo1": args.elo1,
                          "alpha": args.alpha, "beta": args.beta, "sprt": not args.no_sprt,
                          "max_games": args.max_games, "batch_pairs": args.batch_pairs,
                          "adjudicate": args.adjudicate, "book": args.book, "nps_ref": args.nps_ref, "ref": ref},
                 "book_size": sum(1 for line in book.open() if line.strip()),
                 "next": 0, "counts": [0] * 5, "wdl": [0, 0, 0], "workers": {}, "nps": {},
                 "started": time.time(), "result": None}
        path = KIT / "runs" / f"farm-{args.name}.json"
        path.parent.mkdir(exist_ok=True)
        if path.exists():
            sys.exit(f"{path} exists: use `farm.py resume {path}` or another --name")
        Farm(path, state, load_workers(args.workers, args.only)).go()
    elif args.cmd == "resume":
        state = json.loads(Path(args.state).read_text())
        state["result"] = None
        farm = Farm(args.state, state, load_workers(args.workers, args.only))
        farm.decide()
        if farm.s.get("result"):
            farm.report()
            return
        print(f"resuming: {farm.line()}", flush=True)
        farm.go()
    else:
        state = json.loads(Path(args.state).read_text())
        Farm(args.state, state, []).report()


if __name__ == "__main__":
    main()
