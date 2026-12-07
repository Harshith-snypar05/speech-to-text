# Local real-ASR validation environment (prepared, not started)

Windows/PowerShell scripts written on the Windows laptop (RTX 5050). Moved into the repo at `scripts/local_validation/` so the work
can continue elsewhere. They do **not** run on macOS as-is (PowerShell paths, `C:\Python313`, Windows venv layout, a `.dll`
Parakeet build); on the Mac use them as a spec for the same checks. Override the Canary venv interpreter with `ASR_VENV_PY`.
`run/` and `OWNER_AUTHORIZED_MODEL_RUN.txt` are git-ignored. Prepared 2026-12-04 under owner authorization:
setup only; no model loaded, no worker or relay started, no downloads, no installs, no secrets read.

| File | Purpose |
|---|---|
| `validation_env.ps1` | Dot-source. Offline env (HF offline), clears staging/DB/payment/mail/token variables, makes throw-away local secrets, relay settings (native Parakeet v2 live, Canary refiner, 1 stream), diagnostic logs off. Process-local; writes nothing. |
| `preflight.ps1` | Read-only checks (Parakeet v2 size + SHA-256, HF revisions vs manifest, native DLLs, interpreters, env hygiene, ports, GPU/RAM/disk). Exit 1 on any FAIL. |
| `local_api.py` | The real ScriptLiv API on 127.0.0.1:8790 over in-memory mongomock. Refuses to start if `MONGODB_URI` is set or secrets are missing. |
| `start_local.ps1` | Dry run by default. `-Run` refuses unless `OWNER_AUTHORIZED_MODEL_RUN.txt` exists, preflight has no FAIL, and no previous run is recorded. Starts API, Canary worker, relay in that order; waits for readiness. |
| `stop_local.ps1` | Stops only the PIDs recorded by `start_local.ps1`, after checking each still runs the same script. Leaves other processes alone. |
| `cleanup_local.ps1` | Stops the stack and deletes `run\` (logs, pid record). `-WhatIf` previews. Never touches models, caches, dataset or repo. |

## Gate

`OWNER_AUTHORIZED_MODEL_RUN.txt` does not exist. Only the owner creates it, after the separate authorization for model execution.
Until then `start_local.ps1 -Run` refuses.

## Checked on 2026-12-04 (no model run)

- `preflight.ps1`: FAIL=1 (Parakeet v2 file not on this machine yet), WARN=3 (Canary offline load unknown; native Parakeet is CPU-only; free RAM 1.3 GB).
- `start_local.ps1` dry run prints the plan; `-Run` without the gate file refuses before starting anything.
- `local_api.py`: compiled; in-process `/healthz` 200, wrong relay secret rejected 403, no `MONGODB_URI`. No listener was opened.
- NOT exercised: `-Run` path, `stop_local.ps1` with live processes, Canary offline load, relay with native Parakeet, readiness waits.

## Gaps and decisions for the owner

1. Parakeet v2 ggml must be copied from the Mac to `speech-to-text\whisper.cpp\models\ggml-parakeet-tdt-0.6b-v2-q8_0.bin`.
2. Native Parakeet build is CPU-only (`GGML_CUDA=OFF`, no `ggml-cuda.dll`, no `nvcc`). The baseline will measure CPU latency; a CUDA build needs the CUDA Toolkit (an install, not authorized).
3. Free RAM is about 1.3 GB of 15.2 GB. Canary (2.5B, bf16 on an 8 GB GPU) needs other apps closed before loading. GPU is otherwise free (7.9 GB).
4. Canary offline: the cache holds `model.safetensors` + `config.json` for Canary and tokenizer/config only for Qwen3-1.7B. Whether `SALM.from_pretrained` works offline from that is unknown until it is loaded; if it fails the run stops and reports (no fetch).
5. No MongoDB: relay mirror needs `MONGODB_URI`; with an in-memory API database live partials and finals work, saved history and editing of relay output do not. A local MongoDB would be an install or an image pull (not authorized).
6. Web app not scripted: `next dev` auto-loads `scriptliv_web/.env.local`, which holds a `VERCEL_OIDC_TOKEN`. Needs an owner decision (for example moving that file aside during the run).
7. Android reaches the laptop only over loopback via `adb reverse tcp:8772 tcp:8772` and `tcp:8790 tcp:8790`; not configured. No tunnel is started.
8. Retention: the relay keeps audio in memory only and writes no diagnostic logs here. The Canary worker logs each refined transcript (text, not audio) to `run\canary.log`; `cleanup_local.ps1` deletes it.
9. `start_all.sh` is macOS-specific (Homebrew paths, `/bin` venv layout) and reads `staging_secrets`; it is not used on this machine.
