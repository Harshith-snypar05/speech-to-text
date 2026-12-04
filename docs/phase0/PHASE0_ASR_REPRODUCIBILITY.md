# Phase 0 — ASR reproducibility audit

Status: DRAFT (first committed in `0adae4f`). Baseline `reliability-refactor` @ `a46c582`. Date 2026-12-03. Read-only: nothing was launched, built or downloaded.
Question: can the customer-facing ASR path be reproduced from tracked repo contents?

**Short answer.** The Parakeet in-process path can be rebuilt from tracked files plus two external artefacts (the whisper.cpp fork and the model file), but neither is pinned. The EOU 120M streaming worker and the Nemotron refinement worker **cannot be rebuilt from git**: their server source (`asr_worker/stream_worker.py`) is not in the repo and was never committed on any branch. **Update 2026-12-03: a copy was located outside the repo** (section 7). It is not tracked, not pinned and its match with what staging ran is not proven. Which path real customers use is itself contradicted by the docs.

## 1. What is tracked and what is not

| Component | Tracked? | Evidence |
|---|---|---|
| Relay (`relays_phase7c/`), incl. `engines/parakeet_native_engine.py` and `engines/streaming_worker_engine.py` | Yes | `git ls-files` |
| Relay `Dockerfile`, `requirements.txt` | Yes | CPU-only build; `requirements.txt` lists `websockets`, `numpy`, `pytest`, `pytest-asyncio`, `pymongo>=4.6`, `mongomock>=4.1` (added in `38ddb65`; the relay tests import it), with no exact version pins |
| `whisper.cpp/` (native Parakeet library) | **No, gitignored** (`.gitignore:3`). `origin` is `ggml-org/whisper.cpp` (true upstream), local HEAD `231638a` ("devops: add -DGGML_NATIVE=OFF", 2026-10-19), clean working tree. **Update 2026-12-04:** confirmed via GitHub API that `Harshith-snypar05/whisper.cpp` is a real fork (`fork: true`, `parent: ggml-org/whisper.cpp`) whose HEAD is this exact same commit (`compare` API: `identical`, ahead 0, behind 0) — see `PHASE0_DECISION_REGISTER.md` N-05 for the full method | `git check-ignore`, `git -C whisper.cpp`; GitHub API (2026-12-04) |
| Parakeet model `ggml-parakeet-tdt-0.6b-v2-q8_0.bin` (about 669 MB) | **No.** Path fixed in `parakeet_relay.py:84`; runbook says copy it onto the server by hand. No checksum or source URL was recorded in the repo. A converter exists in the fork (`models/convert-parakeet-to-ggml.py`). **Update 2026-12-04, three facts kept separate, not conflated:** (1) **Checksum obtained, computed directly on the Mac dev machine** (`shasum -a 256`, read-only, no model loaded or run): SHA-256 `e6e008e2456cef5037dbb15f0e3f6c211cc4b6819316014323301d04e799257b`, size 658,909,748 bytes, modified 2026-11-15 13:22:23 — this is a read of the file as it exists now, not a provenance claim. (2) **Not yet recorded in any committed file** — this edit is the first place it appears in `docs/`; `parakeet_relay.py:84` and the runbook still have no checksum. (3) **Original download source and conversion history remain unknown** — whether this exact file came from a prebuilt download or a local run of the fork's `convert-parakeet-to-ggml.py` was not established; nobody has confirmed which | grep, runbook §2; `shasum -a 256` (2026-12-04) |
| `asr_worker/canary_worker.py` (Canary-Qwen-2.5B second-pass worker) | Yes | `git ls-files` |
| `asr_worker/stream_worker.py` (EOU 120M and Nemotron worker server) | **No. Never in git history** (`git log --all -- '*stream_worker*'` is empty). A copy exists untracked at `C:\Users\sriha\snypar\stt\asr_worker\stream_worker.py`, outside the repo (section 7) | git, filesystem |
| `asr_venv` (Python environment for the workers: torch cu128, NeMo, peft) | **No** (gitignored), and no requirements or lock file for it. The venv itself exists beside the repo at `stt\asr_venv`; key package versions are recorded in section 7 | `ls`, grep, `dist-info` |
| EOU 120M and Nemotron model checkpoints | Not recorded in tracked docs, but named in code: `streaming_worker_engine.py` `MODELS` (tracked) and the located worker both map `eou120m` to `nvidia/parakeet_realtime_eou_120m-v1`, `nemotron` to `nvidia/nemotron-speech-streaming-en-0.6b`, `nemotron35` to `nvidia/nemotron-3.5-asr-streaming-0.6b`. No revision is pinned: weights are fetched at first start via `from_pretrained` | grep, file read |
| Launch commands | Partly: Parakeet default is `python parakeet_relay.py` in the Dockerfile; the staging launcher `benchmarks/results/phase7d/start_platform_relay.py` sets `STT_ENGINE=eou120m` and `STT_REFINE_ENGINE=nemotron`. Worker launch commands appear only in docs (`stream_worker.py --port 8780` / `8781`; `canary_worker.py --port 8781`) | docs, launcher |

CI (`.github/workflows/ci.yml`, `images` job) fetched `Harshith-snypar05/whisper.cpp` with no `ref:`, so it built whatever the fork's default branch was that day, not necessarily `231638a`. The build itself does work in CI: the `images` job built the relay image successfully in runs 47149890445 and 47156416179. **Update 2026-12-04:** a pin (`ref: 231638a0717b7822784297e5980965ffcec05810`) is implemented in the working tree, owner-approved, but not yet committed or pushed — this gap is not yet closed in the pushed state of this repo.

## 2. Which path do customers use? The docs disagree

| Source | Statement |
|---|---|
| `docs/SCRIPTLIV_BACKEND.md` §2, §4, §5 | Deployed engine is Parakeet TDT 0.6B v2 in-process; the EOU120M + Nemotron pair is an "alternate architecture, not deployed"; no worker process runs in that environment |
| `docs/SCRIPTLIV_PLATFORM.md` | "Customer sessions need a streaming engine (`STT_ENGINE` not `parakeet`)"; second pass is Nemotron on :8781 |
| `docs/SCRIPTLIV_COMPLETE_BUILD.md` | Lists EOU on :8780 and Nemotron on :8781 as components; capacity cap measured on one GPU laptop |
| `docs/PRODUCTION_RUNBOOK.md` §12 | Live engine stays Parakeet; the second pass is **Canary-Qwen-2.5B** on :8781 (`STT_REFINE_ENGINE=canary`), "tested 2026-11-17 against the real worker with a stand-in live engine, not with the real Parakeet engine" |
| `start_platform_relay.py` (staging launcher) | Defaults `STT_ENGINE=eou120m`, `STT_REFINE_ENGINE=nemotron` |
| `deploy/` | Sets no `STT_ENGINE`; a deployment from these files runs the Parakeet default with no refinement |

So there are at least three candidate "customer paths" (Parakeet alone; EOU + Nemotron; Parakeet + Canary refine) and port 8781 is claimed by two different refinement workers. Nothing is deployed in production (`AWS_INFRASTRUCTURE_AUDIT.md`: no production stack). The staging path ran on a Windows laptop (NeMo logs under `benchmarks/results/tail_hold/` show `Lib\site-packages` paths and NeMo 2026-11-10 timestamps).

## 3. Reproducibility verdict per path

| Path | Verdict | What blocks it |
|---|---|---|
| Parakeet in-process (the benchmarked path) | **Partly reproducible** | whisper.cpp fork pin resolved and implemented locally 2026-12-04 (not yet committed/pushed, N-05); model file untracked, checksum now obtained but not yet committed, source/conversion history unknown (§1); relay Python deps unpinned |
| Parakeet + Canary-Qwen refine | **Partly reproducible** | Worker source tracked, but the NeMo/torch/peft environment is not pinned or recorded; needs an NVIDIA GPU; not tested with the real live engine (runbook) |
| EOU 120M streaming + Nemotron refine | **Not reproducible from git; source now located, untracked** | Worker source exists only outside the repo and is not tracked; no environment lock file; model revisions unpinned; the located file lacks the `multitalker` key the relay advertises; which version staging actually ran is unproven (section 7) |

## 4. Skipped relay tests (13), VERIFIED reasons

They need `parakeet.dll`, the 669 MB model, the JFK sample or fixtures (`test_engines.py:57`; `test_phase7_asr.py:171, 184, 235, 242`). So CI never exercises the native ASR path; the relay suite proves the plumbing, not recognition.

## 5. What would make it reproducible (proposals, none executed)

All of these need owner approval; items 1, 2 and 6 touch files or CI and are Phase 1 work, so they are listed here, not done.
1. ~~Locate `stream_worker.py`~~ **Located 2026-12-03** (section 7); secrets review of the file: none found. Still needed, and requiring separate approval because it changes the repo: bring it under version control (copy into `asr_worker/`), after the owner confirms it is the version staging ran.
2. Export the exact `asr_venv` package set (`pip freeze`, CUDA and driver versions) into a tracked lock file; record each model's Hugging Face id and revision.
3. Record a SHA-256 for the Parakeet model file, its source and the conversion command, in a tracked `MODELS.md`. Do not commit the binary.
4. Pin the whisper.cpp commit (submodule or `ref:` in CI) to the commit the benchmark used. The benchmark image used the Dockerfile above; which whisper.cpp commit went into the pushed ECR image is not recorded (UNVERIFIED).
5. Pin relay Python dependencies (generated lock file).
6. Write one document naming the launch commands, ports, environment variables and models for each approved path, and mark every other path "not supported".
7. After the owner chooses a path in ADR-004, rerun the benchmark harness against that exact path (a separate approval because it uses compute).

## 6. Open owner questions

- Which engine do you intend customers to hit at launch: Parakeet alone, EOU + Nemotron, or Parakeet + Canary?
- ~~Does `stream_worker.py` exist on the staging laptop?~~ Yes (section 7). **Still open:** is that the version staging ran, and may it be added to the repo (separate approval, Phase 1 style change)?
- Which whisper.cpp commit and which model file produced the benchmark numbers?

## 7. `stream_worker.py` located (read-only inspection, 2026-12-03)

Nothing was run, started, copied or modified. The file was read in full and file metadata was listed. No credentials were read.

**Where.** `C:\Users\sriha\snypar\stt\asr_worker\stream_worker.py`. This is the **parent folder of the repo**, not `speech-to-text\asr_worker\`. The repo-tracked `asr_worker/` holds only `canary_worker.py`. The parent folder is not a git repository (`.git` absent), so the file has no version history anywhere.

| Fact | Value | Label |
|---|---|---|
| Size / lines | 12,012 bytes, 283 lines | VERIFIED |
| SHA-256 | `EA4A96EDB0E10D8FC5B1EB052848EF938E0D290DD712038EB40C3FBE13DBF922` | VERIFIED |
| Last modified | 2026-11-10 14:25:23 (local), about 3 h before the initial repo commit `2acf930` (2026-11-10 17:46 +0530) | VERIFIED |
| Compiled cache | `__pycache__\stream_worker.cpython-311.pyc` exists; the `__pycache__` folder was last changed 2026-11-10 00:04, earlier than the source's 14:25 modification time, so the source was edited after the last compile (inference from folder time) | VERIFIED (existence); INFERENCE (ordering) |
| Siblings in the same folder | `canary_worker.py` (older copy), `dbg.py`, `dbg2.py`, `probe_model.py`, `test_client.py` (scratch and probe scripts, untracked) | VERIFIED |
| Secrets review | Read whole file: no keys, tokens, URLs with credentials or connection strings. Env vars read: `STT_WORKER_TRACE`, `STT_ATT_CONTEXT`. Binds `127.0.0.1` only | VERIFIED (read) |

**What it is.** A NeMo cache-aware streaming ASR server (torch + NeMo) over a localhost websocket, default port 8780 (`--port`, `--preload`). One loaded model per key, one encoder-cache per connection, 80-160 ms chunks. Protocol: in `{"type":"start","model":key}`, binary PCM16 mono 16 kHz, `{"type":"flush"}`; out `ready`, `partial`, `final`, `error`. It matches `StreamingWorkerEngine` in the relay (checked line by line against `streaming_worker_engine.py`). A second instance on :8781 serves the refiner, which is why the docs name port 8781 twice: it is a launch choice (`stream_worker.py --port 8781` with `nemotron`, or `canary_worker.py --port 8781`), not one fixed worker.

**Models it can load** (`MODELS` in the file): `eou120m` = `nvidia/parakeet_realtime_eou_120m-v1`, `nemotron` = `nvidia/nemotron-speech-streaming-en-0.6b`, `nemotron35` = `nvidia/nemotron-3.5-asr-streaming-0.6b`. Weights download at first start from Hugging Face, with no revision pinned and no checksum.

**Environment found at `stt\asr_venv`** (read from `dist-info` folders and `pyvenv.cfg`, nothing executed): CPython 3.11 (uv-managed), `torch 2.11.0+cu128`, `torchaudio 2.11.0+cu128`, `nemo_toolkit 3.0.0`, `lightning 2.4.0`, `transformers 5.22.2`, `numpy 2.4.6`, `websockets 17.4`, `onnx 1.23.2`, `librosa 0.11.0`, `soundfile 0.14.0`, `huggingface_hub 2.4.0`. This is a point-in-time listing, not a lock file. CUDA driver version and GPU model are not recorded here.

**Findings that matter for reproducibility**
1. **Not under version control anywhere.** The only copy sits outside the repo in an untracked folder. One disk failure or an accidental delete loses the streaming path.
2. **Version mismatch with the relay (UNVERIFIED cause).** The relay advertises `multitalker` (`nvidia/multitalker-parakeet-streaming-0.6b-v1`) in `streaming_worker_engine.py` `MODELS`, and a comment in `parakeet_relay.py:92` says `multitalker` is "served by asr_worker/stream_worker.py". The located file has no `multitalker` entry and would answer `unknown model multitalker`. The relay entry has existed since the initial commit. Either the located file is an older version than the one that served that model, or `multitalker` was never actually supported. The owner must say which.
3. **Timestamp ordering.** The source is dated before the initial commit, while the benchmark and readiness docs (2026-11-10 to 2026-11-17) describe later behaviour (keepalive pings disabled on the server side, `STT_WORKER_TRACE` diagnostics). The file does contain both (`ping_interval=None`, trace hooks), so it is consistent with the docs. It does not prove it is byte-identical to what ran during the benchmarks.
4. **`canary_worker.py` copies differ.** The parent-folder copy (2026-11-17 18:52) differs from the tracked one: the tracked version adds device selection (CUDA, then Apple MPS, then CPU) and a memory log line. The tracked file is the newer one. The parent copy should not be used.
5. **No worker is running now.** At inspection time nothing listened on 8772, 8780, 8781 or 8790, and no ASR worker process existed. So "what staging runs today" cannot be observed; it can only be inferred from the files.
6. **Launch scripts still missing.** No tracked or located script starts `stream_worker.py` with its arguments; the docs give only `stream_worker.py --port 8780` / `8781`.

**Status of the EOU 120M + Nemotron path:** source located, secrets-clean, protocol-compatible with the relay, but untracked, unpinned and not shown to be the version that produced any benchmark or the version a customer path would use. Customer path choice remains an owner decision (D-09, N-07). No change to the repo has been made; adding the file to `asr_worker/` needs separate approval.

## Addendum 2026-12-03 (read-only; nothing run, nothing added to the repo)

**Corrections and additions to the findings above**
- **Staging identity stays UNVERIFIED.** The compiled cache next to the located worker records an earlier source of 10,541 bytes (timestamp 11-10 00:04). The file now present is 12,012 bytes (11-10 14:25), SHA-256 `EA4A96ED...F922`. The `tail_hold` `worker.log` starts at 08:45, so the file changed after that compile and cannot be tied to the log. This refines finding 3: the file is consistent with the docs but is not shown to be the version that produced any benchmark.
- **`multitalker` is advertised configuration only.** The relay lists it in `MODELS` and a comment names the worker, but the located worker has no such entry and would answer `unknown model multitalker`. Treat it as unsupported until the owner shows otherwise. This narrows finding 2 (an older worker is no longer the only explanation, but it remains possible).

**Native ASR test coverage (N-11)**
- 13 relay skips is the reported local count: 1 in the CLI tests and 12 in `test_phase7_asr`.
- 15 CI skips is INFERRED only. CI logs were not read for it.
- The local pass or fail of the 2 native `test_engines` model-loading tests is UNKNOWN; they were not run.
- The fixture WAV files were never committed to Git and are absent locally.
- Phase 0 treatment: record the gap and use a manual pre-release gate. Fixture regeneration and running the 2 native tests are not approved.

**Offline comparison plan (approved as a plan only; nothing has been run)**
Running models or benchmarks, installing or changing dependencies, buying a dataset or any other spend, and adding the worker to Git are NOT approved. Read-only reuse of `asr_venv` is approved in principle. Conditions on the plan:
1. The Svarah first pass measures accent accuracy only. It makes no claim about noise, vocabulary or Android-microphone behaviour.
2. All arms use the same fixed manifest, references and text normalization.
3. EOU and Nemotron results must cite the worker SHA `EA4A96ED...F922` and state that the staging identity is unverified.
4. Latency is reported from audio submission and, separately, from audio capture. The two are never mixed.
