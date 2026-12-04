# ScriptLiv real-ASR validation manifest

**Status: validation versions only. These are NOT production deployment pins.**

This file records the exact model artifacts to use for the local real-speech validation of the Parakeet + Canary
pipeline (web and Android). It exists so that a validation result can be tied to the precise bytes that produced it.
A production deployment pin is a separate decision, made after validation, with its own supply-chain review
(source, license, checksum, mirror, rollback). Nothing here changes model-loading code; the code still resolves models
by name as before, so the cache contents below are what a validation run will actually load.

Date recorded: 2026-12-04. Owner decision: records the revisions approved for validation (owner decision 5).

## Artifacts

| Role | Artifact | Version | Integrity |
|---|---|---|---|
| Live engine (first pass) | `ggml-parakeet-tdt-0.6b-v2-q8_0.bin` (whisper.cpp ggml, Parakeet TDT 0.6B v2, q8_0) | file as copied from the Mac build machine | SHA-256 `e6e008e2456cef5037dbb15f0e3f6c211cc4b6819316014323301d04e799257b`, 658,909,748 bytes |
| Refinement engine | `nvidia/canary-qwen-2.5b` (Hugging Face) | revision `b1469e1bba1cfe140205529c79c434ca47180960` | Hugging Face commit id |
| Refinement dependency | `Qwen/Qwen3-1.7B` (Hugging Face), loaded by Canary | revision `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e` | Hugging Face commit id |

Expected location of the Parakeet file: `whisper.cpp/models/ggml-parakeet-tdt-0.6b-v2-q8_0.bin` (the path the relay
uses, `MODEL` in `relays_phase7c/parakeet_relay.py`).

## Rules for a validation run

1. **Parakeet file.** Verify before use: the SHA-256 and the byte size above must both match. On a mismatch the run does
   not start; do not substitute another file. The v3 file (`ggml-parakeet-tdt-0.6b-v3-q8_0.bin`, 668,757,119 bytes)
   is a different model (multilingual) and is not an acceptable stand-in. Do not convert one model into the other.
   Check on Windows: `Get-FileHash -Algorithm SHA256 <path>`; on macOS or Linux: `shasum -a 256 <path>`.
2. **Hugging Face revisions.** The two revisions above are what the local Hugging Face cache holds today
   (`models--nvidia--canary-qwen-2.5b/snapshots/b1469e1b...`, `models--Qwen--Qwen3-1.7B/snapshots/70d244cc...`).
   Before a run, confirm the cache `refs/main` of each still names the revision above. If it names something else, stop and
   report; do not update the cache as part of a validation run.
3. **No network during validation.** Run with `HF_HUB_OFFLINE=1` so a missing or changed file fails instead of
   silently fetching a different revision.
4. **Record results against this manifest.** Every validation report states the manifest date and the three
   identifiers above, plus the hardware, engine settings (`STT_ENGINE`, `STT_REFINE_ENGINE`) and the dataset revision.

## What this manifest does not cover

- **Production pins.** Not decided. Before production the Canary and Qwen revisions need to be mirrored, or loaded with an
  explicit `revision=` argument, and the Parakeet file needs a published checksum next to wherever it is stored.
  Today the Canary worker resolves `nvidia/canary-qwen-2.5b` and `Qwen/Qwen3-1.7B` by name; with a warm cache and offline mode
  that is the cached revision above, but without those it would fetch whatever is current.
- **Licenses.** Model and dataset license review is a separate step (see the Svarah note in
  `benchmarks/dataset_audit/DATASET_COMPATIBILITY_REPORT.md`).
- **Mixed-version rollout.** Out of scope for local validation; tracked separately (generation fencing).
