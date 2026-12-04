# Phase 0 — Journeys, security/consent review, ADR list, exit-gate status

Companion to `PHASE0_CURRENT_STATE_INVENTORY.md`. Same evidence labels (VERIFIED / DOC-CLAIM / UNVERIFIED / ABSENT).
Date: 2026-12-03. No schedule or duration estimates, per the spec.

**Older, first-pass document.** The current authority is `PHASE0_DECISION_REGISTER.md` (decisions D-01 to D-16, issues N-01 to N-14) and `PHASE0_GAP_CHECKLIST.md` (closure items and exit gate). Where this file disagrees with them, they win.

## 1. End-to-end journeys

| Journey | Current path | Gaps vs spec |
|---|---|---|
| Registration + verification | `POST /v1/auth/register` -> verification email -> `POST /v1/auth/verify-email`; `resend-verification` exists (VERIFIED) | Real mail delivery, spam placement, bounce handling untested (DOC-CLAIM). `SCRIPTLIV_DEV_RETURN_TOKENS` must be off outside staging (DOC-CLAIM) |
| Capture | Client -> relay WS; relay calls `/internal/sessions/start` to authorize and reserve quota; audio decoded by engine; finals stored as text events | No audio persistence evidenced; no resumable upload; session state machine in spec (created ... completed) not implemented as such; consent step before capture not found (see §2) |
| Reconnect | Reconnect-related code exists in relay and clients | Semantics unverified; Android network switching NOT TESTED (DOC-CLAIM) |
| Finalisation | Close 1000, final usage report, transcript saved | No post-processing stage (summary, diarisation, cleanup) |
| History | `GET /v1/sessions`, detail, rename, delete | No search, no tags, no folders |
| Sharing | Owner enables token link; viewer polls `GET /v1/shared/{token}`; owner disables | Token is 128-bit random (VERIFIED, `secrets.token_urlsafe(16)`). Enabling share requires a verified user; disabling does not. No per-share expiry, no permission levels, no access log. **Correction 2026-12-03:** this describes the REST path. The relay viewer websocket checks only the session id and an optional code, ignores share state and deletion, and replays from relay SQLite (N-13); no confirmation is shown when sharing is turned on |
| Export | `.txt` on web; "Download" on Flutter | No PDF/DOCX/SRT; no integrations |
| Subscription | `/v1/plans`, `/billing/checkout`, retry-payment, cancel/resume, webhooks for Stripe and Cashfree | Sandbox only; live provider run not done; price/currency/tax not approved |
| Cancellation | `POST /v1/subscription/cancel` and `/resume` (VERIFIED) | Behaviour at period end per DOC-CLAIM only |
| Deletion | `DELETE /v1/me` with password; tombstone-first cascade, recovery sweep, documented in `docs/architecture/ACCOUNT_DELETION.md`; tests exist | Paid plan must be cancelled first. Backups: no active Atlas backup configuration is reported (owner). Whether **previously taken snapshots still exist is unverified**, so it is not known whether deleted data survives in any snapshot, and restore capability is unconfirmed. If backups are enabled later, retention must be reconciled with deletion `[LEGAL]` (see `PHASE0_ATLAS_REGION_AND_BACKUP.md`). Retention policy is a draft needing legal review. **Added 2026-12-03:** the cascade excludes `payments`, `feedback`, `email_deliveries`, `throttle` and `provider_events`; the relay SQLite has no owner column and is never pruned (N-12). Findings only, nothing remediated |

## 2. Security, consent and privacy review (repo-side only)

Not a penetration test. Findings are from code reading plus repo docs.

| Area | Finding | Label |
|---|---|---|
| Tenant isolation | Session endpoints filter by `owner_id` via `_owned()`; delete cascades transcript events | VERIFIED (read) |
| Admin | Admin routes exist (`/v1/admin/*`); separate tests for admin protection | VERIFIED exists; adequacy UNVERIFIED |
| Internal endpoints | `/internal/*` protected by `X-Relay-Secret` (constant-time compare, min 16 chars). Production `Caddyfile` returns 404 for `/internal/*` and `/sl/internal/*`; compose does not publish port 8790 | VERIFIED in config; NOT tested on a live deployment; staging proxy not checked |
| Rate limiting | Hits stored in Mongo `throttle` (TTL index), shared across workers, keyed by account and IP; proxy header trusted only with `SCRIPTLIV_TRUST_PROXY=1` | VERIFIED (`throttle.py`). Earlier docs saying "in memory" are stale |
| Secrets | `production.env.example` present; startup validation rejects short relay secret and test Cashfree key with LIVE=1 | VERIFIED |
| Consent / recording indicator | Only `terms` page and help screen mention consent. No consent capture or "other participants informed" step found in capture flow | ABSENT (spec Principle: consent by design) |
| Language honesty | Only `en` supported; API rejects other languages | VERIFIED; matches spec "honest language claims" |
| Encryption | Transport via HTTPS/Caddy in deploy files; at-rest depends on Atlas | UNVERIFIED |
| Retention | None set; runbook has a draft policy needing legal review | DOC-CLAIM |
| Backups / incident response | No active Atlas backup configuration reported (OWNER); restore capability unconfirmed; RPO and RTO undefined; incident-response items still open. Pending — Owner Decision | OWNER + DOC-CLAIM |
| Search index | One Atlas Search index reported by the owner; not in the repo; contents unknown | OWNER; ABSENT in repo |
| Cross-region data path | Atlas Mumbai, AWS account locked to Sydney, staging on a laptop; unmeasured | OWNER + REPO |
| Dependency audit | CI runs `pip-audit` and `npm audit` | exists; results not re-run by me |
| Prompt-injection / ACL-before-retrieval | N/A today: no AI summary/Q&A exists. Becomes a Phase 2/4 requirement | N/A |
| QA data separation | QA features were removed; old scripts under `benchmarks/results/tail_hold/` still reference `qa.env` | DOC-CLAIM |

## 3. Baselines still missing (cannot be produced by code reading)

- WER by language, accent, noise, speaking speed: needs a labelled test set and a run. Only a small Svarah-derived sample was used for the benchmark, not a WER study.
- Diarisation error, summary factuality: no feature exists to measure.
- Latency baseline with a clean method (first word, partial, finalisation): benchmark data exists but no config met provisional thresholds; thresholds themselves still need approval.
- Dropped-audio and session-failure rates in real use: no production traffic.
- Customer discovery: 15 interviews and 5 observed workflows. **Human work, cannot be done by me.**

## 4. ADR stubs required by the spec

Each needs a decision owner and options; none are decided.

| ADR | Question | Known input from this repo |
|---|---|---|
| Media pipeline | Persist audio chunks before ack? Resumable upload? Retain raw audio? | Today: transcript text only, audio not evidenced as stored |
| Event bus | Needed now, or outbox in Mongo first? | Spec requires envelope + outbox/inbox; none exist |
| Storage | Mongo only, plus object storage for audio/exports? | Account-deletion doc assumes no replica set or transactions; owner reports a 3-node replica set, so that doc needs reconciling (ADR-002/003). Region and backups: ADR-008, ADR-009 |
| Model gateway | Self-host ASR vs hosted API; one ASR path or two (Parakeet vs EOU+Nemotron) | Benchmark + cost docs: about $0.24/speaker-hour self-hosted at one speaker per task; about 3 concurrent streams per worker |
| Search | Not needed until transcripts have structure | None in repo; owner reports 1 Atlas Search index of unknown scope (ADR-006) |
| Data region / compute placement | See ADR-008 | Atlas Mumbai (owner); AWS locked to Sydney; no live compute |
| Backup / DR | See ADR-009 | Backups inactive (owner) |
| Integration framework | Deferred to Phase 3 | None |

## 5. Phase 0 exit gate status

Superseded in detail by `PHASE0_GAP_CHECKLIST.md` (updated 2026-12-03, second pass). Kept here for history.

| Gate condition | State |
|---|---|
| Current build reproducible | Partly: API, relay and web tests reproduce. Flutter, web build/lint and Docker not confirmed (historical; superseded by `PHASE0_GAP_CHECKLIST.md`, which now records the CI results) |
| Critical risks known | Mostly listed above; consent gap and `/internal` exposure are the notable ones. Pen-test and WER not done |
| Launch scope agreed | NO. Needs user decisions (below) |
| Baseline measurements exist | Partial: performance and cost yes; accuracy, diarisation, failure rates no |

Phase 0 is therefore **not closed**. Phase 1 scope should not expand until the open items below are resolved.

## 6. Decisions needed from the user

**Historical list, superseded by `PHASE0_DECISION_REGISTER.md` (D-01 to D-17, N-01 to N-14).** Items 2, 3 and 5 below are settled or reframed and are not current open decisions: billing is on hold (item 2); AWS resources are kept for now, with nothing changed (item 5); and the owner's direction is to continue self-hosted ASR for controlled testing with no production infrastructure commitment (item 3). Current open items are in the register: Atlas tier, backups (D-16), data region (D-08), and the readiness of the customer-facing ASR path (N-07; the architecture itself was selected by the owner on 2026-12-04, D-17).

1. Launch scope: languages, pricing/currency/tax, retention default, sharing default, data region/subprocessors.
2. ~~Primary payment provider (Stripe vs Cashfree).~~ Superseded: billing ON HOLD (D-01).
3. ~~ASR direction: Fargate vs hosted API.~~ Superseded: self-hosted ASR continues for controlled testing, no production infrastructure commitment. **Update 2026-12-04:** the customer ASR architecture is now selected by the owner (D-17: Parakeet TDT v2 plus Canary Qwen 2.5B refinement). Still open: reproducibility, model provenance, accuracy and latency validation, deployment configuration and infrastructure readiness for it (N-07, ADR-004).
4. Whether to commission the human items: user interviews and workflow observation.
5. ~~AWS cleanup: keep or delete the benchmark resources.~~ Superseded: owner keeps AWS for now; nothing was touched or queried in this pass.
6. Whether to approve or loosen the provisional latency thresholds.
7. Whether to run a WER/diarisation baseline study, and who supplies the labelled audio.
