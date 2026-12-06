#!/usr/bin/env python3
"""
Overnight farm driver (A1, docs/NIGHT_PLAN_7DEC.md). Keeps EVERY lane busy until a wall-clock deadline.

  python3 tools/night.py --config tools/night/night-7dec.json --dry-run      # simulate 10 h in ~15 s
  python3 tools/night.py --config tools/night/night-7dec.json --minutes 15   # real smoke test, stops itself
  tools/night.sh tools/night/night-7dec.json                                 # THE run (caffeinate + watchdog)
  touch runs/night/STOP                                                      # graceful early stop + report

Why this exists: a fixed queue "finishes early" (SPRTs stop as soon as they decide, SPSA runs end, the agent's
session ends, the Mac sleeps) and the farm idles for the rest of the night. Here each lane runs its queued
steps in order, then cycles EVERGREEN steps (chunked, always useful) until --until, so nothing ever idles.
Steps are the existing tools as subprocesses (farm.py / spsa.py / clop.py / sf_label.py / tune.py); each is
resumable from its own state file, and this driver's own state (runs/night/state.json) survives restarts.

Lanes: T = decisions (SPRTs; triggers from other lanes jump the queue and pre-empt evergreen work),
S = SPSA, V = Docker timing + ladder, D = data on the Mac (archive sweep -> Stockfish labels -> Texel).
Automatic decisions never touch main: an SPRT H1 adds its options to state["accepted"], and later tests
run on top of them (--a-opt/--b-opt). B1 merges the accepted values in the morning (see the report).
"""

import argparse
import copy
import glob
import json
import os
import random
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
NIGHT = KIT / "runs" / "night"
LOCK = threading.RLock()
EST = {"sprt": 120, "games": 45, "spsa": 240, "clop": 15, "cmd": 90, "internal": 20}   # dry-run minutes


class Clock:
    """Real time, or simulated time for --dry-run (speed x)."""

    def __init__(self, speed=1.0):
        self.speed, self.t0, self.real0 = speed, datetime.now(timezone.utc), time.time()

    def now(self):
        return self.t0 + timedelta(seconds=(time.time() - self.real0) * self.speed)

    def sleep(self, seconds):
        time.sleep(seconds / self.speed)


class Night:
    def __init__(self, cfg, args):
        self.cfg, self.args = cfg, args
        self.dry = args.dry_run
        self.clock = Clock(3600.0 / 1.5 if self.dry else 1.0)        # dry run: 1 h of night = 1.5 s
        self.rng = random.Random(7)
        NIGHT.mkdir(parents=True, exist_ok=True)
        (NIGHT / "logs").mkdir(exist_ok=True)
        self.state_path = NIGHT / ("dry-state.json" if self.dry else "state.json")
        self.state = self.load_state()
        for ls in self.state["lanes"].values():          # a step that was running when we stopped: resume it first
            if ls.get("current"):
                ls["queue"].insert(0, ls["current"])
                ls["current"] = None
        until = self.state.get("until")
        if args.minutes:
            until = (self.clock.now() + timedelta(minutes=args.minutes)).isoformat()
        elif self.dry or not until:
            until = (self.clock.now() + timedelta(hours=cfg.get("hours", 10))).isoformat() if self.dry \
                else cfg["until"]
        self.state["until"] = until
        self.until = datetime.fromisoformat(until)
        self.stop_launch = self.until - timedelta(minutes=cfg.get("stop_launch_min", 20))
        self.stopping = threading.Event()
        self.procs = {}                       # lane -> Popen
        self.preempt = {lane: threading.Event() for lane in cfg["lanes"]}
        self.nps = self.nps_ref()
        self.save()

    # ---------- state ----------
    def load_state(self):
        if self.state_path.exists() and not (self.dry or self.args.fresh):
            return json.loads(self.state_path.read_text())
        st = {"started": datetime.now(timezone.utc).isoformat(), "accepted": dict(self.cfg.get("accepted", {})),
              "results": {}, "events": [], "lanes": {}, "data": {"files": [], "sweeps": 0, "rows": 0,
                                                                "texel": "pending", "last_sweep": None}}
        for lane, spec in self.cfg["lanes"].items():
            queue = [s for s in self.cfg.get("adopt", []) if s.get("lane") == lane] + list(spec.get("steps", []))
            st["lanes"][lane] = {"queue": copy.deepcopy(queue), "priority": [], "done": [], "ever": 0,
                                 "ever_used": [], "current": None}
        return st

    def save(self):
        try:
            with LOCK:                      # lanes shared one temp file: one writer at a time
                tmp = self.state_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.state, indent=1, default=str))
                os.replace(tmp, self.state_path)
        except Exception as exc:
            print(f"state save failed: {exc!r}", file=sys.stderr, flush=True)

    def log(self, msg, lane="-"):
        line = f"{self.clock.now().astimezone().strftime('%a %H:%M:%S')} [{lane}] {msg}"
        print(line, flush=True)
        with LOCK:
            with open(NIGHT / ("dry.log" if self.dry else "night.log"), "a") as handle:
                handle.write(line + "\n")
            self.state["events"].append(line)
            self.state["events"] = self.state["events"][-400:]

    def hours_elapsed(self):
        return (self.clock.now() - datetime.fromisoformat(self.state["started"])).total_seconds() / 3600 \
            if not self.dry else (self.clock.now() - self.clock.t0).total_seconds() / 3600

    def hours_left(self):
        return (self.until - self.clock.now()).total_seconds() / 3600

    def nps_ref(self):
        if self.cfg.get("nps_ref"):
            return int(self.cfg["nps_ref"])
        for path in sorted(glob.glob(str(KIT / "runs" / "spsa-*.json")) + glob.glob(str(KIT / "runs" / "clop-*.json"))):
            try:
                value = json.loads(Path(path).read_text()).get("nps_ref")
                if value:
                    return int(value)
            except (OSError, ValueError):
                pass
        if self.dry:
            return 30000
        raise SystemExit("set nps_ref in the config (the value SPSA #1 used): a busy Mac must never be benched")

    # ---------- step building ----------
    def opts(self, step, side):
        bot = step.get(side, "my_bot")
        ours = not str(bot).startswith("stockfish")
        base = dict(self.state["accepted"]) if (step.get("with_accepted") and ours) else {}
        own = step.get(f"{side}_opts", {})
        if own == "ACCEPTED":
            own = dict(self.state["accepted"])
        return {**base, **own}

    def farm_cmd(self, step, lane):
        py, name = self.cfg.get("python", "python3"), step["name"]
        statef = KIT / "runs" / f"farm-{name}.json"
        if statef.exists():                                  # Actions only: resume would otherwise add the Mac
            return [py, "tools/farm/farm.py", "resume", str(statef), "--only", ""], statef
        cmd = [py, "tools/farm/farm.py", "run", "--name", name, "--a", step.get("a", "my_bot"),
               "--b", step.get("b", "my_bot")]
        for side in ("a", "b"):
            for key, value in self.opts(step, side).items():
                cmd += [f"--{side}-opt", f"{key}={value}"]
        cmd += ["--st", str(step.get("st", self.cfg.get("st", 0.25)))]
        if step.get("ts", 2) is not None:                   # Docker timing runs use the arena's real clock
            cmd += ["--ts", str(step.get("ts", 2))]
        cmd += ["--actions", "--only", "",
                "--actions-shards", str(step.get("shards", self.cfg["lanes"][lane].get("shards", 8))),
                "--actions-conc", str(step.get("conc", 2)), "--starts", step.get("starts", "holdout"),
                "--nps-ref", str(self.nps), "--ref", step.get("ref", self.cfg["ref"])]
        if step.get("pairs"):
            cmd += ["--actions-pairs", str(step["pairs"])]
        if step.get("save_pgn", True):
            cmd += ["--save-pgn"]
        if step.get("docker"):
            cmd += ["--docker"]
        if step["kind"] == "games":
            cmd += ["--no-sprt", "--max-games", str(step["max_games"])]
        else:
            cmd += ["--elo0", str(step.get("elo0", 0)), "--elo1", str(step.get("elo1", 10))]
        return cmd + list(step.get("extra", [])), statef

    def spsa_cmd(self, step, lane):
        py = self.cfg.get("python", "python3")
        statef = KIT / "runs" / f"spsa-{Path(step['params']).stem}.json"
        st = step.get("st", self.cfg.get("st", 0.25))     # a step may set its own time (Round 2 SPSA at 0.5 s)
        cmd = [py, "tools/spsa.py", "--params", step["params"], "--farm", "--st", str(st),
               "--iterations", str(step["iterations"]), "--farm-groups", str(step.get("groups", 8)),
               "--farm-shards", str(step.get("shards_per_group", 2)), "--farm-pairs", str(step.get("pairs", 16)),
               "--nps-ref", str(self.nps), "--ref", step.get("ref", self.cfg["ref"])]
        if step.get("save_pgn", True):
            cmd += ["--save-pgn"]
        if step.get("pool"):
            cmd += ["--pool", step["pool"], "--pool-share", str(step.get("pool_share", 0.5))]
        if statef.exists():
            cmd += ["--resume", str(statef)]
        return cmd, statef

    def clop_cmd(self, step, lane):
        py = self.cfg.get("python", "python3")
        statef = KIT / step["state"]
        cmd = [py, "tools/clop.py", "--params", step["params"], "--st", str(step.get("st", self.cfg.get("st", 0.25))),
               "--nps-ref", str(self.nps), "--save-pgn"]
        if statef.exists():
            return cmd + ["--resume", str(statef)], statef
        for opt in step.get("fixed", []):                    # a new fit: feature switch + sizes
            cmd += ["--fixed", opt]
        cmd += ["--samples", str(step.get("samples", 320))]
        for key, flag in (("groups", "--farm-groups"), ("shards_per_group", "--farm-shards"), ("pairs", "--farm-pairs")):
            if step.get(key):
                cmd += [flag, str(step[key])]
        return cmd, statef

    def fmt(self, text, step):
        acc = " ".join(f"--a-opt {k}={v}" for k, v in self.state["accepted"].items())
        return text.format(ref=self.cfg["ref"], nps=self.nps, name=step.get("name", step["id"]), accepted=acc,
                           py=self.cfg.get("python", "python3"))

    # ---------- running ----------
    def run_proc(self, lane, step, cmd, shell=False):
        """Run a subprocess in its own process group; SIGINT it on deadline, STOP or pre-emption.
        Returns (exit code, interrupted)."""
        logf = NIGHT / "logs" / f"{lane}-{step.get('name', step['id'])}.log"
        self.log(f"start {step['id']}: {cmd if shell else shlex.join(cmd)}", lane)
        if self.dry:
            minutes = step.get("est_min", EST.get(step["kind"], 60))
            end = self.clock.now() + timedelta(minutes=minutes)
            while self.clock.now() < end:
                if self.stopping.is_set() or self.preempt[lane].is_set():
                    return 130, True
                self.clock.sleep(30)
            return 0, False
        with open(logf, "a") as out:
            # SIGINT back to default in the child: started from nohup/a background shell it is inherited as
            # ignored, and then the deadline's SIGINT would never reach farm.py (state saved, wave cancelled)
            proc = subprocess.Popen(cmd, shell=shell, cwd=KIT, stdout=out, stderr=subprocess.STDOUT,
                                    start_new_session=True,
                                    preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        self.procs[lane] = proc
        interrupted, sent = False, 0.0
        while proc.poll() is None:
            if (self.stopping.is_set() or self.preempt[lane].is_set()) and not sent:
                os.killpg(proc.pid, signal.SIGINT)
                interrupted, sent = True, time.time()
                self.log(f"SIGINT {step['id']} ({'stop' if self.stopping.is_set() else 'pre-empted'})", lane)
            if sent and time.time() - sent > 240:
                os.killpg(proc.pid, signal.SIGTERM)
                sent = time.time() + 10_000
            time.sleep(5)
        self.procs.pop(lane, None)
        return proc.returncode, interrupted

    def run_step(self, lane, step):
        kind = step["kind"]
        if kind in ("sprt", "games", "spsa", "clop"):
            build = {"sprt": self.farm_cmd, "games": self.farm_cmd, "spsa": self.spsa_cmd, "clop": self.clop_cmd}[kind]
            attempt = outage = 0
            while attempt < 3:
                if kind in ("sprt", "games") and self.farm_result(step):
                    return "done"
                if kind == "clop" and self.clop_done(step):
                    return "done"
                cmd, statef = build(step, lane)
                code, interrupted = self.run_proc(lane, step, cmd)
                if self.dry:
                    return "interrupted" if interrupted else "done"
                if interrupted:
                    return "interrupted"
                if kind in ("sprt", "games") and self.farm_result(step):
                    return "done"
                if kind == "spsa" and code == 0:
                    return "done"
                if kind == "clop" and (self.clop_done(step) or code == 0):
                    return "done"
                tail = (NIGHT / "logs" / f"{lane}-{step.get('name', step['id'])}.log").read_text()[-3000:]
                if re.search(r"error connecting|connection (?:error|reset|refused|aborted)|temporary failure|"
                             r"name or service not known|timed out|50[234] ", tail, re.I) and outage < 12:
                    outage += 1                         # GitHub unreachable (6 Dec 13:50 outage): wait, keep attempts
                    wait = 900
                    self.log(f"{step['id']}: GitHub unreachable; retry in {wait}s ({outage}/12, attempts kept)", lane)
                else:
                    wait = 900 if re.search(r"rate limit|API rate|403", tail, re.I) else (60, 300, 600)[attempt]
                    attempt += 1
                    self.log(f"{step['id']} exited {code} without a result; retry {attempt}/2 in {wait}s", lane)
                if self.wait(wait):
                    return "interrupted"
            return "failed"
        if kind == "cmd":
            text = step.get("cmd", "")
            if not text or "FILL" in text:
                self.log(f"skip {step['id']}: no command configured", lane)
                return "skipped"
            code, interrupted = self.run_proc(lane, step, self.fmt(text, step), shell=True)
            return "interrupted" if interrupted else ("done" if code == 0 else "failed")
        if kind == "internal":
            return getattr(self, "int_" + step["fn"])(lane, step)
        raise ValueError(f"unknown step kind {kind}")

    def wait(self, seconds):
        end = time.time() + seconds / self.clock.speed
        while time.time() < end:
            if self.stopping.is_set():
                return True
            time.sleep(min(5, max(0.01, end - time.time())))
        return False

    def farm_result(self, step):
        if self.dry:
            return None
        statef = KIT / "runs" / f"farm-{step['name']}.json"
        try:
            return json.loads(statef.read_text()).get("result")
        except (OSError, ValueError):
            return None

    def clop_done(self, step):
        if self.dry:
            return False
        try:
            st = json.loads((KIT / step["state"]).read_text())
            return len(st.get("samples", [])) >= st.get("N", 10 ** 9)
        except (OSError, ValueError):
            return False

    def farm_status(self, step):
        if self.dry:
            return "(dry run)"
        try:
            out = subprocess.run([self.cfg.get("python", "python3"), "tools/farm/farm.py", "status",
                                  str(KIT / "runs" / f"farm-{step['name']}.json")], cwd=KIT, capture_output=True,
                                 text=True, timeout=120)
            return " ".join(out.stdout.split())[-400:]
        except Exception as exc:
            return f"(status failed: {exc})"

    # ---------- results, acceptance, triggers ----------
    def after(self, lane, step, outcome):
        rec = {"lane": lane, "kind": step["kind"], "outcome": outcome, "at": self.clock.now().isoformat()}
        if step["kind"] in ("sprt", "games"):
            result = self.farm_result(step) if not self.dry else self.rng.choice(["H1", "H0", "H0"]) \
                if step["kind"] == "sprt" else "max games"
            rec.update(result=result, status=self.farm_status(step), a_opts=self.opts(step, "a"),
                       b_opts=self.opts(step, "b"), a=step.get("a", "my_bot"), b=step.get("b", "my_bot"))
            if result == "H1" and step.get("accept"):
                gain = rec["a_opts"] if step["accept"] == "A" else step["accept"]
                with LOCK:
                    self.state["accepted"].update(gain)
                self.log(f"ACCEPTED {step['id']}: {gain}", lane)
            self.log(f"result {step['id']}: {result} {rec['status']}", lane)
        if step["kind"] == "spsa":
            rec["theta"] = self.theta(step["params"])
        if step["kind"] == "clop" and not self.dry:
            try:
                rec["recommendation"] = json.loads((KIT / step["state"]).read_text()).get("recommendation")
            except (OSError, ValueError):
                pass
        with LOCK:
            self.state["results"][step["id"]] = rec
        trigger = step.get("on_done")
        if trigger and outcome == "done":
            new = self.materialize(copy.deepcopy(trigger["step"]), step)
            if new:
                self.enqueue(trigger["lane"], new, priority=True)

    def theta(self, params):
        spec = json.loads((KIT / params).read_text())
        statef = KIT / "runs" / f"spsa-{Path(params).stem}.json"
        try:
            values = {k: v["value"] for k, v in json.loads(statef.read_text())["params"].items()}
        except (OSError, ValueError, KeyError):
            if not self.dry:
                return {}
            values = {k: v["value"] + self.rng.uniform(-1, 1) * v.get("c_end", 1) for k, v in spec.items()}
        return {k: (int(round(v)) if isinstance(spec.get(k, {}).get("value"), int) else round(v, 4))
                for k, v in values.items()}

    def materialize(self, step, parent):
        """Fill a trigger template from its parent's outcome (SPSA theta, CLOP recommendation)."""
        if "a_opts_from_spsa" in step:
            theta = self.theta(step.pop("a_opts_from_spsa"))
            if not theta:
                self.log(f"no theta for {step['id']}: trigger dropped")
                return None
            step["a_opts"] = theta
        if "a_opts_from_clop" in step:
            path = step.pop("a_opts_from_clop")
            if self.dry:
                step["a_opts"] = {"USE_QS_CHECKS": 1, "QS_CHECK_MARGIN": 447}
            else:
                st = json.loads((KIT / path).read_text())
                fixed = dict(o.split("=", 1) for o in st.get("fixed", []))
                step["a_opts"] = {**fixed, **(st.get("recommendation") or {})}
        return step

    def enqueue(self, lane, step, priority=False):
        with LOCK:
            ls = self.state["lanes"][lane]
            (ls["priority"] if priority else ls["queue"]).append(step)
            cur = ls.get("current")
        self.log(f"queued {step['id']} in lane {lane}{' (priority)' if priority else ''}", lane)
        if priority and cur and cur.get("preemptible"):
            self.preempt[lane].set()
        self.save()

    # ---------- lane scheduling ----------
    def eligible(self, step):
        if step.get("after_h") and self.hours_elapsed() < step["after_h"]:
            return False
        if step.get("needs_accepted") and not self.state["accepted"]:
            return False
        if step.get("needs_file"):                 # waits until a hand-made candidate is on origin/main
            subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=KIT, capture_output=True)
            if subprocess.run(["git", "cat-file", "-e", f"origin/main:{step['needs_file']}"], cwd=KIT,
                              capture_output=True).returncode != 0:
                return False
            if step.get("ref") == "origin/main":   # play the commit that has the file (full SHA)
                step["ref"] = subprocess.run(["git", "rev-parse", "origin/main"], cwd=KIT, capture_output=True,
                                             text=True).stdout.strip()
        return True

    def next_step(self, lane):
        with LOCK:
            ls = self.state["lanes"][lane]
            for key in ("priority", "queue"):
                for i, step in enumerate(ls[key]):
                    if self.eligible(step):
                        return ls[key].pop(i)
            ever = [s for s in self.cfg["lanes"][lane].get("evergreen", [])
                    if (s.get("repeat") or s["id"] not in ls["ever_used"]) and self.eligible(s)]
            if not ever:
                ever = [self.cfg["fallback"]]
            template = ever[ls["ever"] % len(ever)]
            ls["ever"] += 1
            step = copy.deepcopy(template)
            if template.get("repeat"):
                n = sum(1 for d in ls["done"] if d.startswith(template["id"] + "#")) + 1
                step["id"] = f"{template['id']}#{n}"
                if "name" in step:
                    step["name"] = f"{template['name']}-{n}"
            else:
                ls["ever_used"].append(template["id"])
            return step

    def lane_loop(self, lane):
        while not self.stopping.is_set():
            if self.clock.now() >= self.stop_launch:
                return
            try:
                step = self.next_step(lane)
                with LOCK:
                    self.state["lanes"][lane]["current"] = step
                self.save()
                self.preempt[lane].clear()
                outcome = self.run_step(lane, step)
                with LOCK:
                    ls = self.state["lanes"][lane]
                    ls["current"] = None
                    if outcome == "interrupted":
                        ls["queue"].insert(0, step)         # pre-empted or stopped: resume it later
                    else:
                        ls["done"].append(step["id"])
                if outcome != "interrupted":
                    self.after(lane, step, outcome)
                self.save()
                if outcome in ("failed", "skipped"):
                    self.wait(60)
            except Exception as exc:                        # never let a lane die
                self.log(f"lane error: {exc!r}", lane)
                with LOCK:
                    self.state["lanes"][lane]["current"] = None
                self.wait(120)

    # ---------- lane D (Mac): data sweep, labels, Texel ----------
    def int_data_loop(self, lane, step):
        """Runs for the whole night: sweep new PGNs -> extract -> Stockfish labels, every sweep_min;
        then once enough rows exist and time remains: Texel fit -> patched candidate -> gate -> push ->
        priority SPRT in lane T."""
        dcfg = self.cfg["data"]
        while not self.stopping.is_set() and self.clock.now() < self.stop_launch:
            self.sweep(lane, dcfg)
            if self.state["data"]["texel"] == "pending" and self.hours_elapsed() >= dcfg["texel_after_h"] \
                    and self.state["data"]["rows"] >= dcfg["texel_min_rows"] \
                    and self.hours_left() >= dcfg["texel_min_left_h"]:
                self.texel(lane, dcfg)
            self.wait(dcfg.get("sweep_min", 45) * 60)
        return "done"

    def sweep(self, lane, dcfg):
        py = self.cfg.get("python", "python3")
        d = NIGHT / "data"
        d.mkdir(exist_ok=True)
        n = self.state["data"]["sweeps"] + 1
        if self.dry:
            self.clock.sleep(600)
            add = int(self.rng.uniform(40_000, 70_000)) if n > 1 else 50_000
            with LOCK:
                self.state["data"]["sweeps"], self.state["data"]["rows"] = n, self.state["data"]["rows"] + add
            self.log(f"sweep {n}: +{add} labelled rows (total {self.state['data']['rows']})", lane)
            return
        seen = set(self.state["data"]["files"])
        patterns = list(dcfg["pgn_globs"]) + (list(dcfg.get("archive_globs", [])) if n == 1 else [])
        cutoff = time.time() - 120                           # skip files still being written
        files = sorted({f for p in patterns for f in glob.glob(str(KIT / p) if not os.path.isabs(p) else p,
                                                                recursive=True)
                        if f not in seen and os.path.getmtime(f) < cutoff})
        if not files:
            self.log(f"sweep {n}: no new PGN files", lane)
            return
        listf = d / f"files-{n}.txt"
        listf.write_text("\n".join(files) + "\n")
        pos, lab = d / f"pos-{n}.csv", d / f"sf{dcfg['depth']}-{n}.csv"
        step = {"id": f"sweep-{n}", "kind": "internal", "name": f"sweep-{n}"}
        code, _ = self.run_proc(lane, step, [py, "tools/sf_label.py", "extract", "--pgn-list", str(listf),
                                             "--out", str(pos), "--seen", str(d / "seen.txt"),
                                             "--per-game", str(dcfg.get("per_game", 8)),
                                             "--workers", str(dcfg["workers"])])
        if code != 0:
            self.log(f"sweep {n}: extract failed ({code})", lane)
            return
        code, _ = self.run_proc(lane, step, [py, "tools/sf_label.py", "label", "--inp", str(pos), "--out", str(lab),
                                             "--depth", str(dcfg["depth"]), "--workers", str(dcfg["workers"]),
                                             "--stockfish", dcfg["stockfish"]])
        rows = max(0, sum(1 for _ in open(lab)) - 1) if lab.exists() else 0
        with LOCK:
            self.state["data"]["files"] += files
            self.state["data"]["sweeps"] = n
            self.state["data"]["rows"] += rows
            self.state["data"]["last_sweep"] = self.clock.now().isoformat()
        self.log(f"sweep {n}: {len(files)} PGN files -> {rows} labelled rows (total {self.state['data']['rows']}),"
                 f" label exit {code}", lane)
        self.save()

    def texel(self, lane, dcfg):
        py, tcfg = self.cfg.get("python", "python3"), self.cfg["texel"]
        cand = tcfg["candidate"]
        with LOCK:
            self.state["data"]["texel"] = "fitting"
        if self.dry:
            self.clock.sleep(2400)
            sha = "dry-sha"
        else:
            csvs = sorted(glob.glob(str(NIGHT / "data" / f"sf{dcfg['depth']}-*.csv"))) + list(tcfg.get("extra_csv", []))
            step = {"id": "texel-fit", "kind": "internal", "name": "texel-fit"}
            before = set(glob.glob(str(KIT / "runs" / "tune-*.py")))
            code, _ = self.run_proc(lane, step, [py, "tools/tune.py", *csvs, "--lam", str(tcfg["lam"]),
                                                 "--epochs", str(tcfg["epochs"])] + list(tcfg.get("extra_args", [])))
            new = sorted(set(glob.glob(str(KIT / "runs" / "tune-*.py"))) - before)
            if code != 0 or not new:
                self.state["data"]["texel"] = f"fit failed ({code})"
                self.log("texel: fit failed", lane)
                return
            weights = Path(new[-1]).read_text().splitlines(keepends=True)
            bot = (KIT / "my_bot" / "bot.py").read_text().splitlines(keepends=True)
            start = bot.index("W = {\n")
            end = next(i for i in range(start, len(bot)) if bot[i] == "}\n")
            (KIT / cand).parent.mkdir(parents=True, exist_ok=True)
            (KIT / cand).write_text("".join(bot[:start] + weights + bot[end + 1:]))
            gates = [[py, "tools/tune.py", "--check", cand]] + [shlex.split(g.format(cand=cand))
                                                                for g in tcfg.get("gates", [])]
            for gate in gates:
                code, _ = self.run_proc(lane, step, gate)
                if code != 0:
                    self.state["data"]["texel"] = f"gate failed: {shlex.join(gate)}"
                    self.log(f"texel: gate failed: {shlex.join(gate)}", lane)
                    return
            git = [["git", "add", cand], ["git", "commit", "-m", f"night: Texel auto candidate {cand} "
                   f"(lane D, {self.state['data']['rows']} SF-labelled rows, lam {tcfg['lam']})"],
                   ["git", "pull", "--rebase", "-q", "origin", "main"], ["git", "push", "-q", "origin", "HEAD:main"]]
            for g in git:
                if subprocess.run(g, cwd=KIT).returncode != 0:
                    self.state["data"]["texel"] = f"git failed: {shlex.join(g)}"
                    self.log(f"texel: git failed: {shlex.join(g)}", lane)
                    return
            sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=KIT, capture_output=True, text=True).stdout.strip()
        self.state["data"]["texel"] = f"candidate {cand} at {sha}"
        sprt = copy.deepcopy(tcfg["sprt"])
        sprt.update(a=cand, ref=sha)
        self.enqueue("T", sprt, priority=True)

    def int_joint_params(self, lane, step):
        """SPSA #3 start point: search params (accepted SPSA #1 values, else file values) + SPSA #2 theta."""
        merged = {}
        for path in step["files"]:
            spec = json.loads((KIT / path).read_text())
            theta = self.theta(path) if (KIT / "runs" / f"spsa-{Path(path).stem}.json").exists() or self.dry else {}
            for k, v in spec.items():
                v = dict(v)
                if k in self.state["accepted"]:
                    v["value"] = self.state["accepted"][k]
                elif k in theta and path in step.get("use_theta", []):
                    v["value"] = theta[k]
                v["value"] = min(v["max"], max(v["min"], v["value"]))
                merged[k] = v
        out = KIT / step["out"]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(merged, indent=1))
        shown = ", ".join(f"{k}={v['value']}" for k, v in merged.items())   # (3.11: no nested same-quote f-strings)
        self.log(f"joint params -> {step['out']}: {shown}", lane)
        return "done"

    # ---------- report ----------
    def report(self):
        lines = [f"# Night report ({self.state['started'][:16]} -> {self.clock.now().isoformat()[:16]})", "",
                 f"Accepted (H1) overrides to merge: `{json.dumps(self.state['accepted'])}`", "",
                 "| step | lane | outcome | result |", "|---|---|---|---|"]
        for sid, rec in self.state["results"].items():
            res = rec.get("result") or rec.get("theta") or rec.get("recommendation") or ""
            lines.append(f"| {sid} | {rec['lane']} | {rec['outcome']} | {str(res)[:120]} {rec.get('status', '')[:160]} |")
        d = self.state["data"]
        lines += ["", f"Data: {d['sweeps']} sweeps, {len(d['files'])} PGN files, {d['rows']} Stockfish-labelled rows "
                      f"(runs/night/data/). Texel: {d['texel']}.", "", "Unfinished / resumable at stop:"]
        for lane, ls in self.state["lanes"].items():
            pending = [s["id"] for s in ls["priority"] + ls["queue"]] + ([ls["current"]["id"]] if ls["current"] else [])
            lines.append(f"- lane {lane}: {', '.join(pending) or 'nothing queued'}")
        lines += ["", "Last events:", "```"] + self.state["events"][-60:] + ["```"]
        text = "\n".join(lines) + "\n"
        if self.dry:
            print(text)
            return
        name = KIT / "docs" / "night" / f"REPORT-{datetime.now().strftime('%Y%m%d-%H%M')}.md"
        name.parent.mkdir(parents=True, exist_ok=True)
        name.write_text(text)
        for g in (["git", "add", str(name)], ["git", "commit", "-q", "-m", f"night: report {name.name}"],
                  ["git", "pull", "--rebase", "-q", "origin", "main"], ["git", "push", "-q", "origin", "HEAD:main"]):
            subprocess.run(g, cwd=KIT)
        self.log(f"report -> {name}")

    # ---------- main ----------
    def run(self):
        self.log(f"night start: until {self.until.astimezone().isoformat()} ({self.hours_left():.1f} h), "
                 f"ref {self.cfg['ref']}, nps_ref {self.nps}, accepted {self.state['accepted']}")
        threads = [threading.Thread(target=self.lane_loop, args=(lane,), daemon=True) for lane in self.cfg["lanes"]]
        for t in threads:
            t.start()
        last_save = time.time()
        while any(t.is_alive() for t in threads):
            if self.clock.now() >= self.until or (NIGHT / "STOP").exists():
                if not self.stopping.is_set():
                    self.log("deadline/STOP: interrupting all lanes (state files keep every count)")
                self.stopping.set()
            if time.time() - last_save > 60:
                self.save()
                last_save = time.time()
            time.sleep(0.05 if self.dry else 5)
        self.save()
        self.report()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--dry-run", action="store_true", help="simulate the whole night in seconds, no farm, no git")
    ap.add_argument("--minutes", type=float, help="real run that stops itself after N minutes (smoke test)")
    ap.add_argument("--fresh", action="store_true", help="ignore runs/night/state.json (start a new night)")
    args = ap.parse_args()
    cfg = json.loads(Path(args.config).read_text())
    missing = [k for k in ("ref", "lanes", "fallback") if k not in cfg] + \
              ([] if args.dry_run or args.minutes or cfg.get("until") else ["until"])
    if missing:
        raise SystemExit(f"config misses {missing}")
    required = {"ref": cfg.get("ref"), "until": cfg.get("until", ""), "data.stockfish": cfg["data"].get("stockfish"),
                "adopt names": " ".join(str(s.get("name", s.get("state", ""))) for s in cfg.get("adopt", []))}
    unfilled = [k for k, v in required.items() if "FILL" in str(v) and not (k == "until" and args.minutes)]
    if unfilled and not args.dry_run:
        raise SystemExit(f"fill these config fields first: {unfilled}")
    if not cfg["fallback"].get("repeat"):
        raise SystemExit("fallback must have \"repeat\": true (a new run name per chunk)")
    Night(cfg, args).run()


if __name__ == "__main__":
    main()
