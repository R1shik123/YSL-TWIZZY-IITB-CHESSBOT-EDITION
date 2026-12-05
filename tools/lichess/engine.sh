#!/bin/sh
# lichess-bot engine (never submitted): our bot under the arena's rules. lichess-bot starts the engine once per
# game, so every game gets a fresh container: Python 3.11, 1 CPU, 256 MB, no network (p1-12 emulation), and
# tools/uci_bot.py plays the round's fixed time per move (UCI_FIXED_TIME: 0.25 / 0.5 / 1.0), ignoring the clock.
KIT=$(cd "$(dirname "$0")/../.." && pwd)
exec docker run -i --rm --cpus=1 --memory=256m --network=none -e UCI_FIXED_TIME="${UCI_FIXED_TIME:-0.25}" \
  -v "$KIT":/r:ro -w /r "${ARENA_IMAGE:-ysl-arena}" python tools/uci_bot.py my_bot
