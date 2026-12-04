# Phase 0 — Proposed architecture decision records

All PROPOSED. None approved. Draft (first committed in `0adae4f`). Baseline `reliability-refactor` @ `a46c582`. Date 2026-12-03.
Spec requires ADRs for: media pipeline, event bus, storage, model gateway, search, integration framework. ADR-004 (ASR paths) is added at the owner's request. Each ADR lists facts, options, a recommendation and what evidence is still needed.

Constraints from owner decisions that apply to all ADRs: V1 is web + Android, English-only, real-time transcription, history, editing, sharing, usage (D-02/D-03); no raw-audio storage without separate approval (D-05); no new model, GPU, provider or multi-process deployment without approval (D-10); billing on hold (D-01).

---

## ADR-001 Media pipeline — Status: PROPOSED, owner: TBD

**Context.** Spec asks for chunks persisted before acknowledgement, sequence numbers, checksums and resumable upload. Today the relay receives audio over WebSocket, runs VAD-buffered or streaming decode, and stores transcript text events through the API. No raw audio persistence was found (UNVERIFIED pending a full relay read).
**Conflict.** Spec persistence vs owner decision D-05 (no raw-audio storage without a separate requirement).
**Options.** (a) Keep audio transient, rely on transcript persistence only. (b) Short-lived encrypted audio buffer deleted at session end, enabling reconnect replay. (c) Retained raw audio for reprocessing.
**Recommendation.** (a) for V1. Treat (b) as a Phase 1 requirement to be approved separately because it needs a retention rule. (c) not without approval.
**Evidence needed.** Failure modes today: what happens to audio in flight on a relay restart or socket drop; reconnect behaviour measured on Android and web.

## ADR-002 Event bus — Status: PROPOSED

**Context.** Spec requires an event envelope with outbox/inbox. Nothing exists. `docs/architecture/ACCOUNT_DELETION.md` assumes Mongo without a replica set (no transactions). The owner now reports a 3-node replica set (Atlas 8.0.39, not verified live), so multi-document transactions are technically available and that doc needs reconciling. Availability does not by itself justify using them.
**Options.** (a) No bus; direct calls. (b) Mongo-backed outbox polled by workers. (c) Managed queue (SQS or similar).
**Recommendation.** (a) for V1; no consumer exists that needs a bus. Revisit when summaries or integrations are scoped (post-V1). Any outbox design needs review first; with a replica set it could use transactions, but that has latency cost if compute is in another region from Atlas (ADR-008).
**Evidence needed.** A concrete V1 requirement for asynchronous work; none known.

## ADR-003 Storage — Status: PROPOSED

**Context.** Atlas holds users, sessions, transcript events, usage and billing. Owner-reported: Mumbai `ap-south-1`, MongoDB 8.0.39, 3-node replica set, backups inactive, 1 Search index, no App Services (not verified live). Transcript events are stored one document per final line. The relay also keeps a local SQLite copy and mirrors to Mongo directly.
**Options.** (a) Stay on Atlas only. (b) Add object storage for exports or audio later.
**Recommendation.** (a) for V1. Region and placement: ADR-008. Backups and restore: ADR-009, which must close before external users. No object storage until D-05 changes.
**Evidence needed.** Atlas tier (not stated), a tested restore, transcript size per audio hour, which databases exist.

## ADR-004 ASR paths — Status: PROPOSED (requested by owner); V1 architecture SELECTED by the owner 2026-12-04 (D-17), ADR still open for readiness

**Update 2026-12-04 (D-17).** The owner confirmed the V1 customer-facing ASR architecture: Parakeet TDT v2 as the primary engine and Canary Qwen 2.5B as the refinement engine (audio, Parakeet transcription, Canary refinement, final transcript). That chooses Parakeet as the primary path (option (a) below) and adds a Canary refinement pass, a combination the options list below did not name. It is not proof of production readiness and does not approve production deployment, infrastructure expenditure, new GPU resources or Phase 1. This ADR stays PROPOSED because reproducibility, model provenance, accuracy and latency validation, deployment configuration and infrastructure readiness are open (N-07, `PHASE0_ASR_REPRODUCIBILITY.md` §8). The facts and recommendation below were written before the decision and are kept as history.

**Facts (VERIFIED from code unless noted).**
- `parakeet_relay.py`: `STT_ENGINE` defaults to `parakeet`. `STREAMING = STT_ENGINE != "parakeet"`. Both modes call the billing context and serve sessions (`run_speaker_session` vs `run_streaming_session`).
- Parakeet path: whisper.cpp Parakeet via ctypes, VAD-buffered utterances, utterance-final output. This is what the Fargate benchmark measured (about 2.6 cores per speaker, saturation at 2+ speakers on 4 vCPU).
- Streaming path (`STT_ENGINE=eou120m`): the relay talks to a separate worker over WebSocket (`STT_ASR_WORKER_URL`, default `ws://127.0.0.1:8780`) through `StreamingWorkerEngine`; partials and finals live. Optional Nemotron refinement worker (`STT_REFINE_WORKER_URL`, port 8781 per docs).
- `docs/SCRIPTLIV_PLATFORM.md` says "Customer sessions need a streaming engine on the relay (`STT_ENGINE` not `parakeet`)". The code does not enforce this; it needs checking whether the claim is current.
- The source of the EOU/Nemotron worker server (`asr_worker/stream_worker.py`) is **not in git on any branch** (VERIFIED: `git log --all -- '*stream_worker*'` is empty); `asr_worker/` tracks only `canary_worker.py`. **Located 2026-12-03** at `C:\Users\sriha\snypar\stt\asr_worker\stream_worker.py`, outside the repo and untracked (283 lines, SHA-256 `EA4A96ED...F922`, modified 2026-11-10, no secrets, protocol matches the relay). It does not serve `multitalker`, which the relay advertises, so `multitalker` is advertised configuration only and unsupported by the located worker. Its compiled cache records an earlier 10,541-byte source (11-10 00:04) than this 12,012-byte file (11-10 14:25), and the `tail_hold` `worker.log` starts at 08:45, so the file changed after that compile and cannot be tied to the log: whether it is the version staging ran is UNVERIFIED. Environment recorded in `PHASE0_ASR_REPRODUCIBILITY.md` §7 (Python 3.11, torch 2.11.0+cu128, NeMo 3.0.0). No worker process was running at inspection.
- The docs disagree on the customer path: Parakeet alone (backend doc), EOU + Nemotron (platform doc, staging launcher), Parakeet + Canary-Qwen refine (runbook §12). Port 8781 is claimed by two different refiners. See `PHASE0_ASR_REPRODUCIBILITY.md`.
- CI built the relay image from the whisper.cpp fork with no pinned ref, so even the Parakeet image was not reproducible. **Update 2026-12-04:** fork identity confirmed (genuine fork of `ggml-org/whisper.cpp`, HEAD identical to the local dev checkout, `231638a0717b7822784297e5980965ffcec05810`, via GitHub API) and the pin committed and pushed as `13e5801` (CI run 47320466584 on it passed all five jobs, conclusions only). See `PHASE0_DECISION_REGISTER.md` N-05.
- Readiness doc capacity (about 3 concurrent streams per worker) was measured on a different (staging) hardware, not on Fargate 4 vCPU.
- Deployment files (`deploy/`) set no `STT_ENGINE`, so a deployment from them would run the Parakeet path.

**Options.** (a) Parakeet path only. (b) EOU + Nemotron streaming path only. (c) Keep both, one for each use.
**Recommendation (written before D-17; superseded as to the choice, kept as history).** Do not choose yet. The worker source has been located outside the repo (untracked; staging identity unverified). Adding it to git needs separate owner approval. Only then, if approved, measure the customer-facing path on the same harness and thresholds as the Parakeet benchmark. Capacity and cost for production are not decidable from the Parakeet data alone (D-09).
**Offline comparison (approved as a plan only; nothing run).** Conditions: Svarah first pass measures accent accuracy only; same fixed manifest, references and normalization for all arms; EOU and Nemotron results cite SHA `EA4A96ED...F922` and state that staging identity is unverified; latency reported from audio submission and, separately, from audio capture, never mixed. Not approved: running models or benchmarks, dependency changes, dataset purchase or spend, adding the worker to Git. Native ASR coverage gap: N-11.
**Evidence needed.** (Updated 2026-12-04: the engine pair is now selected, D-17; production deployment of it is not approved.) Evidence still needed for Parakeet v2 plus Canary: reproducibility pins and a launch document, model provenance, per-speaker CPU/GPU, accuracy on v2 (the benchmarks on file are v3). Original list: which engine production would actually run; per-speaker CPU/GPU for the streaming path; first-word, partial, finalisation latency and missing-final counts under N speakers; WER for both (see WER plan).

## ADR-005 Model gateway — Status: PROPOSED

**Context.** Relay selects an engine by env var; no abstraction for multiple providers or routing.
**Options.** (a) Keep engine-by-env. (b) Introduce a gateway layer for routing, fallback, capacity shedding.
**Recommendation.** (a) until ADR-004 is decided (the V1 engine pair was selected 2026-12-04, D-17; ADR-004 readiness evidence is still open, so this recommendation is unchanged). Capacity shedding already exists (`STT_MAX_ACTIVE_STREAMS`, close 1013); clients have no dedicated "busy" UX (DOC-CLAIM).
**Evidence needed.** Output of ADR-004 measurements.

## ADR-006 Search — Status: PROPOSED

**Context.** The product has no search feature and the repo contains no `$search`, search-index definition or `mongot` use. V1 has history only. The owner reports **one MongoDB Search index** on the Atlas cluster; its database, collection and fields are unknown and it was created outside the repo. Classification: owner-reported, created outside the repo, contents unknown. If it indexes transcript text it would hold derived copies of personal data; how deletion or restore propagates through a Search index is **not verified**.
**Recommendation.** Search stays out of V1. Owner identifies the index (Atlas UI, Search tab); then keep it documented or drop it under a separate approval. Not touched in Phase 0. Any later search must apply access checks before retrieval (spec principle).
**Evidence needed.** Index definition (collection, fields, analyzer) and its purpose.

## ADR-007 Integration framework — Status: PROPOSED

**Context.** External integrations are explicitly excluded from V1 (D-03).
**Recommendation.** No work. Re-open when integrations are scoped; spec requires actions to be proposed, previewed, approved, idempotent and logged.

## ADR-008 Data region and compute placement — Status: PROPOSED, **Pending — Owner Decision** (Atlas decisions deferred 2026-12-03; no migration, no measurement run)

**Facts.** Atlas Mumbai `ap-south-1` (OWNER). AWS account fixed to Sydney `ap-southeast-2`, production stack torn down. Staging compute is a laptop. Vercel region unpinned. Both the API and the relay open Mongo connections. API `record()` makes about 10 sequential operations every 10 s per session; the relay mirror is queue-based and off the audio path. No latency has been measured.
**Options.** (A) Atlas Mumbai plus India-region compute at another provider. (B) Atlas Mumbai plus AWS Sydney compute. (C) Move Atlas to Sydney. (D) Keep as is and measure first.
**Recommendation (a future option, not an instruction; nothing is scheduled or approved).** D. If the owner later approves a read-only measurement of round-trip time and `authorize`/`record()` timings from the real compute host, that would inform a choice of A or C if the numbers or the legal view demand it. No migration while backups are inactive. Do not choose B by default: it makes every DB call cross-region and crosses a border `[LEGAL]`.
**Evidence needed.** RTT and `authorize`/`record()` timings from candidate hosts; customer location; legal view on transfers; whether the owner will accept a non-AWS host. Detail: `PHASE0_ATLAS_REGION_AND_BACKUP.md`.

## ADR-009 Backup and disaster recovery — Status: PROPOSED, **Pending — Owner Decision** (deferred 2026-12-03; Atlas unchanged)

**Facts.** No active backup configuration reported (OWNER); previously retained snapshots not independently verified, so restore capability is unconfirmed. Tier unknown (M0 or M10+ by inference, Flex excluded). No documented restore procedure, no tested restore, no logical export, RPO/RTO undefined. A 3-node replica set protects against node loss, not against deletes, corruption or region loss. Runbook §7 target: PITR of at least 7 days plus a tested restore. **Added 2026-12-04 (repo read, N-14):** the public delete-data page claims "Backups of our database are overwritten on their normal cycle" (`scriptliv_web/app/(marketing)/delete-data/page.tsx:53`), which is unsupported while backups are reported inactive. The relay SQLite `transcripts.db` is not in a mounted volume in `deploy/docker-compose.yml` (no `VOLUME` in the relay Dockerfile), so it is likely lost on container recreate (read, not run), and it is outside any Atlas backup. Backup retention interacts with deletion and with the Search copy `[LEGAL]`. TTL indexes exist only on `throttle` and `email_tokens`.
**Options.** (a) Managed snapshots on the chosen tier (Flex, or M10+ Cloud Backup). (b) Managed snapshots plus Continuous Cloud Backup (PITR). (c) Owner-run scheduled `mongodump` to encrypted storage as an interim. (d) Accept the risk for staging only and treat all data as disposable.
**Recommendation (a future option requiring explicit owner approval; no backup change is made or scheduled in Phase 0).** (d) is the current state and is acceptable only while there are no external users. Before any external user records, the owner would need to decide on: (a) at minimum, with (b) as the production target, after the owner confirms tier and cost against the $30 budget. Set RPO/RTO, rehearse one restore into a throw-away cluster, and write the retention rule beside the deletion policy `[LEGAL]`. (c) is a stopgap, not a replacement.
**Evidence needed.** Tier; data size; confirmed price from the Atlas pricing page; restore rehearsal time; retention decision. No purchase or change made in Phase 0.
