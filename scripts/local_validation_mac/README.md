# Local real-ASR validation environment — macOS (prepared, not started)

Mac equivalent of `scripts/local_validation/` (Windows/PowerShell, written on the RTX 5050 laptop). That folder's
scripts don't run on macOS as-is (PowerShell, `C:\Python313`, a `.dll` Parakeet build) — this folder implements the
same checks and the same safety gates for this machine, using its existing Python venvs and the `.dylib` Parakeet
build already compiled here. Prepared 2026-12-07 under owner authorization: setup only; no model loaded, no worker
or relay started, no downloads, no installs, no secrets read.

**Mac-specific difference from the Windows spec, by design:** this machine runs a live staging stack on ports
8790/8772 (scriptliv.com's real backend, PIDs confirmed running during preparation). Rather than requiring that
stack to be stopped, the validation stack here defaults to **different ports — 18790 (api), 18772 (relay), 18781
(canary)** — so it runs fully isolated, side by side, without touching or needing to touch the live stack at all.
Override via `VALIDATION_API_PORT` / `VALIDATION_RELAY_PORT` / `VALIDATION_CANARY_PORT` if you have separately
confirmed the live stack is stopped and want to reuse the original ports.

`run/` and `OWNER_AUTHORIZED_MODEL_RUN.txt` are git-ignored.

| File | Purpose |
|---|---|
| `validation_env.sh` | Source it (`source ./validation_env.sh`). Offline env (HF offline), clears staging/DB/payment/mail/token variables, makes throw-away local secrets, relay settings (native Parakeet v2 live, Canary refiner, 1 stream), diagnostic logs off. Process-local; writes nothing. |
| `preflight.sh` | Read-only checks (Parakeet v2 size + SHA-256, HF revisions vs manifest, native `.dylib`s, interpreters, env hygiene, ports, RAM/disk). Exit 1 on any FAIL. |
| `local_api.py` | The real ScriptLiv API on 127.0.0.1 over in-memory mongomock. Refuses to start if `MONGODB_URI` is set or secrets are missing. Identical logic to the Windows version (pure Python, no OS-specific code). |
| `start_local.sh` | Dry run by default. `--run` refuses unless `OWNER_AUTHORIZED_MODEL_RUN.txt` exists, preflight has no FAIL, and no previous run is recorded. Starts API, Canary worker, relay in that order; waits for readiness. `--no-canary` skips the refiner. |
| `stop_local.sh` | Stops only the PIDs recorded by `start_local.sh`, after checking each still runs the same script. Leaves other processes (including the live staging stack) alone. |
| `cleanup_local.sh` | Stops the stack and deletes `run/` (logs, pid record). `--dry-run` previews. Never touches models, caches, dataset or repo. |

## Gate

`OWNER_AUTHORIZED_MODEL_RUN.txt` does not exist. Only the owner creates it, after the separate authorization for
model execution. Until then `start_local.sh --run` refuses.

## Checked on 2026-12-07 (no model run, no process started, no network beyond loopback checks)

- Hardware: Apple M4, arm64, 16 GB RAM (~1.1 GB free at inspection — tight, same concern the Windows report raised
  for Canary; close other apps before any real run), ~15 GB free disk, Metal GPU (unified memory, no discrete
  VRAM — the Windows script's `nvidia-smi` check doesn't translate; free-RAM is the relevant figure here since GPU
  and system memory are shared on Apple Silicon).
- Native Parakeet build: **already compiled on this Mac**, with Metal GPU support (`libggml-metal.dylib` present) —
  unlike the Windows machine's CPU-only build (`GGML_CUDA=OFF`), this is a real GPU-accelerated path.
- Parakeet v2 model file: already verified in place at `whisper.cpp/models/ggml-parakeet-tdt-0.6b-v2-q8_0.bin`,
  658,909,748 bytes, SHA-256 `e6e008e2...99257b` — matches the manifest exactly (re-verified again during this prep).
- Hugging Face cache: **both Canary and Qwen3 are already cached on this Mac at the exact manifest revisions**
  (`refs/main` matches `b1469e1b...` and `70d244cc...` respectively), with no dangling snapshot symlinks found. This
  is further along than the Windows machine was at the same point (Canary had `model.safetensors`, but Qwen3 was
  tokenizer/config only there — both are fully present here).
- Python venvs: three existing, purpose-built venvs used (not one shared interpreter, unlike the Windows spec) —
  `scriptliv_api/.venv` (api), `stt-compare-venv` (relay), `asr_venv` (Canary). All required packages for each
  process are present (checked via `importlib.metadata`, nothing imported or loaded).
- Port collision found and designed around: 8790 and 8772 are occupied by the live staging stack right now
  (`run_staging.py`, `parakeet_relay.py`). Validation defaults to 18790/18772/18781 instead (see above) — confirmed
  free at inspection time.
- `preflight.sh` (dry, `--skip-hash` not used): ran clean except for the two expected items — Canary offline-load
  outcome is genuinely unknown until actually loaded (not authorized), and free RAM is a WARN at current usage.
- `start_local.sh` (no `--run`): prints the plan correctly, starts nothing.
- Syntax: all `.sh` files pass `bash -n`.

## Gaps and decisions for the owner

1. Free RAM is ~1.1 GB of 16 GB at the time of this check. Canary (2.5B, loaded via `SALM.from_pretrained`) will need
   headroom — close other apps before any real run, same as the Windows report's concern.
2. Native Parakeet here is Metal-accelerated (better than the Windows CPU-only build), but this has never actually
   been exercised through `parakeet_relay.py` in this validation harness — only confirmed the library files exist.
3. Whether `SALM.from_pretrained` actually completes offline from this cache is unknown until loaded (not
   authorized). Same open question as on Windows, now with a fully-cached Qwen3 snapshot instead of a partial one.
4. No MongoDB: same as Windows — the relay's Mongo mirror needs `MONGODB_URI`; with the in-memory API database,
   live partials/finals work, saved history and editing do not. A local MongoDB would be an install (not authorized).
5. Web app not scripted here either — `next dev` auto-loads `scriptliv_web/.env.local` (holds a `VERCEL_OIDC_TOKEN`
   on this machine too, per earlier session history). Needs an owner decision if the web UI is wanted during a run.
6. Android: not addressed by this script set (no `adb reverse` configured). Out of scope for a backend-only validation.
7. `start_all.sh` is confirmed to read `staging_secrets/api.env` and is not used here, per instruction.
8. The live staging stack (ports 8790/8772) was running throughout this preparation and was never touched, stopped,
   or interacted with.
