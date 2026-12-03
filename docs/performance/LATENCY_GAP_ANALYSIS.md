# Latency Gap Analysis (Phase 1, read-only)

Audit date: 2026-11-28. No new measurements were taken. Numbers below are quoted from existing runs with their limits stated. No current end-to-end first-word or p95 figure is invented.

## 1. Path and what is timestamped

| Hop | Timestamp exists today? | Where |
|---|---|---|
| Microphone capture | No | Client (Flutter / web); no capture timestamp sent |
| Client encode / send | No | Client |
| Network client to edge/ALB to relay | No (no RTT probe) | None |
| Relay receive, VAD buffering | Implicit only (chunk arrival time on the relay clock) | `speaker_session.py` |
| Inference enqueue | Yes, if `STT_SCHED_LOG_FILE` set (`t_enq`) | `core/scheduler.py` (off by default) |
| Queue wait | Yes, `queue_wait_s` (same log) | scheduler JSONL |
| Inference start/end | Yes, `t_start`, `t_end`, `infer_s`, `n_samples` | scheduler JSONL |
| Flush outcome / decode / send | Yes, `decode_s`, `send_s`, `queue_wait_s`, `infer_s`, `outcome` | `core/flush_diagnostics.py` |
| Relay send to client | Only as `send_s` on the relay clock | flush diagnostics |
| Wire message to client | No. Protocol is `{"text": ..., "partial": bool}` with no timestamps | `core/protocol.py` |
| Client receive / render | No | Client |

Conclusion: true microphone-to-screen latency cannot be computed from current code. The only end-to-end figures are client-observed on a loopback or LAN harness (audio sent time to message received time), which exclude microphone, OS audio stack, device network and UI render. UNKNOWN for production.

## 2. Existing latency evidence and its validity

| Source | What it measured | Metric values | Validity |
|---|---|---|---|
| Phase 7 findings (dev CPU, Windows, loopback, N=1) | first-word, first-partial, finalization | first-word p50 0.885 s, p95 2.170 s; first-partial p50 0.875 s; finalization p50 0.921 s, p95 1.681 s; final-after-hang p50 0.369 s, p95 1.086 s | VERIFIED for that machine and harness. Not Fargate. No network, no render. |
| Phase 7 findings (N=2, dev CPU) | same | first-word p50 1.291 s, p95 7.106 s, max 14.980 s; 73 of 404 decodes hit the 10 s final timeout | VERIFIED for dev. |
| Phase 7D (3 accounts, 20 min, dev CPU) | scheduler stats | queue wait p50/p95/max 0.204 / 0.803 / 2.028 s; inference p50/p95 0.381 / 0.952 s; final total p95 1.478 s; utilisation 0.891; 0 abandoned | VERIFIED for dev. High utilisation, little headroom. |
| This project's Fargate benchmark, 4 vCPU / 16 GB | `ttfw_s` = first text event minus modeled utterance start, loopback | N=1 p50 1.031 / p95 1.442 s; N=2 1.672 / 5.072; N=3 3.728 / 7.192; N=4 2.310 / 9.336 | PARTIALLY VERIFIED. Real Fargate, 9 to 12 streams per level (3 rounds), one 11 s clip, loopback, load generator co-located on the same CPU. Utterance start is modeled from RMS. Non-monotonic p50 at N=4 shows noise. Use as trend, not as SLA. |
| Fargate benchmark, 2 vCPU / 8 GB | same | N=1 p50 4.262 / p95 6.515 s; N=2 2.762 / 9.239; N=3 6.814 / 16.933; 2 of 9 streams missing finals at N=3 | PARTIALLY VERIFIED, same caveats. |
| Fargate benchmark `final_latency_after_hang_s` | arrival minus (modeled utterance end + 0.6 s hang) | p50 negative at several levels | INVALID in absolute terms. The relay flushes the 7.8 s utterance at its 8 s cap, before modeled end plus hang. Negative latency is a metric bug, not a fast relay. Do not quote. Must be corrected before reuse. |

Only trends and wall-clock behaviour from the benchmark are used:

| 4 vCPU / 16 GB | wall_s (3 rounds) | missing finals | note |
|---|---|---|---|
| N=1 | 37.6 | 0 | baseline (3 rounds x about 12.5 s of audio) |
| N=2 | 38.6 | 0 | keeps up |
| N=3 | 38.7 | 0 | keeps up, tail latency poor (ttfw p95 7.2 s) |
| N=4 | 47.0 | 0 | falls behind real time (+25%) |

For 2 vCPU / 8 GB: wall 37.6 at N=1, 46.3 at N=2, 65.4 at N=3 (2 of 9 streams missing finals). It falls behind at N=2.

Levels 5 and 6 were configured in the harness but no results for them are in the record used for this audit. NOT TESTED / not recorded.

## 3. Where time goes (code-derived model, not measured on AWS)

1. VAD buffering: 0.1 s client chunks; relay needs enough audio before the first partial. Partial cycle every `PARTIAL_CYCLE_SECONDS` = 0.5 s. First partial cannot appear before the first partial cycle after speech start, plus inference time of the buffer so far. Floor is about 0.5 s plus inference. ESTIMATED from code.
2. Partial cost grows with buffer length: each cycle re-transcribes the whole in-progress buffer (up to the 8 s cap). With RTF about 0.09 to 0.17 on dev CPU, a buffer of 8 s costs about 0.7 to 1.4 s of inference. ESTIMATED from earlier RTF; Fargate RTF not measured.
3. Final: flush happens after 0.6 s of silence (or at the 8 s cap), final inference must wait in the single worker queue. Finals have priority over partials, but a running job is never preempted, so a final can wait up to one inference (up to about 1.4 s on dev) plus queue.
4. Final deadline 10 s from flush; expiry drops the utterance (`FinalExpired`). Silent text loss path.
5. Event loop: the native call goes through ctypes (`CDLL`), which releases the GIL for the call; inference runs in the single worker thread so the loop is not blocked by inference. RMS per chunk (numpy) runs on the loop; small. Code-level assessment.

## 4. Exact missing instrumentation

To produce a defensible end-to-end figure, the following are missing:

1. Client monotonic timestamp at first PCM sample of each chunk (or per utterance), carried in-band (e.g. a sequence number plus client clock offset).
2. Relay receive timestamp per chunk and per utterance start.
3. Server send timestamp on every transcript message (`t_server_send`), plus utterance id and sequence number so partials map to finals.
4. Client receive timestamp and render timestamp (first paint of the word).
5. RTT probe (WebSocket ping/pong or an app-level echo) to separate network from compute.
6. Scheduler JSONL enabled on every benchmark and staging task (`STT_SCHED_LOG_FILE`) for queue wait, inference time, `n_samples` (for RTF).
7. Corrected benchmark metric: compute modeled flush time as `min(speech_end + hang, speech_start + 8.0)` per utterance, measure arrival minus modeled flush, and also report time from first audible sample to first partial and to first final. Ground-truth utterance boundaries per clip, not RMS only.
8. Clock handling: report both relative (same-host) and absolute (cross-host, offset-corrected) values; never publish negative values without root cause.
9. CPU, RSS, thread count and scheduler utilisation sampled once per second during the run.
10. Real multi-speaker audio (distinct voices, natural pauses) in addition to repeated `jfk.wav`.

## 5. Gaps against the target

No numeric latency target was provided in the audit brief beyond comparing with competitors. Without items 1 to 5 above, a claim like "first word under 1 s end-to-end" cannot be verified; the only measured first-word figures (0.885 s dev N=1, 1.03 s Fargate 4 vCPU N=1) exclude microphone, device network and render.
