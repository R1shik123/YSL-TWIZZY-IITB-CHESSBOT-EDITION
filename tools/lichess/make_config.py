#!/usr/bin/env python3
"""Write lichess-bot's config.yml for our sparring bot from its own config.yml.default (never submitted).

  python tools/lichess/make_config.py LICHESS_BOT_DIR [--engine tools/lichess/engine.sh]

Only our bot decides moves: no books, no online move sources, no tablebases, no draw/resign
decisions from outside evaluation, no pondering. Chess960 only; rated and casual; accepts bots and
humans; matchmaking against bots around our rating. The token comes from $LICHESS_BOT_TOKEN at
launch (lichess-bot reads it from the environment), never from this file.
"""
import argparse
from pathlib import Path

import yaml

ap = argparse.ArgumentParser()
ap.add_argument("dir")
ap.add_argument("--engine", default=str(Path(__file__).resolve().parent / "engine.sh"))
args = ap.parse_args()
d = Path(args.dir)
c = yaml.safe_load((d / "config.yml.default").read_text())
c["token"] = "from-LICHESS_BOT_TOKEN"
eng = Path(args.engine).resolve()
e = c["engine"]
e.update({"dir": str(eng.parent) + "/", "name": eng.name, "protocol": "uci", "ponder": False, "working_dir": "",
          "uci_options": {}, "silence_stderr": False})
e["polyglot"]["enabled"] = False
for v in e["online_moves"].values():          # opening explorer, chessdb, lichess cloud eval, online EGTB
    if isinstance(v, dict) and "enabled" in v:
        v["enabled"] = False
for v in e["lichess_bot_tbs"].values():
    if isinstance(v, dict) and "enabled" in v:
        v["enabled"] = False
dr = e["draw_or_resign"]
dr["resign_enabled"] = False
dr["offer_draw_enabled"] = False
c["move_overhead"] = 1000
c["quit_after_all_games_finish"] = True       # a stop request lets the running game finish
ch = c["challenge"]
ch.update({"concurrency": 1, "accept_bot": True, "only_bot": False, "variants": ["chess960"],
           "time_controls": ["bullet", "blitz", "rapid"], "modes": ["rated", "casual"],
           "min_base": 30, "max_base": 900, "min_increment": 0, "max_increment": 10})
m = c["matchmaking"]
m.update({"allow_matchmaking": True, "allow_during_games": False, "challenge_variant": "chess960",
          "challenge_timeout": 1, "challenge_initial_time": [60, 120, 180], "challenge_increment": [1, 2, 1],
          "opponent_rating_difference": 300, "rating_preference": "none", "challenge_mode": "random",
          "challenge_filter": "coarse"})
(d / "config.yml").write_text(yaml.safe_dump(c, sort_keys=False))
print(f"wrote {d / 'config.yml'} (engine {eng})")
