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
`nodes` = concurrency for node-limited games (all vCPUs).

--actions adds GitHub Actions runners (.github/workflows/farm-batch.yml, only while the repo is PUBLIC):
waves of up to 32 shards (sized to the free slots, p1-10), each a 4-vCPU runner on its own opening slice; a shard scales `st` by its own
bench nodes/s. The commit under test (--ref, default HEAD) must be pushed. Local tooling only: never submitted.
"""

import argparse
import datetime as dt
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

REPO = "R1shik123/YSL-TWIZZY-IITB-CHESSBOT-EDITION"
REMOTE_DIR = "/workspaces/YSL-TWIZZY-IITB-CHESSBOT-EDITION"
BOOKS = {"timed": KIT / "tools" / "books" / "chess960.epd", "nodes": KIT / "tools" / "books" / "chess960_r6.epd"}
ACCOUNT_JOBS = 40     # concurrent Actions jobs on the account (GitHub Pro, p1-10)
LANE_MAX = 32         # most shards one lane takes when the other lane is idle
OTHER_RESERVE = 4     # slots kept for each other running workflow (datagen, A3)
# the bot's arena safety margin (s), read from bot.py; ts2 scales it with each machine's st
HARD_MARGIN = float((re.search(r"^HARD_MARGIN = ([0-9.]+)", (KIT / "my_bot" / "bot.py").read_text(), re.M)
                     or re.search("(0.095)", "0.095")).group(1))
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
            if t.get("ts", 1) == 2:       # ts2: scale the safety margin with the time (62% search share)
                for opts in (a_opt, b_opt):
                    if not any(o.startswith("HARD_MARGIN=") for o in opts):
                        opts.append(f"HARD_MARGIN={round(HARD_MARGIN * st_w / st, 4)}")
        elif t.get("budgets"):
            na, nb = t["budgets"]
            args += ["--nodes", str(max(na, nb)), "--budgets", f"{na}:{nb}"]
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

    def gh(self, *args, check=False):
        return subprocess.run(["gh", *args], capture_output=True, text=True, check=check)

    def nps_ref(self):
        t = self.s["test"]
        if t.get("nps_ref"):
            return t["nps_ref"]
        if "mac" in self.s["nps"]:
            return self.s["nps"]["mac"]
        if "local-ref" not in self.s["nps"]:      # Actions-only timed run: measure the reference here
            out = subprocess.run([sys.executable, "tools/bench.py", "--quiet", "--depth", "4"], cwd=KIT,
                                 capture_output=True, text=True).stdout
            self.s["nps"]["local-ref"] = int(NPS.search(out).group(2))
            if self.s["nps"]["local-ref"] < 15000:   # a busy machine would make every timed game far too short
                sys.exit(f"reference {self.s['nps']['local-ref']} nodes/s: this machine is busy; pass --nps-ref")
        return self.s["nps"]["local-ref"]

    def free_slots(self, own):
        """p1-10: shards for the next wave. Other running workflows (datagen, A3) keep OTHER_RESERVE
        each; farm waves not dispatched by this test belong to the other lane. Both lanes testing
        split the rest evenly; an idle other lane leaves this one up to LANE_MAX."""
        reserved = other = 0
        for status in ("in_progress", "queued"):
            lst = self.gh("run", "list", "-R", REPO, "--status", status, "--limit", "50",
                          "--json", "databaseId,workflowName")
            for run in json.loads(lst.stdout or "[]"):
                if run["databaseId"] in own:
                    continue
                if run["workflowName"] != "farm-batch":
                    reserved += OTHER_RESERVE
                    continue
                jobs = self.gh("api", f"repos/{REPO}/actions/runs/{run['databaseId']}/jobs?per_page=100", "--jq",
                               '[.jobs[] | select(.status != "completed" and (.name | startswith("shard")))] | length')
                other += int((jobs.stdout or "0").strip() or 0)
        avail = ACCOUNT_JOBS - reserved
        mine = avail - other if avail - other >= avail // 2 else avail // 2
        return max(4, min(LANE_MAX, mine)), reserved, other

    def work_actions(self):
        """Dispatch waves of farm-batch.yml shards until the test is decided."""
        t, cfg = self.s["test"], self.s["actions"]
        pairs = cfg["pairs"]
        own = set()
        a_opt, b_opt = list(t["a_opt"]), list(t["b_opt"])
        if t.get("docker"):
            value, mode = str(t["st"]), "docker"   # p1-12: arena emulation in real seconds, 2 games per runner
        elif t["mode"] == "timed":
            value = f"{t['st']}@{self.nps_ref()}"
            mode = "st2" if t.get("ts", 1) == 2 else "st"
            if t.get("conc", 2) != 2:
                mode += f"x{t['conc']}"          # p1-10 C5: 3 or 4 timed games per runner
            if t["st"] < 0.2:
                for opts in (a_opt, b_opt):
                    if not any(o.startswith("HARD_MARGIN=") for o in opts):
                        opts.append("HARD_MARGIN=0.03")
        else:
            value = "{}:{}".format(*t["budgets"]) if t.get("budgets") else str(t["nodes"])
            mode = "nodes-adj" if t["adjudicate"] else "nodes"
        failures = 0
        while not self.stop.is_set():
            if cfg["shards"]:
                shards = cfg["shards"]
            else:
                shards, reserved, other = self.free_slots(own)
                print(f"[actions] {shards} shards ({ACCOUNT_JOBS} slots - {reserved} reserved for other workflows"
                      f" - {other} other-lane shards running)", flush=True)
            with self.lock:
                start = self.s["next"] % self.s["book_size"] + 1
                self.s["next"] += shards * pairs
            fields = {"ref": t["ref"], "a": t["a"], "b": t["b"], "a_opts": " ".join(a_opt),
                      "b_opts": " ".join(b_opt), "mode": mode, "value": value, "pairs": pairs,
                      "shards": shards, "start": f"{ {'tune': 't', 'holdout': 'h'}.get(t.get('starts'), '')}{start}"}
            t0 = time.time()
            argv = ["workflow", "run", "farm-batch.yml", "-R", REPO, "--ref", "main"]
            for k, v in fields.items():
                argv += ["-f", f"{k}={v}"]
            r = self.gh(*argv)
            run_id = None
            if r.returncode == 0:
                # the run name carries engine B and both option sets, so tests started together don't swap runs
                title = " ".join(f"farm {fields['start']} {t['ref']} {t['b']} [{fields['a_opts']}] [{fields['b_opts']}]".split())
                for _ in range(30):                       # the run shows up within seconds
                    if self.stop.wait(6):
                        break
                    lst = self.gh("run", "list", "-R", REPO, "--workflow", "farm-batch.yml", "--limit", "20",
                                  "--json", "databaseId,displayTitle,createdAt")
                    for run in json.loads(lst.stdout or "[]"):
                        created = dt.datetime.fromisoformat(run["createdAt"].replace("Z", "+00:00")).timestamp()
                        if " ".join(run["displayTitle"].split()) == title and created >= t0 - 30:   # not an older run's twin
                            run_id = run["databaseId"]
                            break
                    if run_id:
                        break
            if not run_id:
                failures += 1
                print(f"[actions] dispatch at {start} failed ({failures}): {(r.stderr or r.stdout).strip()[-300:]}",
                      flush=True)
                if failures >= 3:
                    print("[actions] dropped after 3 failed waves", flush=True)
                    return
                continue
            own.add(run_id)
            with self.lock:
                self.s["actions"]["running"] = run_id
                self.save()
            print(f"[actions] wave {run_id}: {shards} shards x {pairs} pairs from opening {start}", flush=True)
            while True:                                   # poll every 60 s; cancel if decided meanwhile
                if self.stop.wait(60):
                    self.gh("run", "cancel", str(run_id), "-R", REPO)
                    print(f"[actions] wave {run_id} cancelled (test decided)", flush=True)
                    return
                v = self.gh("run", "view", str(run_id), "-R", REPO, "--json", "status,conclusion")
                try:
                    if json.loads(v.stdout)["status"] == "completed":
                        break
                except (json.JSONDecodeError, KeyError):
                    pass
            dest = KIT / "runs" / "farm" / t["name"] / str(run_id)
            self.gh("run", "download", str(run_id), "-R", REPO, "-D", str(dest),
                    *([] if t.get("save_pgn") else ["-p", "results-*"]))
            results = [json.loads(p.read_text()) for p in dest.glob("results-*/results.json")]
            good = [res for res in results if res.get("ptnml") and res.get("games")]
            failures = 0 if good else failures + 1
            with self.lock:
                for res in good:
                    self.s["counts"] = [x + y for x, y in zip(self.s["counts"], res["ptnml"])]
                    games, wins, losses, draws = res["games"]
                    self.s["wdl"] = [self.s["wdl"][0] + wins, self.s["wdl"][1] + losses, self.s["wdl"][2] + draws]
                    pw = self.s["workers"].setdefault("actions", {"games": 0, "batches": 0, "timeouts": 0})
                    pw["games"] += games
                    pw["batches"] += 1
                    pw["timeouts"] += sum(res.get("timeouts", {}).values())
                    cfg.setdefault("shards_seen", []).append(
                        {"cpu": res.get("cpu"), "nps": res.get("nps"), "slowest": res.get("slowest_move"),
                         "mem": res.get("mem_peak")})
                cfg["running"] = None
                cfg["waves"] = cfg.get("waves", 0) + 1
                cfg["wave_minutes"] = round((time.time() - t0) / 60, 1)
                self.decide()
                self.save()
                print(f"[actions] wave {run_id}: {len(good)}/{len(results)} shards ok in "
                      f"{cfg['wave_minutes']} min | {self.line()}", flush=True)
            if failures >= 3:
                print("[actions] dropped after 3 empty waves", flush=True)
                return

    def go(self):
        threads = [threading.Thread(target=self.work, args=(w,), daemon=True) for w in self.workers]
        if self.s.get("actions"):
            threads.append(threading.Thread(target=self.work_actions, daemon=True))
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
              f"{'st ' + str(t['st']) + ' ts' + str(t.get('ts', 1)) if t['mode'] == 'timed' else 'nodes ' + str(t.get('budgets') or t['nodes'])}")
        print(self.line())
        print("per worker: " + ", ".join(f"{k} {v['games']} games ({v['timeouts']} time losses)"
                                         for k, v in self.s["workers"].items()))
        if self.s["nps"]:
            print("nodes/s: " + ", ".join(f"{k} {v}" for k, v in self.s["nps"].items()))
        seen = (self.s.get("actions") or {}).get("shards_seen") or []
        if seen:
            nps = sorted(x["nps"] for x in seen if x.get("nps"))
            print(f"actions: {len(seen)} shards, nodes/s {nps[0]}-{nps[-1]}, slowest move "
                  f"{max(x.get('slowest') or 0 for x in seen):.3f} s, CPUs {sorted(set(x['cpu'] for x in seen))}")
            mem = [x["mem"] for x in seen if x.get("mem")]
            if mem:
                print(f"docker: peak memory per game {max(mem) / 2 ** 20:.0f} MB (worst shard), limit 256 MB")
        el = time.time() - self.s["started"]
        g = sum(self.s["counts"]) * 2
        print(f"result: {self.s.get('result') or 'undecided'}   {g} games in {el / 60:.1f} min "
              f"({g / max(el, 1) * 3600:.0f} games/h)")


def load_workers(path, only, actions=False):
    specs = json.loads(Path(path).read_text()) if Path(path).is_file() else []
    if only is not None:
        keep = set(filter(None, only.split(",")))
        specs = [s for s in specs if s["name"] in keep]
    if not specs and not actions:
        sys.exit("no workers selected")
    return [Worker(s) for s in specs]


def check_actions(ref):
    """Actions runners are free only while the repo is public; the commit must be on GitHub."""
    vis = subprocess.run(["gh", "repo", "view", REPO, "--json", "visibility", "--jq", ".visibility"],
                         capture_output=True, text=True).stdout.strip()
    if vis != "PUBLIC":
        sys.exit(f"--actions refused: the repo is {vis or 'unknown'}, not PUBLIC (private repos spend the "
                 "2,000-minute quota that A2's datagen needs)")
    r = subprocess.run(["gh", "api", f"repos/{REPO}/commits/{ref}", "--jq", ".sha"], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip().startswith(ref[:7]):
        sys.exit(f"--actions: commit {ref} is not on GitHub: push it first")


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
    r.add_argument("--nps-scale", action="store_true",
                   help="with --nodes: node budgets proportional to each engine's measured nodes/s (equal time)")
    r.add_argument("--elo0", type=float, default=0.0, help="normalized Elo bounds (default [0, 20])")
    r.add_argument("--elo1", type=float, default=20.0)
    r.add_argument("--alpha", type=float, default=0.05)
    r.add_argument("--beta", type=float, default=0.05)
    r.add_argument("--no-sprt", action="store_true", help="fixed length: play --max-games games")
    r.add_argument("--max-games", type=int, default=20000)
    r.add_argument("--batch-pairs", type=int, default=0, help="pairs per batch (default 2 x concurrency)")
    r.add_argument("--adjudicate", action="store_true")
    r.add_argument("--ts", type=int, choices=(1, 2), default=2,
                   help="timed protocol: 1 = fixed 0.095 s margin; 2 (p1-07 D1-040) = margin scaled with the "
                        "machine's st, so every machine searches the arena's 62%% of the move")
    r.add_argument("--save-pgn", action="store_true",
                   help="keep the games: Actions PGNs go to runs/farm/NAME/RUN/pgn-K/ (for tools/analyze_games.py)")
    r.add_argument("--book", help="override the opening book")
    r.add_argument("--nps-ref", type=int, help="reference nodes/s for time scaling (default: the 'mac' worker)")
    r.add_argument("--ref", help="commit the remote workers check out (default: local HEAD; must be pushed)")
    r.add_argument("--workers", default=str(HERE / "workers.json"))
    r.add_argument("--only", help="comma-separated worker names (--only '' with --actions: Actions only)")
    r.add_argument("--actions", action="store_true", help="also use GitHub Actions runners (public repo only)")
    r.add_argument("--actions-shards", type=int, default=0,
                   help="runners per wave (1-32); default 0 = sized to the free slots before every wave (p1-10)")
    r.add_argument("--starts", choices=("all", "tune", "holdout"), default="all",
                   help="D1-061: tune = starts_tune.txt (SPSA, datagen), holdout = starts_holdout.txt "
                        "(confirmations, ladder); all = the whole 960 book")
    r.add_argument("--docker", action="store_true",
                   help="arena emulation on Actions (p1-12): each bot in its own container per game, 1 CPU, 256 MB, "
                        "real --st seconds (no nps scaling), 2 games per runner; needs --actions --only ''")
    r.add_argument("--actions-conc", type=int, choices=(2, 3, 4), default=2,
                   help="timed games at once per Actions runner (p1-10 C5 calibration; ts2 only)")
    r.add_argument("--actions-pairs", type=int, default=0,
                   help="pairs per shard (default: about 20 minutes of games)")
    s = sub.add_parser("resume")
    s.add_argument("state")
    s.add_argument("--workers", default=str(HERE / "workers.json"))
    s.add_argument("--only")
    s = sub.add_parser("status")
    s.add_argument("state")
    args = ap.parse_args()

    if args.cmd == "run":
        # always a full SHA: actions/checkout can't fetch an abbreviated one
        ref = subprocess.run(["git", "rev-parse", "--verify", (args.ref or "HEAD") + "^{commit}"], cwd=KIT,
                             capture_output=True, text=True).stdout.strip()
        if not ref:
            sys.exit(f"unknown ref {args.ref}")
        mode = "timed" if args.st else "nodes"
        book = Path(args.book) if args.book else BOOKS[mode]
        if args.starts != "all":                   # D1-061 seeded split: tuning vs confirmations/ladder
            if mode != "timed" or args.book:
                sys.exit("--starts tune|holdout is for timed runs on the default book")
            book = KIT / "tools" / "books" / f"chess960_{args.starts}.epd"
        budgets = None
        if args.nps_scale:
            if not args.nodes:
                sys.exit("--nps-scale needs --nodes")
            sys.path.insert(0, str(KIT / "tools"))
            from sprt import nps_budgets
            budgets = list(nps_budgets(args.a, args.a_opt, args.b, args.b_opt, args.nodes))
        actions = None
        if args.docker and not args.actions:
            sys.exit("--docker runs on Actions runners only: add --actions --only ''")
        if args.actions:
            check_actions(ref)
            if args.book:
                sys.exit("--actions plays the repo's default books: drop --book")
            # ~20 min per shard: about 130 plies a game, 2 timed games or 4 node-limited games at once
            per_game = 130 * (args.st * 1.15 + 0.01) if args.st else 130 * args.nodes / 45000
            pairs = args.actions_pairs or max(4, int(20 * 60 * (2 if args.st else 4) / per_game / 2))
            if args.docker and (not args.st or args.only != ""):
                sys.exit("--docker needs --st and --only '' (Actions runners only)")
            if args.actions_conc != 2 and not (args.st and args.ts == 2):
                sys.exit("--actions-conc needs --st and --ts 2")
            actions = {"shards": max(0, min(LANE_MAX, args.actions_shards)), "pairs": pairs}
        state = {"test": {"name": args.name, "a": args.a, "b": args.b, "a_opt": args.a_opt, "b_opt": args.b_opt,
                          "mode": mode, "st": args.st, "nodes": args.nodes, "elo0": args.elo0, "elo1": args.elo1,
                          "alpha": args.alpha, "beta": args.beta, "sprt": not args.no_sprt,
                          "max_games": args.max_games, "batch_pairs": args.batch_pairs,
                          "adjudicate": args.adjudicate, "save_pgn": args.save_pgn, "ts": args.ts, "conc": args.actions_conc, "docker": args.docker, "starts": args.starts,
                          "book": args.book or (str(book) if args.starts != "all" else None), "nps_ref": args.nps_ref, "ref": ref,
                          "budgets": budgets},
                 "book_size": sum(1 for line in book.open() if line.strip()),
                 "next": 0, "counts": [0] * 5, "wdl": [0, 0, 0], "workers": {}, "nps": {},
                 "started": time.time(), "result": None, "actions": actions}
        path = KIT / "runs" / f"farm-{args.name}.json"
        path.parent.mkdir(exist_ok=True)
        if path.exists():
            sys.exit(f"{path} exists: use `farm.py resume {path}` or another --name")
        Farm(path, state, load_workers(args.workers, args.only, bool(actions))).go()
    elif args.cmd == "resume":
        state = json.loads(Path(args.state).read_text())
        state["result"] = None
        if state.get("actions"):
            check_actions(state["test"]["ref"])
            if state["actions"].get("running"):       # a wave in flight when we died: its counts are lost
                subprocess.run(["gh", "run", "cancel", str(state["actions"]["running"]), "-R", REPO],
                               capture_output=True)
                state["actions"]["running"] = None
        farm = Farm(args.state, state, load_workers(args.workers, args.only, bool(state.get("actions"))))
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
