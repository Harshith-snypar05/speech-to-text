#!/usr/bin/env bash
# Source this file:  source ./validation_env.sh
# Sets the isolated, offline environment for the CURRENT shell only. Nothing is written to disk,
# nothing is persisted, no env file is read. Secrets below are throw-away values made fresh on each source.
#
# Mac-specific: this machine runs a LIVE staging stack on 8790/8772 (scriptliv.com's real backend).
# Validation therefore defaults to DIFFERENT ports (18790/18772/18781) so it runs fully isolated,
# side by side, without needing to touch or stop the live stack. Override only if you have separately
# confirmed the live stack is stopped.

LV="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$LV/../.." && pwd)"
RUN_DIR="$LV/run"
GATE="$LV/OWNER_AUTHORIZED_MODEL_RUN.txt"

# Interpreters (existing installs; nothing is installed or changed). Mac already has purpose-built venvs,
# unlike the Windows spec's single shared interpreter -- use each for the process it was built for.
API_PY="${API_PY:-$REPO/scriptliv_api/.venv/bin/python3}"      # local_api.py (fastapi, uvicorn, mongomock, pymongo, httpx)
RELAY_PY="${RELAY_PY:-$REPO/stt-compare-venv/bin/python3}"     # parakeet_relay.py (websockets, numpy, pymongo)
ASR_PY="${ASR_VENV_PY:-$REPO/asr_venv/bin/python3}"            # canary_worker.py (torch, nemo_toolkit, transformers)

# Ports, loopback only. Defaulted OFF the live staging ports (8790/8772) -- see header note.
API_PORT="${VALIDATION_API_PORT:-18790}"
RELAY_PORT="${VALIDATION_RELAY_PORT:-18772}"
CANARY_PORT="${VALIDATION_CANARY_PORT:-18781}"

# Expected artifacts (docs/validation/ASR_VALIDATION_MANIFEST.md) -- same manifest the Windows scripts use.
PARAKEET_FILE="$REPO/whisper.cpp/models/ggml-parakeet-tdt-0.6b-v2-q8_0.bin"
PARAKEET_SIZE=658909748
PARAKEET_SHA="e6e008e2456cef5037dbb15f0e3f6c211cc4b6819316014323301d04e799257b"
HF_HUB_DIR="$HOME/.cache/huggingface/hub"
HF_CANARY_DIR="models--nvidia--canary-qwen-2.5b"
HF_CANARY_REV="b1469e1bba1cfe140205529c79c434ca47180960"
HF_QWEN_DIR="models--Qwen--Qwen3-1.7B"
HF_QWEN_REV="70d244cc86ccca08cf5af4e1e306ecf908b1ad5e"

# 1. Remove anything that could carry staging, cloud, payment, mail or database credentials, or point at a real DB.
for n in STT_ENV_FILE MONGODB_URI VERCEL_OIDC_TOKEN HF_TOKEN HUGGING_FACE_HUB_TOKEN \
         SCRIPTLIV_API_URL SCRIPTLIV_RELAY_SECRET SCRIPTLIV_JWT_SECRET \
         STRIPE_SECRET_KEY CASHFREE_APP_ID CASHFREE_SECRET_KEY RESEND_API_KEY SMTP_HOST GMAIL_APP_PASSWORD; do
  unset "$n"
done
for n in $(env | grep -E '^(AWS_|ATLAS_|STAGING_)' | cut -d= -f1); do unset "$n"; done

# 2. Offline model loading: a missing or changed file fails instead of fetching another revision.
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1
export HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1

# 3. Throw-away local secrets (process memory only; relay and local API are started from this same environment).
_new_local_secret() { python3 -c "import secrets; print(secrets.token_hex(24))"; }
export SCRIPTLIV_JWT_SECRET="local-$(_new_local_secret)"
export SCRIPTLIV_RELAY_SECRET="local-$(_new_local_secret)"
export SCRIPTLIV_API_URL="http://127.0.0.1:$API_PORT"
export SCRIPTLIV_API_PORT="$API_PORT"
export SCRIPTLIV_DEV_RETURN_TOKENS=1          # local API hands back verification tokens instead of sending email
export SCRIPTLIV_APP_URL="http://localhost:3100"
export SCRIPTLIV_CORS_ORIGINS="http://localhost:3100,http://127.0.0.1:3100"

# 4. Relay: native Parakeet v2 (STT_ENGINE unset) as the live engine, Canary as the second-pass refiner, one stream at a time.
unset STT_ENGINE
export STT_REFINE_ENGINE=canary
export STT_REFINE_WORKER_URL="ws://127.0.0.1:$CANARY_PORT"
# 2026-12-09: Refiner's default timeout (20.0s) was inherited from an earlier "nemotron" reference model, never
# re-tuned for Canary. This pilot measured mean 0.87s / p95 1.68s per single utterance when it completes -- 10s
# covers that with real margin while freeing a stuck queue slot faster than 20s under the sequential-queueing
# pattern CANARY_REFINEMENT_DESIGN.md documents. Set explicitly here so this rerun actually exercises the new
# STT_REFINE_TIMEOUT_S override (core/refine_config.py), not just leaves it unset/untested.
export STT_REFINE_TIMEOUT_S=10.0
export STT_LISTEN_PORT="$RELAY_PORT"
export RELAY_HOST=127.0.0.1
export STT_MAX_ACTIVE_STREAMS=1
# Flush/scheduler diagnostic logs stay off -- not needed for this validation stack (no scheduling path in use).
unset STT_FLUSH_DIAG_FILE STT_SCHED_LOG_FILE
# 2026-12-09: refine log turned ON (was unconditionally off before). A pilot client can know its own session_id
# and can count its own finals (0-indexed, matching transcript_store's store_seq assignment order) to compute
# the exact job_id ("{session_id}:{store_seq}") the relay now logs for every refine job, including failures --
# see core/refiner.py's _log and docs/validation/CANARY_REFINEMENT_DESIGN.md. This is what makes "Canary
# completed but correctly made no change" distinguishable from "Canary never responded" after a run, which a
# wire-protocol-only client cannot tell apart on its own. File lives under run/ (git-ignored), same handling as
# the Canary worker's own log -- transcript text can appear in it; cleanup_local.sh deletes the folder.
export STT_REFINE_LOG_FILE="$RUN_DIR/refine_outcomes.jsonl"

# 5. Python hygiene for anything started from here.
export PYTHONDONTWRITEBYTECODE=1

echo "validation env set for this shell (offline=1, MONGODB_URI/STT_ENV_FILE cleared, loopback ports $API_PORT/$RELAY_PORT/$CANARY_PORT -- isolated from the live staging ports 8790/8772)"
