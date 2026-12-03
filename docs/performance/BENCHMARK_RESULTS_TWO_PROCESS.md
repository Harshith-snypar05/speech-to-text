# Two-Process Parakeet Benchmark: Results

Run date: 2026-11-28 (task stopped 06:36 UTC, about 41 min after start). Benchmark-only. No production relay code, billing, database or deployment configuration was changed.

Evidence labels: VERIFIED (measured in this run), PARTIALLY VERIFIED, ESTIMATED, UNKNOWN, NOT TESTED.

## 1. Question and answer

> Can two Parakeet inference processes improve ScriptLiv's concurrent-speaker capacity on a 4-vCPU machine without losing transcripts or increasing latency?

**Answer: no, not on this evidence.** Two processes with 2 threads each (layout B) were no better than one process with 4 threads (layout A) at any speaker count, and were worse from N=2 upward. B also lost final transcripts at N=3 and N=4, which A never did. Two processes without thread control (layout C) lost almost every final once N reached 2 or more. (VERIFIED, with the sample-size caveats in section 6.)

**No layout met the provisional acceptance criteria at any speaker count, not even at N=1.** The provisional thresholds are stricter than what this setup delivers for a single speaker, so "capacity" under them is zero for every layout. The relative comparison (B vs A) is still valid. The absolute thresholds need a decision (section 8).

## 2. Setup (VERIFIED)

| Item | Value |
|---|---|
| Task | Fargate 4 vCPU / 8 GB, ap-southeast-2, task def `scriptliv-bench2-4v8g:1`, one task, image `scriptliv-relay:latest` |
| CPU | Intel Xeon Platinum 8259CL @ 2.5 GHz; `os.cpu_count()` = 4, affinity = 4, no cgroup `cpu.max` quota |
| Library default `n_threads` on Fargate | 4 (matches the code reading in the audit) |
| Relay | Production `parakeet_relay.py` unchanged, launched through `bench_relay.py`, which sets `n_threads` in-process only |
| Load generator | Same task (loopback), real `UtteranceBuffer` replay for ground-truth flush times, chunks sent at real time (0.1 s) |
| Layouts | A = 1 proc x 4 threads; B = 2 procs x 2 threads; A-rep = repeat of A (noise estimate); C = 2 procs x 4 threads (oversubscription control) |
| Levels | N = 1, 2, 3, 4 concurrent speakers. Streams pinned client-side to process `j % P` |
| Audio | `jfk.wav` (11 s, 3 rounds per level) and 4 real-speech streams built from Svarah corpus clips (Indian-accented English; 2 clips of 8 to 12 s each, 22 to 23 s per stream, 23.4 to 24.7 s sent including the 1.5 s tail; 2 rounds per level) |
| Run length | 2390 s of benchmark, task stopped itself with exit 0. Task wall time about 41 min |
| Cost | ESTIMATED about $0.16 (41 min x $0.2368/hr; public IPv4 and log ingestion not itemised). Limits were $2 and 60 min |

Measurement fixes versus the audit's old harness: flush time comes from the real `UtteranceBuffer` replay, latency is measured from actual client send times, and finals are matched to a solo reference run in order. Negative latencies: 0 in every summary inspected.

## 3. Acceptance criteria (provisional, owner-approved, not product SLAs)

1. Zero missing final transcripts
2. Processing wall time no more than 5% above audio duration (last final arrival minus start, versus audio sent including a 1.5 s tail)
3. p95 first-word latency at most 2.5 s
4. p95 final-transcript latency at most 3 s (flush trigger to final arrival)

## 4. Results

Format: `first-word p50/p95 s | final p50/p95 s | max wall ratio | mean CPU cores | missing finals / expected`.
Sample sizes: jfk N=1..4 gives 9/18/27/36 finals per layout; real audio gives 7/14/23/32. p95 over 7 to 36 values is rough.

### jfk.wav

| N | A (1x4) | A-rep (1x4) | B (2x2) | C (2x4) |
|---|---|---|---|---|
| 1 | 1.61/2.78 \| 1.73/2.99 \| 1.22 \| 2.63 \| 0/9 | 1.55/2.79 \| 1.72/3.73 \| 1.23 \| 2.65 \| 0/9 | 1.19/1.96 \| 1.20/3.03 \| 1.17 \| 1.36 \| 0/9 | 1.06/2.32 \| 0.90/1.91 \| 1.08 \| 2.46 \| 0/9 |
| 2 | 2.17/3.48 \| 1.83/4.97 \| 1.36 \| 3.55 \| 0/18 | 2.01/3.33 \| 1.68/4.84 \| 1.32 \| 3.55 \| 0/18 | 2.46/3.35 \| 2.25/6.80 \| 1.48 \| 3.13 \| 0/18 | 18 of 18 missing |
| 3 | 3.54/5.17 \| 2.75/6.55 \| 1.49 \| 3.66 \| 0/27 | 3.56/5.14 \| 2.75/6.45 \| 1.49 \| 3.61 \| 0/27 | 3.32/11.60 \| 3.75/7.87 \| 1.59 \| 3.38 \| 0/27 | 25 of 27 missing |
| 4 | 5.53/14.70 \| 3.63/8.20 \| 1.60 \| 3.61 \| 0/36 | 5.53/12.86 \| 3.62/8.18 \| 1.60 \| 3.69 \| 0/36 | 5.37/14.28 \| 4.20/7.97 \| 1.72 \| 3.55 \| 1/36 | 35 of 36 missing |

### Real speech (Svarah clips)

| N | A (1x4) | A-rep (1x4) | B (2x2) | C (2x4) |
|---|---|---|---|---|
| 1 | 1.82/3.28 \| 2.58/4.26 \| 1.06 \| 2.93 \| 0/7 | 1.47/2.76 \| 2.33/3.86 \| 1.01 \| 2.95 \| 0/7 | 3.02/4.22 \| 2.96/3.78 \| 1.08 \| 1.53 \| 0/7 | 2.96/9.98 \| 2.58/4.79 \| 1.11 \| 3.23 \| 0/7 |
| 2 | 2.97/5.58 \| 3.10/4.60 \| 1.11 \| 3.75 \| 0/14 | 3.55/6.67 \| 2.62/3.69 \| 1.11 \| 3.73 \| 0/14 | 5.66/12.78 \| 4.66/8.45 \| 1.16 \| 3.43 \| 0/14 | 14 of 14 missing |
| 3 | 5.95/10.45 \| 4.18/7.27 \| 1.24 \| 3.73 \| 0/23 | 5.96/11.20 \| 4.89/7.53 \| 1.25 \| 3.79 \| 0/23 | 10.65/15.88 \| 6.51/9.24 \| 1.30 \| 3.24 \| 1/23 | 22 of 23 missing |
| 4 | 10.58/14.65 \| 5.92/9.81 \| 1.34 \| 3.73 \| 0/32 | 10.94/14.98 \| 5.92/10.13 \| 1.35 \| 3.82 \| 0/32 | 13.63/20.03 \| 9.74/14.12 \| 1.48 \| 3.65 \| 2/32 | 31 of 32 missing |

For C, the latency summaries at N>=2 are meaningless because nearly every final was dropped (the few that arrived took 12 to 25 s).

### Criteria outcome (VERIFIED against the rules above)

- All four criteria met: **no (layout, audio, N) combination.**
- Zero missing finals: A and A-rep at every level; B at N<=2 (and jfk N=3); C only at N=1.
- Wall <= 1.05: only A-rep real N=1 (1.01). A real N=1 was 1.055, a marginal fail. The jfk figures at N=1 (1.08 to 1.22) fail because the last utterance's flush (0.6 s hang) plus decode lands after the 1.5 s tail; this criterion is hard to meet on an 11 s clip by construction.
- First-word p95 <= 2.5 s: only B jfk N=1 (1.96 s) and C jfk N=1 (2.32 s). The A-family N=1 values are 2.76 to 3.28 s.
- Final p95 <= 3 s: A jfk N=1 at 2.99 s (the repeat gave 3.73 s, so this is a coin flip) and C jfk N=1 at 1.91 s. C jfk N=1 meets both latency thresholds and zero-missing, but fails wall (1.08); it is a single-speaker cell and says nothing about N>=2, where C collapses.

### Missing finals in B (VERIFIED)

4 finals lost in B across all rounds: jfk N=4 (1 of 36), real N=3 (1 of 23), real N=4 (2 of 32). Relay outcome in each case was `dropped_timeout_running`, meaning the final was still decoding when its 10 s deadline passed. A and A-rep lost none out of 166 expected finals each. In C the relay logged `dropped_expired_in_queue` (38 and 22 errors in the two processes).

## 5. Resource use (VERIFIED, from per-second cgroup and /proc sampling)

| Item | Result |
|---|---|
| CPU, one speaker, layout A | about 2.6 cores mean (65% of the task) |
| CPU, N>=2, layout A | 3.55 to 3.82 cores mean (4 vCPU nearly saturated) |
| CPU, layout B | 1.36 to 1.53 cores at N=1 (only one process busy); 3.13 to 3.65 at N>=2 |
| CPU, layout C | 2.46 to 3.23 at N=1; 3.83 to 3.97 at N>=2 |
| CFS throttling | 0 periods in every round (no quota on this task) |
| RSS per process | about 768 to 792 MB; PSS 765 to 777 MB. PSS is about equal to RSS, so no page sharing between the two processes. Two processes use about 1.55 GB, well inside 8 GB |
| Load generator CPU | about 0.01 to 0.03 cores (negligible contamination) |
| Send lateness | max 0.047 s (client kept real time) |

## 6. Interpretation and caveats

1. **The task is CPU-bound once N>=2.** One speaker already uses about 2.6 cores and N>=2 saturates 4 vCPUs. This matches the audit's partial re-decode hypothesis, but the share of CPU spent on partials versus finals was **not captured** (see 7), so that part is a hypothesis.
2. **Splitting the CPU between two processes did not add capacity.** Total CPU use was similar in A and B, and per-speaker latency was worse in B from N=2. Possible reasons, all UNTESTED: the 4 vCPUs are likely 2 physical cores with hyperthreads (so little extra throughput is available), 2-thread decodes are slower for the long 8 s utterances, and the fixed `j % P` pinning is uneven at N=3 (2 streams on one process, 1 on the other) and uses only one process at N=1.
3. **N=1 results are mixed.** B was faster than A on jfk (first-word p50 1.19 vs 1.6 s) but slower on real audio (3.02 vs 1.5 to 1.8 s). Both samples are 7 to 9 finals. Not enough to conclude anything about 2 vs 4 threads for a single speaker.
4. **Noise.** A vs A-rep medians agree within about 0.5 s up to N=3, but p95 differs by up to 1.8 s at N=4 (jfk first-word 14.7 vs 12.9 s) and by 0.5 to 1.1 s at N=1. Differences smaller than that between layouts are not meaningful. B's gaps at N>=2 on real audio (first-word p50 5.7 vs 3.0 to 3.6 s at N=2) are larger than this noise but rest on 14 finals and 2 rounds.
5. **Small samples.** 2 to 3 rounds per level, 7 to 36 finals per cell, one task, one instance family. The 4 lost finals in B are a small count; the direction (B loses, A does not) is clear, the rate is not.
6. **Reference runs.** Finals are matched, in order, against what the same stream produced in a solo reference run. The harness logged "reference run inconsistent" because the relay's flush count exceeds the simulated boundaries (extra `dropped_not_pending` / `dropped_empty_text` flush attempts on real audio). This looks like a strictness artifact of the check, not a relay fault, but I did not investigate the empty-text drops on real audio further. Matching used the finals actually received, and in A and A-rep 100% of them were text-identical to the reference.
7. **Single-speaker latency is already high on this instance.** In real audio at N=1, A final latency was p50 2.3 to 2.6 s, p95 3.9 to 4.3 s. Without scheduler timing I cannot split that into queue wait and inference time. Accuracy against ground-truth text (WER) was not measured; only identity versus the solo reference.

## 7. What was not captured

- **Scheduler log (`STT_SCHED_LOG_FILE`) came back empty** (0 jobs for every layout and process). So there is no queue wait, inference time or RTF per job, and no partial-vs-final CPU split. Cause UNKNOWN (the variable may not be what the relay reads, or the file was not flushed); needs a look at `core/scheduler.py` before a rerun.
- No run with real network latency, reconnects or long (multi-minute) sessions. Not part of this test.
- No Graviton, GPU, partial-cycle changes, or different instance sizes. Not part of this test.

## 8. Recommendation (next step)

1. **Stop the two-process path.** Per the plan's own rule (section 5 of `NEXT_BENCHMARK_PLAN.md`: "If B is no better than A, stop"), B is worse than A and adds risk of lost finals. Do not build session-affinity routing for it.
2. **Do not run two processes without thread control.** Layout C shows the failure mode: almost all finals dropped from N=2 upward.
3. **Decide the thresholds.** The provisional criteria fail even for one speaker on 4 vCPU. Either they are targets to engineer toward (then next work is cutting inference cost) or they should be relaxed to what users need. For reference, layout A with real speech had 0 missing finals up to N=4, wall ratio 1.11 at N=2, first-word p50 about 3 s and final p95 about 4.6 s at N=2.
4. **Next experiment (needs approval): reduce decode cost, not process count.** Candidates from the audit: a longer partial cycle, decode only a tail window for partials, skip partials when the audio is unchanged. First fix the scheduler log capture so the partial/final CPU split and RTF on Fargate are measured, then change one thing at a time.
5. **Consider admission control** (`server_busy` above measured capacity): A at N=4 stays correct (no lost finals) but first-word p50 is 5.5 s (jfk) to 10.6 s (real) with no rejection.

## 9. Evidence and artifacts

- CloudWatch group `/ecs/scriptliv`, stream `bench2/bench/a6a08db554b24c57abb313909bcb7bab` (ROUND, SUMMARY, REF, RELAYLOG, LAYOUT, DONE lines).
- Harness (new files only): `benchmarks/two_process/` in this repo.
- S3 (kept, nothing deleted): `models/bench2/` with the harness scripts and 4 generated real-speech WAVs (derived from Svarah clips).
- Nothing is running in AWS from this benchmark. The task has stopped; the task definition `scriptliv-bench2-4v8g:1` remains registered (no cost).
