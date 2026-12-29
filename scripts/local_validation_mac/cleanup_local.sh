#!/usr/bin/env bash
# Stops the recorded local stack and deletes this folder's run/ directory (logs and the pid record).
# Touches nothing else: not the model files, not the Hugging Face cache, not any dataset, not the rest of the repo.
# Preview with --dry-run.
set -uo pipefail
LV="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_DIR="$LV/run"
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1

[ "$DRY" = "0" ] && "$LV/stop_local.sh"

if [ -d "$RUN_DIR" ]; then
  find "$RUN_DIR" -type f -exec sh -c 'printf "%s  %s bytes\n" "$1" "$(stat -f%z "$1")"' _ {} \;
  if [ "$DRY" = "1" ]; then
    echo "(dry run: would delete $RUN_DIR)"
  else
    rm -rf "$RUN_DIR"
    echo "run folder deleted."
  fi
else
  echo "no run folder."
fi
