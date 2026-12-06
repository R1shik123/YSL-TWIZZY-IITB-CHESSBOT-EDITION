#!/bin/bash
# Overnight launcher (docs/NIGHT_PLAN_7DEC.md): keeps the Mac awake for the whole run and restarts
# tools/night.py if it ever dies (its state in runs/night/state.json resumes every lane where it stopped).
#   nohup tools/night.sh tools/night/night-7dec.json >/dev/null 2>&1 &      # then close Claude Code freely
#   tail -f runs/night/night.log                                            # watch
#   touch runs/night/STOP                                                   # stop early, still writes the report
cfg=${1:-tools/night/night-7dec.json}
cd "$(dirname "$0")/.." || exit 1
mkdir -p runs/night
rm -f runs/night/DONE
exec caffeinate -dimsu bash -c '
  cfg="$1"
  while [ ! -e runs/night/DONE ]; do
    python3 tools/night.py --config "$cfg" >> runs/night/driver.out 2>&1
    code=$?
    if [ $code -eq 0 ]; then touch runs/night/DONE; break; fi
    echo "$(date "+%a %H:%M:%S") driver exited $code - restarting in 60 s (state resumes)" >> runs/night/driver.out
    sleep 60
  done' _ "$cfg"
