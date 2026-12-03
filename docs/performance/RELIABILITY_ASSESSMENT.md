# Reliability Assessment (Phase 1, read-only)

Audit date: 2026-11-28. Source: code reading of `relays_phase7c/`, existing reports, and the Fargate benchmark. Labels: TESTED (observed in a run), CODE-LEVEL (read from code, not exercised), UNIT-TESTED (covered by repo tests, not exercised on AWS), NOT TESTED.

The repo has 193 `def test_` occurrences across 19 test files under `relays_phase7c/tests` (counted by grep, not executed in this audit).

## Ranked risks

| # | Severity | Risk | Evidence | Status |
|---|---|---|---|---|
| 1 | High | No admission control in default Parakeet mode. `STT_MAX_ACTIVE_STREAMS` (default 3) is enforced only when `STREAMING` is true (`parakeet_relay.py:178`), and default `STT_ENGINE=parakeet` sets `STREAMING=False`. Overload is accepted silently. | Fargate benchmark: 0 `server_busy` at every level, while 2 vCPU N=3 had 2 of 9 streams with missing finals and wall time 65 s for 37 s of audio. | TESTED |
| 2 | High | Silent final loss under load. A final waiting longer than `FINAL_FLUSH_TIMEOUT_SECONDS` (10 s) raises `FinalExpired` and the utterance is dropped; the speaker session only logs. | Dev N=2: 73 of 404 decodes abandoned. Fargate 2 vCPU N=3: missing finals. | TESTED (dev + Fargate) |
| 3 | High | Single worker, single task. Inference for all speakers is serialized on one OS thread; one task means one failure domain; session registry is in-process memory so a restart ends every session and viewer connection. | `parakeet_native_engine.py` (`max_workers=1`), `SessionRegistry`. | CODE-LEVEL |
| 4 | Medium-High | No graceful shutdown. Python is PID 1 (`CMD python parakeet_relay.py`), no SIGTERM handler in the relay (only `supervisor.py` has one, not used by the image). ECS stop leads to SIGKILL after `stopTimeout`; in-flight utterances and the final-on-disconnect flush and the final billing report are likely lost. Reconnect and `base_seconds` resume mitigates billing but not text. | `Dockerfile` CMD, grep for signal handlers. | CODE-LEVEL, NOT TESTED on AWS |
| 5 | Medium-High | Billing is fail-open by configuration: enabled only when both `SCRIPTLIV_API_URL` and `SCRIPTLIV_RELAY_SECRET` are set. A task launched without them serves unmetered audio (the benchmark ran this way on purpose). When enabled, design is solid: `authorize_start` fails closed, `BillingContext.take()` is a hard cumulative ceiling, reports every 10 s are cumulative so 3x final-report retries cannot double-bill, 60 s unverified grace stops the session. | `core/billing.py`, `test_billing_report.py` (9 tests). | UNIT-TESTED; never exercised against AWS-hosted API in this audit |
| 6 | Medium | Partial re-decode cost is O(buffer) every 0.5 s per speaker, up to the 8 s cap. Dominant load hypothesis. The scheduler sheds partials (skip if final waiting, same-speaker partial pending, or queued older than 2.0 s) but never preempts a running job. | Phase 7D: 2502 partials run, 207 skipped over 20 min at 3 accounts, utilisation 0.891. | Dev TESTED; Fargate NOT TESTED with scheduler log |
| 7 | Medium | Unbounded WebSocket frames (`max_size=None`) and no per-connection byte rate limit beyond billing. A client can send very large frames and grow memory. No total speaker cap in default mode. | `parakeet_relay.py:228`, `combined_proxy.py`. | CODE-LEVEL |
| 8 | Medium | Memory headroom on small hosts. Dev run touched 48 MB free RAM, though the relay itself stayed flat (RSS 746 to 701 MB over 20 min, no leak trend). | `PHASE7D_PERFORMANCE_REPORT.md`. | TESTED on dev only. Fargate RSS not captured |
| 9 | Medium | Long recordings: session cap `STT_SESSION_MAX_DURATION_SECONDS` 4 h, evaluated only when a message arrives, so a stalled connection is not closed by this check (library ping/pong handles dead peers). 20-minute 3-speaker run had no errors. | `speaker_session.py`, Phase 7D. | 20 min TESTED on dev; 4 h NOT TESTED |
| 10 | Low-Medium | Viewer limits exist (50 per session, 200 total, close code 4429). Counted per process only. | `config.py`. | UNIT-TESTED |
| 11 | Low-Medium | Reconnect/supersede: a second speaker socket for the same session supersedes the first; with billing on the old socket is closed with 4409 after up to 8 s wait for its closing report. Client reconnect behaviour not audited. | `parakeet_relay.py handle()`, `test_relay_deletion_barrier.py` (33), `test_session_manager.py` (17). | UNIT-TESTED |
| 12 | Low | Crash of the native library (segfault in ctypes) kills the whole process and all sessions; there is no supervisor in the container. ECS restarts the task (minutes with 638 MiB re-download and model load). | Architecture. | CODE-LEVEL |
| 13 | Low | Refiner (optional): max pending 6, concurrency 1, 20 s timeout. If enabled it adds another queue. | `core/refiner.py`. | CODE-LEVEL |

## Tested versus assumed

Tested on real AWS (benchmark): relay boots and serves on Fargate; 0 transport errors up to N=4 (4 vCPU) and N=3 (2 vCPU); overload shows as slowed wall time and missing finals, not rejections.

Tested on dev only: 20-minute, 3-account run (no leak trend), reconnect with one abrupt drop, N=2 timeouts.

Unit-tested only: billing caps and retries, viewer limits, scheduler priorities and staleness, supersede logic, deletion barrier.

Not tested anywhere: ECS task stop/restart under live sessions, SIGTERM behaviour, multi-hour sessions, network loss and mobile reconnection through ALB/CloudFront, Fargate memory behaviour, billing path against a hosted API on AWS, two-process routing.

## Recommended hardening (for a future approved phase, not done)

1. Enforce an admission gate in default mode (reject new speakers above measured capacity with `server_busy`/1013, which the benchmark client already recognises).
2. Add SIGTERM handler: stop accepting, flush active utterances, send final billing reports, then exit; set ECS `stopTimeout` accordingly.
3. Cap `max_size` (audio chunks are 3.2 KB; a few hundred KB is ample).
4. Enable `STT_SCHED_LOG_FILE` and flush diagnostics in staging, ship to CloudWatch, alarm on `FinalExpired`, queue depth and abandoned count.
5. Make a missing billing configuration a startup error in production mode.
