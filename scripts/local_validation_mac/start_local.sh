#!/usr/bin/env bash
# Starts the isolated local validation stack: local API, Canary refine worker, relay (native Parakeet v2).
#
#   ./start_local.sh                 DRY RUN (default). Prints the plan. Starts nothing, loads nothing.
#   ./start_local.sh --run           Starts it. REFUSES unless ALL of these hold:
#                                      1. OWNER_AUTHORIZED_MODEL_RUN.txt exists next to this script (only the owner creates it),
#                                      2. preflight.sh reports no FAIL (Parakeet v2 size+SHA-256, HF revisions, ports, env),
#                                      3. nothing from a previous run is still recorded in run/pids.json.
#   --no-canary                      skip the Canary worker (no refinement pass; relay refiner then degrades to unrefined finals).
#
# Runs on ports 18790/18772/18781 by default -- isolated from this Mac's live staging stack on 8790/8772.
# The web app and any tunnel are NOT started here (see README.md: pending owner decisions).
set -uo pipefail
LV="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN=0; NO_CANARY=0
for a in "$@"; do
  case "$a" in
    --run) RUN=1 ;;
    --no-canary) NO_CANARY=1 ;;
    *) echo "unknown arg: $a" >&2; exit 2 ;;
  esac
done

source "$LV/validation_env.sh" >/dev/null

echo "== plan =="
printf '%-7s %s %s   (cwd %s)\n' "api"   "$API_PY"   "$LV/local_api.py" "$LV"
if [ "$NO_CANARY" = "0" ]; then
  printf '%-7s %s %s   (cwd %s)\n' "canary" "$ASR_PY" "canary_worker.py --port $CANARY_PORT" "$REPO/asr_worker"
fi
printf '%-7s %s %s   (cwd %s)\n' "relay" "$RELAY_PY" "parakeet_relay.py" "$REPO/relays_phase7c"
echo "env: HF_HUB_OFFLINE=1  STT_ENGINE=(native parakeet v2)  STT_REFINE_ENGINE=canary  STT_MAX_ACTIVE_STREAMS=1  MONGODB_URI/STT_ENV_FILE=(unset)"
echo "ports: api=$API_PORT relay=$RELAY_PORT canary=$CANARY_PORT  (isolated from live staging 8790/8772)"
echo "logs: $RUN_DIR   (transcript text can appear in the Canary worker log; cleanup_local.sh deletes the folder)"

if [ "$RUN" = "0" ]; then
  echo "DRY RUN: nothing started. Add --run (after owner authorization) to start."
  exit 0
fi

# ---- guards ---------------------------------------------------------------------------------------------------
if [ ! -f "$GATE" ]; then
  echo "refused: $GATE does not exist. Model execution needs the owner's explicit authorization." >&2
  exit 1
fi
PID_FILE="$RUN_DIR/pids.json"
if [ -f "$PID_FILE" ]; then
  echo "refused: $PID_FILE exists (a previous run is recorded). Run stop_local.sh or cleanup_local.sh first." >&2
  exit 1
fi
if ! "$LV/preflight.sh"; then
  echo "refused: preflight reported FAIL (see above)." >&2
  exit 1
fi

# ---- start ------------------------------------------------------------------------------------------------------
mkdir -p "$RUN_DIR"
PIDS_JSON="["
FIRST=1
add_pid() { # name pid match
  [ "$FIRST" = "1" ] && FIRST=0 || PIDS_JSON="$PIDS_JSON,"
  PIDS_JSON="$PIDS_JSON{\"name\":\"$1\",\"pid\":$2,\"started\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",\"match\":\"$3\"}"
  echo "$PIDS_JSON]" > "$PID_FILE"
}
wait_ready() { # mode(http|log) target timeout_sec logfile
  local mode="$1" target="$2" timeout="$3" log="$4" waited=0
  while [ "$waited" -lt "$timeout" ]; do
    if [ "$mode" = "http" ]; then
      curl -sf "http://127.0.0.1:$API_PORT/healthz" >/dev/null 2>&1 && return 0
    else
      grep -q "$target" "$log" "$log.err" 2>/dev/null && return 0
    fi
    sleep 2; waited=$((waited+2))
  done
  return 1
}
fail_and_stop() {
  echo "warning: $1" >&2
  "$LV/stop_local.sh"
  exit 1
}

API_LOG="$RUN_DIR/api.log"
( cd "$LV" && exec "$API_PY" local_api.py >"$API_LOG" 2>"$API_LOG.err" ) & API_PID=$!
disown "$API_PID"
add_pid "api" "$API_PID" "local_api.py"
wait_ready http "" 120 "$API_LOG" || fail_and_stop "api did not become ready (see $API_LOG and $API_LOG.err)"
echo "api ready (pid $API_PID)"

if [ "$NO_CANARY" = "0" ]; then
  CANARY_LOG="$RUN_DIR/canary.log"
  ( cd "$REPO/asr_worker" && exec "$ASR_PY" canary_worker.py --port "$CANARY_PORT" >"$CANARY_LOG" 2>"$CANARY_LOG.err" ) & CANARY_PID=$!
  disown "$CANARY_PID"
  add_pid "canary" "$CANARY_PID" "canary_worker.py"
  wait_ready log "Canary worker listening" 900 "$CANARY_LOG" || fail_and_stop "canary did not become ready (see $CANARY_LOG and $CANARY_LOG.err)"
  echo "canary ready (pid $CANARY_PID)"
fi

RELAY_LOG="$RUN_DIR/relay.log"
( cd "$REPO/relays_phase7c" && exec "$RELAY_PY" parakeet_relay.py >"$RELAY_LOG" 2>"$RELAY_LOG.err" ) & RELAY_PID=$!
disown "$RELAY_PID"
add_pid "relay" "$RELAY_PID" "parakeet_relay.py"
wait_ready log "listening" 120 "$RELAY_LOG" || fail_and_stop "relay did not become ready (see $RELAY_LOG and $RELAY_LOG.err)"
echo "relay ready (pid $RELAY_PID)"

echo "stack up: API http://127.0.0.1:$API_PORT  relay ws://127.0.0.1:$RELAY_PORT  canary ws://127.0.0.1:$CANARY_PORT"
echo "stop with: ./stop_local.sh     wipe logs with: ./cleanup_local.sh"
