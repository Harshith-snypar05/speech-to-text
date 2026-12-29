# First authorized validation run — Mac, 2026-12-07

Status: real run record. Owner-authorized (chat, 2026-12-07) via `scripts/local_validation_mac/OWNER_AUTHORIZED_MODEL_RUN.txt`.
Branch `pre-asr-readiness` @ `4349155685326828b5935eec39ae4c9cf0a63bce`. Logs preserved at
`scripts/local_validation_mac/run/` (git-ignored) pending further evidence extraction — not deleted yet, per owner
instruction. This document is the first entry in what should become a running baseline log.

## What this is, and is not

This is **one clip, JFK's inaugural address excerpt** (`whisper.cpp/samples/jfk.wav`, 11.0 s, 16 kHz mono PCM16, an
existing tracked repo test asset — not new audio, not customer audio, not Svarah). It proves the pipeline runs
end-to-end, offline, with real inference and real refinement. **It is not a WER study and is not Indian-English
accent evidence.** Treat every number below as "this one clip, this one run," not a population estimate. The real
accuracy/latency baseline this is a precursor to still needs the approved Indian-English dataset (see the Svarah
section below for an unresolved blocker on that).

## Environment

| Item | Value |
|---|---|
| Hardware | Apple M4, arm64, 16 GB unified memory |
| Parakeet backend | Metal GPU (`ggml_metal_init: found device: Apple M4`, `using MTL0 backend`) |
| Parakeet model | `ggml-parakeet-tdt-0.6b-v2-q8_0.bin`, SHA-256 `e6e008e2...99257b` (verified again before this run) |
| Canary model | `nvidia/canary-qwen-2.5b` rev `b1469e1b...`, offline cache, no fetch |
| Qwen3 dependency | `Qwen/Qwen3-1.7B` rev `70d244cc...`, offline cache, no fetch |
| Ports | 18790 (api) / 18772 (relay) / 18781 (canary) — isolated from the live staging stack on 8790/8772, which ran untouched throughout (confirmed by PID + uptime before and after) |
| Database | in-memory `mongomock`, process-local, gone on exit. No `MONGODB_URI`, no Atlas |
| Network | confirmed via `lsof` per-process: each of the three validation processes had exactly one open socket, all `127.0.0.1`. Zero external connections |

## Load (from the Canary worker's own log, `run/canary.log.err`)

- **Canary load time: 96 s**
- **Device: MPS** (Apple GPU via PyTorch)
- **Memory: 5.2 GB** (worker's own self-reported figure at load)
- Parakeet model load: not separately timed this run (relay log doesn't print a load-time delta); model size 658.73 MB confirmed from `relay.log.err`

## Inference + refinement result (real, from `run/e2e_probe.py`'s output this run)

Transcript (Parakeet finals, before refinement):
> "And so, my fellow Americans." / "Ask not" / "What your country can do for you, ask what you can do for your country."

After Canary refinement (3 `refine`-typed messages, one per final):
> "And so my fellow Americans." / "Ask not" / "What your country can do for you ask what you can do for your country"

| Utterance | Audio length | Refine latency |
|---|---|---|
| 1 | 2.9 s | 0.48 s |
| 2 | 2.2 s | 0.29 s |
| 3 | 7.1 s | 2.28 s |

**Qualitative diff, Parakeet-only vs Parakeet+Canary** (word-level, this one clip only):
- Utterance 1: Canary removed a comma ("my fellow Americans." → "my fellow Americans.", comma before "my" dropped). Cosmetic only.
- Utterance 2: identical.
- Utterance 3: Canary removed the comma before "ask". Cosmetic only.

On this one clip, refinement made **punctuation-only changes**, no word-level corrections (there were no recognition
errors for it to fix — Parakeet's raw output already matched the well-known public text of this speech exactly, at
the word level). This says nothing about whether refinement helps on harder audio (accented, noisy, unfamiliar
vocabulary) — that is exactly what the still-pending Indian-English baseline needs to measure.

13 partials, 3 finals, 3 refines, zero errors in either `relay.log.err` or `canary.log.err`. Full logs preserved at
`scripts/local_validation_mac/run/{relay,canary}.log.err` and the probe script itself at `run/e2e_probe.py`.

## Svarah status — contradiction found, not resolved

Two existing docs disagree on whether Svarah access was ever actually authorized:

- `docs/validation/SVARAH_ACCESS_AND_USE.md` (2026-12-04): "not yet authorized for download or processing... gated
  access conditions have not been read or accepted by anyone on this project's behalf."
- `benchmarks/dataset_audit/DATASET_COMPATIBILITY_REPORT.md` (same date): "Measured on the real data (HF access
  granted after login)... Licence CC BY 4.0 (card confirmed after login)."

Not resolved here. Separately, and regardless of that question: **the local Svarah copy (`C:\data\svarah`, parquet,
1.1 GB) exists only on the Windows machine.** This Mac has no local copy. A real Svarah-based WER run cannot happen
on this Mac until (a) the authorization contradiction above is resolved by the owner, and (b) the data (or an
owner-approved subset export) is transferred here, or the WER pipeline is run on the Windows machine instead.

## WER evaluation pipeline

See `scripts/validation/wer_score.py` (new, this session) — a standalone, dependency-free (stdlib only) WER scorer
matching the method in `PHASE0_WER_STUDY_PLAN.md` §6 (normalize, align, `WER = (S+D+I)/N`, aggregate by summing
edits/words not averaging per-file rates). Smoke-tested against this run's own JFK output versus the speech's
well-known public reference text (**not Svarah, not a real accuracy claim** — this only proves the scoring code is
correct; see that script's own header for the full caveat).

## What this unblocks, and what it doesn't

**Unblocked**: the full pipeline (Parakeet load → inference → Canary refine → relay broadcast) is proven to work
end-to-end, offline, on this Mac, with zero errors.

**Still blocked**: a real accuracy/latency baseline needs (1) the Svarah authorization contradiction resolved, (2)
the dataset actually present on a machine this pipeline can reach, (3) owner sign-off to run the 60-clip or full
810-clip set through this same relay.
