#!/usr/bin/env python3
"""Thin wrapper over `gh codespace` for the test farm (docs/specs/p1-04-test-farm.md, T2).

    python tools/farm/cs.py machines                       # machine types this repo may use
    python tools/farm/cs.py create [--machine standardLinux32gb] [--branch main]
    python tools/farm/cs.py wait NAME                      # until .devcontainer/setup.sh has finished
    python tools/farm/cs.py run NAME [--ref SHA] -- CMD    # run CMD in the repo (after git pull / checkout)
    python tools/farm/cs.py bg NAME TAG [--ref SHA] -- CMD # nohup CMD remotely, output in runs/TAG.out
    python tools/farm/cs.py tail NAME TAG [-n 12]
    python tools/farm/cs.py get NAME REMOTE LOCAL           # copy a file from the codespace
    python tools/farm/cs.py stop NAME                       # ALWAYS stop a codespace when its work is done
    python tools/farm/cs.py list
    python tools/farm/cs.py usage                           # core-hours used, from runs/cs-usage.jsonl

The free quota is counted in core-hours (a 4-core box burns 4 per hour), so every codespace is stopped
the moment its work is done; `create` sets a 30 min idle timeout as a backstop. Starts and stops are
logged to runs/cs-usage.jsonl. Local tooling only: never submitted, never uses GitHub Actions.
"""

import argparse
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
REPO = "R1shik123/YSL-TWIZZY-IITB-CHESSBOT-EDITION"
REMOTE_DIR = f"/workspaces/{REPO.split('/')[1]}"
USAGE = KIT / "runs" / "cs-usage.jsonl"


def gh(*args, capture=True, check=True):
    r = subprocess.run(["gh", *args], capture_output=capture, text=True)
    if check and r.returncode != 0:
        sys.exit(f"gh {' '.join(args[:3])}... failed: {(r.stderr or r.stdout or '').strip()[:400]}")
    return r


def log_usage(event, name, **extra):
    USAGE.parent.mkdir(exist_ok=True)
    with USAGE.open("a") as f:
        f.write(json.dumps({"event": event, "name": name, "t": time.time(), **extra}) + "\n")


def cores_of(name):
    r = gh("codespace", "list", "--json", "name,machineName", check=False)
    try:
        for c in json.loads(r.stdout or "[]"):
            if c["name"] == name:
                return {"basicLinux32gb": 2, "standardLinux32gb": 4, "premiumLinux": 8,
                        "largePremiumLinux": 16}.get(c.get("machineName"), 0)
    except json.JSONDecodeError:
        pass
    return 0


def remote_cmd(cmd, ref=None):
    """The shell line run inside the codespace: go to the repo, update the code, run cmd."""
    if ref:
        sync = f"git fetch -q origin && git checkout -q --detach {shlex.quote(ref)}"
    else:
        sync = "git pull -q --ff-only || true"
    return f"cd {REMOTE_DIR} && {sync} && {cmd}"


def ssh(name, line, capture=False):
    """Run one shell line in the codespace; returns the CompletedProcess."""
    return subprocess.run(["gh", "codespace", "ssh", "-c", name, "--", line],
                          capture_output=capture, text=True)


def ssh_popen(name, line, **kw):
    return subprocess.Popen(["gh", "codespace", "ssh", "-c", name, "--", line], **kw)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("machines")
    p = sub.add_parser("create")
    p.add_argument("--machine", default="standardLinux32gb")
    p.add_argument("--branch", default="main")
    p = sub.add_parser("wait")
    p.add_argument("name")
    p.add_argument("--timeout", type=int, default=900)
    for c in ("run", "bg"):
        p = sub.add_parser(c)
        p.add_argument("name")
        if c == "bg":
            p.add_argument("tag")
        p.add_argument("--ref")
        p.add_argument("rest", nargs=argparse.REMAINDER)
    p = sub.add_parser("tail")
    p.add_argument("name")
    p.add_argument("tag")
    p.add_argument("-n", type=int, default=12)
    p = sub.add_parser("get")
    p.add_argument("name")
    p.add_argument("remote")
    p.add_argument("local")
    p = sub.add_parser("stop")
    p.add_argument("name")
    sub.add_parser("list")
    sub.add_parser("usage")
    args = ap.parse_args()

    if args.cmd == "machines":
        r = gh("api", f"/repos/{REPO}/codespaces/machines", "--jq",
               ".machines[] | [.name, .cpus, (.memory_in_bytes / 1073741824)] | @tsv")
        print(r.stdout, end="")
    elif args.cmd == "create":
        r = gh("codespace", "create", "-R", REPO, "-b", args.branch, "-m", args.machine,
               "--idle-timeout", "30m", "--default-permissions")
        name = r.stdout.strip().splitlines()[-1]
        log_usage("start", name, machine=args.machine)
        print(name)
    elif args.cmd == "wait":
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            r = ssh(args.name, f"test -x {REMOTE_DIR}/tools/bin/fastchess && test -x {REMOTE_DIR}/tools/bin/stockfish "
                               f"&& python -c 'import chess, scipy' && echo READY", capture=True)
            if "READY" in (r.stdout or ""):
                print("ready")
                return
            time.sleep(20)
        sys.exit("codespace not ready (setup.sh still running or failed: see /workspaces/.codespaces/.persistedshare/creation.log)")
    elif args.cmd in ("run", "bg"):
        rest = args.rest[1:] if args.rest[:1] == ["--"] else args.rest
        cmd = " ".join(shlex.quote(x) for x in rest)
        if args.cmd == "bg":
            cmd = f"mkdir -p runs && nohup sh -c {shlex.quote(cmd)} > runs/{args.tag}.out 2>&1 < /dev/null & echo started"
        sys.exit(ssh(args.name, remote_cmd(cmd, args.ref)).returncode)
    elif args.cmd == "tail":
        sys.exit(ssh(args.name, f"tail -n {args.n} {REMOTE_DIR}/runs/{args.tag}.out").returncode)
    elif args.cmd == "get":
        gh("codespace", "cp", "-e", "-c", args.name, f"remote:{REMOTE_DIR}/{args.remote}", args.local, capture=False)
    elif args.cmd == "stop":
        cores = cores_of(args.name)
        gh("codespace", "stop", "-c", args.name, capture=False)
        log_usage("stop", args.name, cores=cores)
        print(f"stopped {args.name}")
    elif args.cmd == "list":
        gh("codespace", "list", "-R", REPO, capture=False)
    elif args.cmd == "usage":
        starts, total = {}, 0.0
        if USAGE.is_file():
            for line in USAGE.read_text().splitlines():
                e = json.loads(line)
                if e["event"] == "start":
                    starts[e["name"]] = (e["t"], {"standardLinux32gb": 4, "basicLinux32gb": 2}.get(e.get("machine"), 4))
                elif e["event"] == "stop" and e["name"] in starts:
                    t0, cores = starts.pop(e["name"])
                    total += (e["t"] - t0) / 3600 * cores
        running = sum((time.time() - t0) / 3600 * c for t0, c in starts.values())
        print(f"core-hours: {total:.2f} stopped + {running:.2f} still running = {total + running:.2f}")


if __name__ == "__main__":
    main()
