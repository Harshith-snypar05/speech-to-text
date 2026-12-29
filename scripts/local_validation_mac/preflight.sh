#!/usr/bin/env bash
# Read-only readiness check. Loads no model, starts no process, opens no network connection, reads no env file.
# Usage:  ./preflight.sh [--skip-hash]        (exit code 0 = no FAIL, 1 = at least one FAIL)
set -uo pipefail
LV="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKIP_HASH=0
[ "${1:-}" = "--skip-hash" ] && SKIP_HASH=1

source "$LV/validation_env.sh" >/dev/null

FAIL=0; WARN=0
say() { # level name detail
  local level="$1" name="$2" detail="$3"
  [ "$level" = "FAIL" ] && FAIL=$((FAIL+1))
  [ "$level" = "WARN" ] && WARN=$((WARN+1))
  printf '%-5s %-34s %s\n' "$level" "$name" "$detail"
}

# --- A. Parakeet v2 ggml (blocking until verified) ---------------------------------------------------------------
if [ ! -f "$PARAKEET_FILE" ]; then
  say FAIL "parakeet v2 ggml" "missing: $PARAKEET_FILE (do not substitute v3)"
else
  LEN=$(stat -f "%z" "$PARAKEET_FILE")
  if [ "$LEN" != "$PARAKEET_SIZE" ]; then
    say FAIL "parakeet v2 size" "$LEN bytes, expected $PARAKEET_SIZE"
  elif [ "$SKIP_HASH" = "1" ]; then
    say WARN "parakeet v2 sha256" "skipped (--skip-hash); size matches"
  else
    H=$(shasum -a 256 "$PARAKEET_FILE" | awk '{print $1}')
    if [ "$H" = "$PARAKEET_SHA" ]; then
      say PASS "parakeet v2 size+sha256" "$LEN bytes, sha256 matches the manifest"
    else
      say FAIL "parakeet v2 sha256" "got $H, expected $PARAKEET_SHA"
    fi
  fi
fi
V3="$REPO/whisper.cpp/models/ggml-parakeet-tdt-0.6b-v3-q8_0.bin"
[ -f "$V3" ] && say INFO "parakeet v3 present" "not used by the relay path; never a stand-in for v2"

# --- B. Hugging Face cache vs manifest (offline) ------------------------------------------------------------------
check_hf() { # dir_name expected_rev label
  local dir="$HF_HUB_DIR/$1" rev="$2" label="$3"
  local ref="$dir/refs/main"
  if [ ! -f "$ref" ]; then say FAIL "hf refs/main $label" "missing: $ref"; return; fi
  local got; got=$(cat "$ref")
  if [ "$got" != "$rev" ]; then
    say FAIL "hf refs/main $label" "got '$got', expected $rev; stop and report, do not update the cache"
    return
  fi
  local snap="$dir/snapshots/$rev"
  if [ ! -d "$snap" ]; then say FAIL "hf snapshot $label" "snapshot folder missing"; return; fi
  local broken=() f
  for f in "$snap"/*; do [ -e "$f" ] || broken+=("$(basename "$f")"); done
  if [ "${#broken[@]}" -gt 0 ]; then
    say FAIL "hf snapshot $label" "dangling links: $(IFS=,; echo "${broken[*]}")"
  else
    say PASS "hf snapshot $label" "rev ${rev:0:8}, files: $(ls "$snap" | tr '\n' ' ')"
  fi
}
check_hf "$HF_CANARY_DIR" "$HF_CANARY_REV" "canary"
check_hf "$HF_QWEN_DIR" "$HF_QWEN_REV" "qwen"
say WARN "canary offline load" "UNKNOWN: whether SALM.from_pretrained completes from this cache offline is only known by loading it (not authorized yet)"

# --- C. Native Parakeet library (Mac: .dylib, Metal backend) -------------------------------------------------------
BIN="$REPO/whisper.cpp/build-shared/bin"
for f in libparakeet.dylib libggml.dylib libggml-base.dylib libggml-cpu.dylib; do
  if [ -e "$BIN/$f" ]; then say PASS "native lib $f" "present"; else say FAIL "native lib $f" "missing in $BIN"; fi
done
if [ -e "$BIN/libggml-metal.dylib" ]; then
  say PASS "native Parakeet backend" "Metal GPU backend available (libggml-metal.dylib) -- unlike the Windows CPU-only build, this is a real GPU path"
else
  say WARN "native Parakeet backend" "no libggml-metal.dylib found; CPU-only, latency numbers will be CPU numbers"
fi

# --- D. Interpreters and packages (metadata only: nothing heavy is imported) ----------------------------------------
pkgs() { # python_bin name1 name2 ...
  local py="$1"; shift
  [ -x "$py" ] || return 1
  "$py" - "$@" <<'PYEOF'
import importlib.metadata as m, sys
for n in sys.argv[1:]:
    try: print(n, m.version(n))
    except Exception: print(n, "MISSING")
PYEOF
}
check_py() { # label python_bin names...
  local label="$1" py="$2"; shift 2
  if [ ! -x "$py" ]; then say FAIL "$label" "interpreter missing: $py"; return; fi
  local out; out=$(pkgs "$py" "$@")
  if echo "$out" | grep -q MISSING; then
    say FAIL "$label" "$(echo "$out" | grep MISSING | tr '\n' '; ')"
  else
    say PASS "$label" "$(echo "$out" | tr '\n' ', ')"
  fi
}
check_py "api python (local_api.py)" "$API_PY" fastapi uvicorn mongomock pymongo httpx
check_py "relay python" "$RELAY_PY" websockets numpy pymongo
check_py "asr venv python" "$ASR_PY" torch nemo_toolkit transformers websockets soundfile numpy huggingface_hub

# --- E. Environment hygiene (names only, never values) --------------------------------------------------------------
LEAK=""
for n in STT_ENV_FILE MONGODB_URI VERCEL_OIDC_TOKEN HF_TOKEN STRIPE_SECRET_KEY CASHFREE_SECRET_KEY RESEND_API_KEY; do
  [ -n "${!n:-}" ] && LEAK="$LEAK $n"
done
if [ -n "$LEAK" ]; then say FAIL "env hygiene" "set:$LEAK"; else say PASS "env hygiene" "no staging/DB/payment/mail/HF-token variables set"; fi
if [ "${HF_HUB_OFFLINE:-}" = "1" ]; then say PASS "offline mode" "HF_HUB_OFFLINE=1"; else say FAIL "offline mode" "HF_HUB_OFFLINE is not 1"; fi
SELF=$(grep -ln "staging_secrets\|\.env\.local\|api\.env" "$LV"/*.sh "$LV"/*.py 2>/dev/null | grep -v "preflight.sh")
if [ -n "$SELF" ]; then say FAIL "scripts avoid secret files" "$SELF"; else say PASS "scripts avoid secret files" "no reference to staging_secrets, api.env or .env.local in start/api/env scripts"; fi

# --- F. Ports and resources -------------------------------------------------------------------------------------------
for p in "$API_PORT" "$RELAY_PORT" "$CANARY_PORT"; do
  OWNER=$(lsof -nP -iTCP:"$p" -sTCP:LISTEN -t 2>/dev/null | head -1)
  if [ -n "$OWNER" ]; then say FAIL "port $p" "already listening (pid $OWNER)"; else say PASS "port $p" "free"; fi
done
# Apple Silicon: GPU uses unified memory, so free system RAM is the relevant figure (no nvidia-smi / discrete VRAM here).
FREE_RAM_GB=$(vm_stat | awk -v ps="$(sysctl -n hw.pagesize)" '/Pages free/ {f=$3} /Pages inactive/ {i=$3} END {gsub("\\.","",f); gsub("\\.","",i); printf "%.1f", (f+i)*ps/1024/1024/1024}')
if awk -v v="$FREE_RAM_GB" 'BEGIN{exit !(v<6)}'; then
  say WARN "free RAM (unified, incl. GPU)" "${FREE_RAM_GB} GB; Canary bf16 (2.5B) needs headroom -- close other apps before loading, same concern as the Windows report"
else
  say PASS "free RAM (unified, incl. GPU)" "${FREE_RAM_GB} GB"
fi
FREE_DISK_GB=$(df -g / | awk 'NR==2 {print $4}')
if [ "$FREE_DISK_GB" -lt 20 ]; then say WARN "free disk" "${FREE_DISK_GB} GB"; else say PASS "free disk" "${FREE_DISK_GB} GB"; fi

# --- G. Gate -----------------------------------------------------------------------------------------------------------
if [ -f "$GATE" ]; then say INFO "owner run gate" "present: $GATE"; else say INFO "owner run gate" "absent: start_local.sh --run will refuse until the owner creates it"; fi

echo
echo "summary: FAIL=$FAIL WARN=$WARN"
[ "$FAIL" -gt 0 ] && exit 1 || exit 0
