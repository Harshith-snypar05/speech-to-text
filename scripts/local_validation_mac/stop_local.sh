#!/usr/bin/env bash
# Stops only the processes recorded in run/pids.json by start_local.sh, after checking each PID still belongs to the
# script that was started (guards against PID reuse). Never stops anything else (the live staging stack, other
# projects' processes, etc. are untouched).
set -uo pipefail
LV="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_DIR="$LV/run"
PID_FILE="$RUN_DIR/pids.json"

if [ ! -f "$PID_FILE" ]; then
  echo "nothing recorded; nothing stopped."
  exit 0
fi

# Parse pids.json (name, pid, match) and stop in reverse start order (relay/canary first, api last).
python3 -c "
import json
with open('$PID_FILE') as f:
    rec = json.load(f)
for r in reversed(rec):
    print(r['name'], r['pid'], r['match'])
" | while read -r name pid match; do
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "$name: pid $pid already gone"
    continue
  fi
  CMD=$(ps -p "$pid" -o command= 2>/dev/null || true)
  if [[ "$CMD" != *"$match"* ]]; then
    echo "$name: pid $pid is a different process now ($CMD); left alone"
    continue
  fi
  kill "$pid" 2>/dev/null
  echo "$name: stopped pid $pid"
done

rm -f "$PID_FILE"
echo "pid record removed."
