# Next Benchmark Plan (proposal only, NOT run, awaiting owner approval)

Audit date: 2026-11-28. Nothing in this plan has been executed. Running it needs explicit owner approval, a small code change (see "Prerequisites"), and AWS spend (estimated below).

## 1. Question this experiment answers

Does running two independent Parakeet processes (each with its own model instance and half the threads) on the same 4 vCPU task give more concurrent speakers at acceptable latency than one process with all 4 threads?

Why this one: the audit's most likely bottleneck is serialized inference through one worker thread (`ThreadPoolExecutor(max_workers=1)` in `parakeet_native_engine.py`) with partial re-decoding of a growing buffer. A thread pool larger than 1 cannot help on one model context; ggml parallelizes inside a single call, not across calls. Independent model instances are the only no-redesign route to inference parallelism. This is a hypothesis, NOT TESTED.

## 2. Feasibility assessment

| Question | Finding | Label |
|---|---|---|
| Can the relay run as 2 processes on one host? | Yes. Port is `STT_LISTEN_PORT`; each process loads its own model; no shared state needed for the benchmark. | VERIFIED (code) |
| Does the library allow independent contexts? | Each process has its own `_ctx` by construction. Per-session state API (`parakeet_init_state`, `*_with_state`) also exists in `parakeet.h` but is not used by the relay (the code comment says not implemented). Not needed for this experiment. | VERIFIED (code) |
| Thread control | `parakeet_full_default_params` sets `n_threads = min(4, hardware_concurrency)`. The Python wrapper never overrides it. Two processes on 4 vCPU would each default to 4 threads, an 8-thread oversubscription. To control threads either (a) add an env var such as `STT_N_THREADS` read in `_transcribe_sync` (small code change, needs approval) or (b) restrict CPU visible to each process with `taskset`/cpuset so `hardware_concurrency` returns 2 (works only if libstdc++/glibc derive the count from the affinity mask; UNVERIFIED, must be proven in a 1-minute check inside the task before the run). | Code VERIFIED; option (b) UNKNOWN |
| Memory | About 0.7 to 1.0 GB RSS per process measured on a dev machine. Two processes about 2 GB; 8 GB task is sufficient. If ggml memory-maps the weights the page cache is shared, which would reduce this; UNKNOWN. | Dev MEASURED, Fargate UNKNOWN |
| Session routing | The `SessionRegistry` is in-process. Speaker and viewers of a session must hit the same process. For the benchmark, the load generator can pin each stream to a process by session id hash (client-side). For production a router is needed (path or query based; `combined_proxy.py` is an existing proxy that could be extended; not evaluated). | Benchmark feasible; production routing NOT designed |
| Isolation risks | A native crash in one process only drops its sessions; CPU contention between processes (shared L2/L3, hyperthreads: a Fargate vCPU is a hyperthread); billing and transcript stores are per process and use session ids, so no cross-process double billing as long as one session maps to one process. | CODE-LEVEL |
| Overall | Feasible with one small change (thread-count env var) or an affinity trick that must first be verified. | PARTIALLY VERIFIED |

## 3. Design

Task: Fargate 4 vCPU / 8 GB ($0.2368/hr, Sydney list). This also tests the untested 4 vCPU / 8 GB config for free (memory is not the limit).

Layouts run sequentially in the same task to avoid cold-start twice:

| Layout | Processes | Threads each | Notes |
|---|---|---|---|
| A (baseline) | 1 | 4 | Current production-like behaviour |
| B | 2 | 2 | Sessions split evenly by hash |
| C (control, optional) | 2 | 4 | Shows the oversubscription penalty (explains why thread control matters) |

Speaker levels: 1, 2, 3, 4 concurrent speakers (stop at 4; the earlier run showed 4 already falls behind on A). 3 rounds each. Warm-up of 2 streams per process.

Audio: real multi-speaker audio if the owner can provide it (distinct voices, natural pauses, 2 to 5 minute clips). Fallback: concatenated LibriSpeech-style clips with 0.5 to 2 s pauses, not the repeated 11 s `jfk.wav`. Use different clips per speaker.

Load generator: keep it off the measured CPU if possible (a separate small Fargate task or the owner's machine over the internet would add network noise; a separate task in the same VPC with a private IP is cleanest and costs about $0.04/hr for 1 vCPU / 2 GB).

## 4. Metrics (corrected)

- Per utterance, with ground-truth boundaries: time from first audible sample to first partial, to first word, and to final; flush-to-final using the correct flush time `min(speech_end + hang, speech_start + 8 s)`. Never publish negative values without root cause.
- Relay side: scheduler JSONL (`STT_SCHED_LOG_FILE`) for queue wait, inference time, `n_samples`, RTF; flush diagnostics outcomes; count of `FinalExpired`.
- Process side: per-second CPU (per process), RSS, thread count, run-queue length.
- Outcome: missing finals, extra finals, `server_busy`, transport errors, wall time versus audio time.
- Accuracy guard: WER on the same clips for layouts A and B (output should be identical for the same audio; detect any regression).

## 5. Pass / fail criteria

Define before running, so the result is not tuned afterwards:

- Capacity is the highest N where: 0 missing finals, wall time within 5% of audio time, p95 first-word at most 2.5 s, p95 final latency at most 3 s (owner to confirm these thresholds).
- Two-process layout is worth pursuing if B supports at least one more speaker than A at the same thresholds, or equal speakers at clearly lower p95.
- If B is no better than A, stop; consider reducing partial decode cost instead.

## 6. Prerequisites that need approval

1. Code: env-controlled `n_threads` in `parakeet_native_engine.py` (or proven affinity method). Optional additive timestamps in the transcript message (server send time, utterance id) for instrumentation.
2. Harness: corrected `bench.py` (ground-truth boundaries, correct metrics, multi-process targeting, per-second resource sampler).
3. Task definition: new revision(s) for 4 vCPU / 8 GB with `STT_SCHED_LOG_FILE`, plus sidecar or second task for the load generator. Billing env left unset (as before) so no production data is touched.
4. Data: owner decision on multi-speaker audio.

## 7. Cost estimate

| Item | Estimate |
|---|---|
| Cold start (image pull, 638 MiB download, model load) | about 5 to 8 min at $0.2368/hr, about $0.03 |
| Layouts A, B, C at 4 levels, 3 rounds, about 3 to 5 min each plus warm-ups | about 20 to 30 min, about $0.08 to $0.12 |
| Load generator task (1 vCPU / 2 GB) for 45 min | about $0.03 |
| Re-runs and debugging buffer (3x) | about $0.50 |
| S3/ECR/log storage | negligible |
| Estimated total | $0.30 to $1.00; hard cap proposed at $2.00 with a 60-minute task timeout |

This is far inside the owner's limits ($15 experiment ceiling, preserve $75, reserve $10). Delete the tasks at the end; leave S3 artifacts unless told otherwise.

## 8. Risks and stop conditions

- Stop immediately on errors that repeat twice, on any unexpected charge line, or at 60 minutes.
- Memory-mapped model sharing could make the two-process memory figure look better than a standalone case; report both RSS and PSS if available.
- Fargate vCPUs are hyperthreads; results apply to this instance family only.
- Single run-to-run variance is unknown. Run the baseline layout A twice to estimate noise before concluding.
- The benchmark does not cover network latency to real devices, mobile reconnects, or client render time.

## 9. Not part of this experiment

Partial-cycle redesign, model change, GPU, Graviton, ALB changes, autoscaling, session-affinity routing implementation. Each is a separate decision.
