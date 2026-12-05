#!/usr/bin/env python3
"""
Archive a run's games to the orphan `data` branch, tagged per docs/DATA_ORGANISATION.md (D1-062).

  python tools/archive_games.py --run-dir runs/farm/ladder-1400 --source ladder --data ../ysl-data
  python tools/archive_games.py --pgn runs/lichess/*.pgn --source lichess --commit 0fd55d7 --protocol docker \
      --run lichess-20261206 --opponent lichess --data ../ysl-data

Every game gets YslCommit, YslSource, YslRun, YslProtocol, YslStart (Chess960 id from its start FEN),
YslOpponent; our engine's player name `my_bot...` becomes `ysl@<commit7>...` (option suffixes kept, so
two settings of one file stay apart). Writes games/<source>/<commit7>/<YYYYMMDD>/<run>.pgn.gz in the
data worktree and appends a MANIFEST.csv row; with --commit-data it also commits there. Metadata comes
from the farm state file runs/farm-<run>.json when there is one. Never submitted.
"""

import argparse
import csv
import datetime as dt
import glob
import gzip
import json
import re
import subprocess
import sys
from pathlib import Path

import chess

KIT = Path(__file__).resolve().parents[1]
SOURCES = ("sprt", "spsa1", "spsa2", "ladder", "lichess", "datagen", "sfgames", "calib")
FIELDS = ["run", "source", "commit", "opponent", "protocol", "starts", "games", "date", "path", "notes"]
START_ID = {chess.Board.from_chess960_pos(i).board_fen(): i for i in range(960)}   # placement alone identifies a start


def main():
    ap = argparse.ArgumentParser(description="Archive tagged games to the data branch.")
    ap.add_argument("--run-dir", help="a downloaded farm run (PGNs anywhere below it)")
    ap.add_argument("--pgn", nargs="*", default=[], help="PGN files instead of / besides --run-dir")
    ap.add_argument("--source", required=True, choices=SOURCES)
    ap.add_argument("--run", help="run id (default: the run directory's name)")
    ap.add_argument("--state", help="farm state file (default runs/farm-<run>.json next to --run-dir)")
    ap.add_argument("--commit", help="bot commit (default: from the state file)")
    ap.add_argument("--protocol", help="ts2 | ts1 | nodes | docker (default: from the state file)")
    ap.add_argument("--opponent", help="default: from the state file (engine B and options)")
    ap.add_argument("--starts", default=None, help="starts file used (all | tune | holdout)")
    ap.add_argument("--notes", default="")
    ap.add_argument("--data", required=True, help="worktree of the orphan data branch")
    ap.add_argument("--commit-data", action="store_true", help="git commit in the data worktree")
    args = ap.parse_args()

    files = list(args.pgn)
    if args.run_dir:
        files += sorted(glob.glob(str(Path(args.run_dir) / "**" / "*.pgn"), recursive=True))
    if not files:
        sys.exit("no PGN files")
    run = args.run or Path(args.run_dir).name
    state = {}
    sp = Path(args.state) if args.state else (Path(args.run_dir).parents[1] / f"farm-{run}.json" if args.run_dir else None)
    if sp and sp.exists():
        state = json.loads(sp.read_text())
    t = state.get("test", {})
    commit = (args.commit or t.get("ref") or state.get("ref") or "")[:7]
    if not commit:
        sys.exit("no commit: pass --commit")
    protocol = args.protocol or ("docker" if t.get("docker") else
                                 "nodes" if t.get("mode") == "nodes" else f"ts{t.get('ts', 2)}" if t else "")
    opponent = args.opponent or (f"{t.get('b')}{'[' + ','.join(t.get('b_opt', [])) + ']' if t.get('b_opt') else ''}" if t else "")
    starts = args.starts or t.get("starts", "all")
    started = state.get("started")
    day = dt.datetime.fromtimestamp(started) if started else dt.datetime.now()

    out, n = [], 0
    for f in files:
        text = open(f, encoding="utf-8", errors="replace").read()
        for g in re.split(r"\n\s*\n(?=\[\w+ \")", text):    # a blank line, then a header tag: next game
            if "[Event " not in g:
                continue
            fen = re.search(r'\[FEN "([^"]*)"\]', g)
            sid = START_ID.get(fen.group(1).split()[0], "?") if fen else 518
            g = re.sub(r'\[(White|Black) "my_bot', lambda m: f'[{m.group(1)} "ysl@{commit}', g)
            tags = (f'[YslCommit "{commit}"]\n[YslSource "{args.source}"]\n[YslRun "{run}"]\n'
                    f'[YslProtocol "{protocol}"]\n[YslStart "{sid}"]\n[YslOpponent "{opponent}"]\n')
            g = re.sub(r'(\[Event [^\n]*\n)', lambda m: m.group(1) + tags, g, count=1)
            out.append(g.strip() + "\n")
            n += 1
    data = Path(args.data)
    rel = Path("games") / args.source / commit / day.strftime("%Y%m%d") / f"{run}.pgn.gz"
    (data / rel).parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(data / rel, "wt", encoding="utf-8") as f:
        f.write("\n".join(out))
    man = data / "MANIFEST.csv"
    new = not man.exists()
    rows = [] if new else [r for r in csv.DictReader(man.open()) if r["path"] != str(rel)]
    rows.append({"run": run, "source": args.source, "commit": commit, "opponent": opponent, "protocol": protocol,
                 "starts": starts, "games": n, "date": day.strftime("%Y-%m-%d"), "path": str(rel), "notes": args.notes})
    with man.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{run}: {n} games -> {rel}")
    if args.commit_data:
        subprocess.run(["git", "add", str(rel), "MANIFEST.csv"], cwd=data, check=True)
        subprocess.run(["git", "commit", "-qm", f"data: {run} ({args.source}, {commit}, {n} games)"], cwd=data, check=True)


if __name__ == "__main__":
    main()
