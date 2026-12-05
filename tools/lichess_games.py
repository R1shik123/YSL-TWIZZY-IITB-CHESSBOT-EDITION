#!/usr/bin/env python3
"""
Download our lichess bot's Chess960 games for analysis and training data (never submitted).

  python tools/lichess_games.py                       # new games since the last download -> runs/lichess/
  python tools/lichess_games.py --analyze             # ... then tools/analyze_games.py on them (depth 12)

The token is read from $LICHESS_BOT_TOKEN or ~/.lichess_token (chmod 600) and is never printed.
Every game gets a [Source "lichess"] header, so A2's data tools can tell these games apart from
farm self-play. The time of the newest game is kept in runs/lichess/last.json.
"""

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
OUT = KIT / "runs" / "lichess"


def token():
    t = os.environ.get("LICHESS_BOT_TOKEN")
    if not t:
        p = Path.home() / ".lichess_token"
        t = p.read_text().strip() if p.exists() else ""
    if not t:
        sys.exit("no token: set LICHESS_BOT_TOKEN or create ~/.lichess_token")
    return t


def get(url, tok, accept):
    """GET with the system curl (it has the OS's root certificates, unlike python.org's macOS Python).
    The Authorization header goes in on stdin (-H @-), so the token never appears in a process list."""
    r = subprocess.run(["curl", "-sSf", "--max-time", "300", "-H", "@-", "-H", f"Accept: {accept}", url],
                       input=f"Authorization: Bearer {tok}\n", capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"lichess request failed ({r.returncode}): {r.stderr.strip()[:200]}")
    return r.stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--user", help="lichess account (default: the token's account)")
    ap.add_argument("--analyze", action="store_true", help="run tools/analyze_games.py on the new games")
    ap.add_argument("--depth", type=int, default=12)
    args = ap.parse_args()
    tok = token()
    user = args.user or json.loads(get("https://lichess.org/api/account", tok, "application/json"))["username"]
    OUT.mkdir(parents=True, exist_ok=True)
    state = OUT / "last.json"
    since = json.loads(state.read_text())["since"] if state.exists() else 0
    url = (f"https://lichess.org/api/games/user/{user}?perfType=chess960&clocks=true&evals=false"
           f"&opening=false&sort=dateAsc&since={since + 1000 if since else 0}&lastFen=false")   # UTCTime has 1 s steps
    pgn = get(url, tok, "application/x-chess-pgn")
    games = [g for g in pgn.split("\n\n\n") if g.strip()]
    if not games:
        print(f"{user}: no new Chess960 games")
        return
    tagged = [g.replace("[Event ", '[Source "lichess"]\n[Event ', 1) for g in games]
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    path = OUT / f"{user}-{stamp}.pgn"
    path.write_text("\n\n\n".join(tagged) + "\n")
    # newest game's end time (UTCDate + UTCTime) as ms since epoch, for the next download
    last = 0
    for g in games:
        h = dict(line[1:-1].split(" ", 1) for line in g.splitlines() if line.startswith("[") and " " in line)
        d, t = h.get('UTCDate', '"1970.01.01"').strip('"'), h.get('UTCTime', '"00:00:00"').strip('"')
        ts = dt.datetime.strptime(f"{d} {t}", "%Y.%m.%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
        last = max(last, int(ts.timestamp() * 1000))
    state.write_text(json.dumps({"since": last, "user": user}))
    res = [g for g in games if "[Result " in g]
    w = sum((f'[White "{user}"]' in g and '[Result "1-0"]' in g) or (f'[Black "{user}"]' in g and '[Result "0-1"]' in g) for g in res)
    d = sum('[Result "1/2-1/2"]' in g for g in res)
    print(f"{user}: {len(games)} new Chess960 games (+{w} ={d} -{len(res) - w - d}) -> {path}")
    if args.analyze:
        subprocess.run([sys.executable, str(KIT / "tools" / "analyze_games.py"), str(path), "--bot", user,
                        "--depth", str(args.depth)], cwd=KIT)


if __name__ == "__main__":
    main()
