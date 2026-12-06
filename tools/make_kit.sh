#!/bin/bash
# Build the Round 1 work kit from this repo (A1): dist/ysl_twizzy_r1_kit.zip
# Templates: docs/kit/*.md ({SHA} {BENCH} {SIZE} {MARGIN} {DATE} are filled in). Run after any change to main.
set -euo pipefail
cd "$(dirname "$0")/.."
SHA=$(git rev-parse --short HEAD)
PY=${PYTHON:-python3}   # a Python with python-chess, e.g. PYTHON=~/venv/bin/python bash tools/make_kit.sh
"$PY" -c "import chess" 2>/dev/null || { echo "make_kit: $PY has no python-chess; set PYTHON=/path/to/venv/bin/python"; exit 1; }
OUT=dist/ysl_twizzy_r1_kit
rm -rf dist && mkdir -p "$OUT/my_bot" "$OUT/baselines" "$OUT/tools/books" "$OUT/docs"
cp -r core house_bots practice examples "$OUT/"
find "$OUT" -name __pycache__ -prune -exec rm -rf {} +
cp play_local.py validate.py make_submission.py requirements.txt problem_statement.pdf "$OUT/"
cp docs/kit/problem_statement.txt "$OUT/"
cp README.md "$OUT/README_KIT.md"
cp my_bot/bot.py my_bot/README.md "$OUT/my_bot/"
cp my_bot/bot.py "$OUT/baselines/best_$SHA.py"
cp versions/v4.py "$OUT/baselines/v4.py"
cp tools/_common.py tools/match.py tools/bench.py tools/epd_test.py tools/check_bot.py tools/core_parity.py "$OUT/tools/"
for f in wac.epd chess960.epd chess960_tune.epd chess960_holdout.epd starts_tune.txt starts_holdout.txt; do
  cp "tools/books/$f" "$OUT/tools/books/"
done
cp docs/ENGINE.md docs/MASTER_LIST.md docs/TRACK_R.md "$OUT/docs/"
cp versions/CHANGELOG.md "$OUT/docs/CHANGELOG.md"
BENCH=$("$PY" tools/bench.py --quiet | grep -o '[0-9]* nodes' | head -1 | cut -d' ' -f1)
SIZE=$("$PY" -c "import os; print(round(os.path.getsize('my_bot/bot.py') / 1000, 1))")
MARGIN=$(grep -m1 '^HARD_MARGIN' my_bot/bot.py | sed -E 's/^HARD_MARGIN *= *([0-9.]+).*/\1/')
DATE=$(date '+%d %b %Y %H:%M %Z')
fill() { sed -e "s/{SHA}/$SHA/g; s/{BENCH}/$BENCH/g; s/{SIZE}/$SIZE/g; s/{MARGIN}/$MARGIN/g; s/{DATE}/$DATE/g" "$1" > "$2"; }
fill docs/kit/START_HERE.md "$OUT/START_HERE.md"
fill docs/kit/RULES.md "$OUT/RULES.md"
fill docs/kit/STATE_AND_IDEAS.md "$OUT/docs/STATE_AND_IDEAS.md"
(cd dist && zip -qr ysl_twizzy_r1_kit.zip ysl_twizzy_r1_kit)
echo "dist/ysl_twizzy_r1_kit.zip: main $SHA, bench $BENCH nodes, bot.py $SIZE KB, HARD_MARGIN $MARGIN"
