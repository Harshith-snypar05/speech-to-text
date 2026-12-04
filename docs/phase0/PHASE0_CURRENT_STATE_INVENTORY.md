# Phase 0 — Current-state inventory

Spec: `01_Scriptliv_Complete_Developer_Specification.pdf` (Vol. 1 v2.0 + Engineering Supplement v3.0), Phase 0 build scope.
Branch: `reliability-refactor`. Evidence baseline `a46c582` (the measurements in §2, such as test counts and build results, were taken there unless a row names a later commit); later evidence is labelled with its own date or commit: CI runs on pushed commits, and the code reads of 2026-12-03 and 2026-12-04. Latest pushed checkpoint at the time of this update: `96177d9` = `origin/reliability-refactor` (CI run 47295179809, all five jobs green; the earlier checkpoint `fcacd12` had run 47162403123, also green). After the baseline, all pushed: `c2d2773` (owner-approved Flutter test fix), `0adae4f` (first version of this docs folder), `38ddb65` (relay requirements fix), then later approved docs commits `b0ef5e2`, `fcacd12` and `96177d9`. The 2026-12-03 and 2026-12-04 findings (N-11 to N-14) are in `96177d9`. Later docs-only status corrections are recorded by `git log`, not in this paragraph. GitHub CI results: see `PHASE0_DECISION_REGISTER.md` section 1a (runs observed 2026-12-03 and 2026-12-04).
Date: 2026-12-03 (original); updated 2026-12-04. Measurement dates are kept where a row gives them; later additions carry their own date or commit.

Evidence labels: **VERIFIED** = I ran it or read the code in this pass. **DOC-CLAIM** = stated in a repo doc, not re-checked by me. **UNVERIFIED** = no evidence either way. **ABSENT** = searched, not found.
Status labels (spec): implemented / partial / broken / planned / unverified.

## 1. Reproducibility of the current build (exit-gate item)

| Suite | Command | Result | Label |
|---|---|---|---|
| API | `python -m pytest -q` in `scriptliv_api` | 367 passed, 4 skipped, 60.8 s | VERIFIED |
| Relay | `python -m pytest -q` in `relays_phase7c` | Local: 214 passed, 13 skipped, 68.7 s. **GitHub CI at `0adae4f` failed at collection** (`ModuleNotFoundError: No module named 'mongomock'`, undeclared in `relays_phase7c/requirements.txt`); fixed by `38ddb65`, after which the CI `relay` job passed. **Post-`38ddb65` verification (local, Python 3.13.5):** a fresh venv built from the post-fix `relays_phase7c/requirements.txt` alone gives 214 passed, 13 skipped. The 214/13 result in the first sentence is the baseline-era run on the owner's existing environment (`a46c582`, which already had `mongomock` installed for the API). The 13 skips are the LOCAL count; the CI skip count was not seen (15 is INFERRED only, N-11) | VERIFIED |
| Web | `npm test` in `scriptliv_web` | 28 passed (2 files) | VERIFIED |
| Web typecheck / lint / build | `tsc --noEmit`, `npm run lint`, `npm run build` | all clean / exit 0 (run 2026-12-03) | VERIFIED |
| Flutter | `flutter analyze --no-fatal-infos`, `flutter test` | Flutter 3.44.6 / Dart 3.12.2. At `a46c582`: analyze 5 info, 0 errors; test 69 passed, 1 failed (promo panel render needed `INTER_TTF`). At `c2d2773`: analyze 4 info, 0 errors; **test 71 of 71 passed** locally; the **GitHub CI `app` job passed** (`pub get --enforce-lockfile`, analyze, test; runs 47149890445 and 47156416179; CI test counts not seen). The platform doc's SDK-mismatch claim is stale: `pubspec.yaml` now says `^3.12.0` | VERIFIED |
| Docker images | CI `images` job | GitHub CI: api, web and relay image builds all succeeded (runs 47149890445 and 47156416179), **built against the unpinned fork** — that CI run predates the pin. Local: not run, Docker daemon not running. **Current state (2026-12-04): the pin is committed and pushed as `13e5801` (`ref: 231638a0717b7822784297e5980965ffcec05810`); CI run 47320466584 on `13e5801` passed all five jobs, job and step conclusions only** (N-05) | CI VERIFIED (step conclusions; the two runs above are pre-pin, run 47320466584 is post-pin); local UNVERIFIED; N-05 pin COMMITTED and PUSHED (`13e5801`) |

Skipped tests (4 API, 13 relay): inspected in the second Phase 0 pass.
- 4 API skips are all `personal_limit` tests, disabled with enforcement on 2026-11-26. See `PHASE0_PERSONAL_LIMIT_ANALYSIS.md` §8 (VERIFIED).
- 13 relay skips need `parakeet.dll`, the 669 MB model or audio fixtures, so CI never exercises the native ASR path. See `PHASE0_ASR_REPRODUCIBILITY.md` §4 (VERIFIED).

Flutter failure detail, the approved fix (committed as `c2d2773` and pushed: vendored Inter fixture, temp-dir output, stronger assertions, CI pin 3.44.6 with `--enforce-lockfile`, lock regenerated; 71/71 pass locally; `app` job green in CI) and the lock finding: `PHASE0_FLUTTER_TEST_ENV_PROPOSAL.md`. The pre-fix test also wrote into a tracked PNG under `docs/play_store_assets/`.

## 2. Client inventory

### Web (`scriptliv_web`, Next.js)
Routes found (VERIFIED, from `app/**/page.tsx`): marketing home, `/pricing`, `/privacy`, `/terms`, `/delete-data`, `/login`, `/register`, `/forgot-password`, `/reset-password`, `/verify-email`, `/s/[token]` (public shared viewer), `/app` (dashboard), `/app/record`, `/app/history`, `/app/history/[id]`, `/app/settings` (+ `payments`, `request-feature`, `connection-help`), `/app/control-room` (admin).

| Feature | Status | Evidence |
|---|---|---|
| Register, login, email verify, forgot/reset password | implemented (mail delivery partial) | routes + API endpoints exist; real Gmail/Resend delivery not tested (DOC-CLAIM, readiness §14) |
| Live recording in browser | implemented, capacity-limited | `/app/record`; relay cap ~3 live streams (DOC-CLAIM) |
| History, rename, delete session | implemented | API `GET/PATCH/DELETE /v1/sessions` (VERIFIED in code) |
| Export | partial: `.txt` only | `history/[id]/page.tsx:68` (VERIFIED) |
| Share link (public, read-only, live view by polling) | implemented | `POST/DELETE /sessions/{id}/share`, `GET /shared/{token}` (VERIFIED) |
| Plans, checkout, retry payment, cancel/resume, invoices | partial: sandbox only | endpoints exist; see §5 |
| Settings, delete account, feedback | implemented | `DELETE /v1/me`, `POST /v1/feedback` (VERIFIED in code) |
| Admin control room | implemented | `routers/admin.py` analytics/users/sessions |
| AI summary, action items, Q&A, search, speaker labels | ABSENT | grep for summary/diariz/speaker_label found only usage "summary" and pricing copy |

### Android / iOS / desktop (`st_transcribe_app`, Flutter)
Screens (VERIFIED): auth gate, login, home, live session, platform session, history, transcript detail (download), viewer (shared link), settings (+ sections, help), splash.
- Android: debug build, live transcription, deep link, background/foreground cycles on one phone, login screen only (DOC-CLAIM, readiness §12). Logged-in recording after latest changes, backgrounded recording, network switching, Play signing: NOT TESTED.
- iOS: no build, no test, no URL scheme or universal links. Status: **unverified / planned**. Flutter folder exists; platform folders for macOS, Windows, Linux, web also exist but no evidence they build or are shipped.
- Flutter unit/widget tests exist (9 files under `st_transcribe_app/test`); not re-run.
- Legacy local mode (no `SL_API_HTTP` dart-define) still in code.

### Browser extension / meeting-bot / desktop capture
ABSENT. Spec Phase 1 scope, not Phase 0.

## 3. Backend and data-flow map (from code and docs)

```
Web / Flutter --HTTPS--> scriptliv_api (FastAPI, :8790) --> MongoDB Atlas (db scriptliv_staging)
      |                         ^   |
      |  JWT                    |   +--> email adapters (Gmail API / Resend), payments (Stripe adapter + Cashfree adapter)
      +--WebSocket--> relay (asyncio websockets, :8772)
                        |  authorizes session via API /internal/sessions/start (X-Relay-Secret)
                        |  reports cumulative seconds every 10 s via /internal/usage (HTTP, urllib)
                        +--> VAD-buffered utterances --> engine:
                              - parakeet: whisper.cpp Parakeet via ctypes (benchmarked; default)
                              - eou120m: streaming worker on :8780 (docs); source stream_worker.py NOT in git (copy found outside repo, untracked)
                              - optional refine: Nemotron worker or Canary-Qwen worker, both claimed on :8781 by different docs
                        +--> SQLite (relay-local transcripts.db, source for live replay)
                        +--> core/mongo_mirror.py: DIRECT pymongo connection from the relay to Atlas when MONGODB_URI is set
                             (background queue; sessions + transcript_events; not via the API)
Atlas (owner-reported): MongoDB 8.0.39, AWS ap-south-1 (Mumbai), 3-node replica set, backups inactive, 1 Search index.
Compute today: local processes on the owner's Windows laptop + Cloudflare tunnel. No live cloud backend or relay found.
Deploy: deploy/Caddyfile + docker-compose; combined_proxy.py; Cloudflare tunnel (README). CI: .github/workflows/ci.yml
```

Component facts:
- Collections (from `db.py` indexes, VERIFIED): users, throttle, subscriptions, usage_sessions, usage_minutes, usage_ledger, addons, sessions, transcript_events (+ others).
- Metering: per-second, session reservation, fail-closed (DOC-CLAIM, tests exist).
- Audio persistence: no evidence that raw audio or chunks are stored; transcript text events are stored. The spec requires "persist chunks before acknowledging" — **ABSENT in current design** (UNVERIFIED pending relay read). Treat as a gap to confirm in Phase 1.
- Reconnect/resume: relay and clients have reconnect-related code (files mention it); semantics not verified against the spec's session state machine.
- Summary / Q&A / notifications / search: ABSENT.
- Notifications: email only (verification, reset, billing).

## 4. Performance baseline (reused, not re-measured)

From `docs/performance/` (VERIFIED earlier this engagement, small samples):
- One speaker uses about 2.6 cores; 2+ speakers saturate 4 vCPU. Two-process layouts did not help.
- No tested layout met all provisional latency thresholds, even N=1.
- Relay cap default 3; 5 streams with no cap failed all (readiness §11, DOC-CLAIM).
- Cost: about $0.24 per speaker-hour on Fargate 4 vCPU/8 GB at one speaker per task.

Not yet measured (spec asks): first-word latency with a clean method, partial-update latency, finalization latency, dropped-audio rate, queue wait, GPU numbers, cost per audio hour at production concurrency.

## 5. Billing and payments
- Both a Stripe adapter (`payments.py`) and a Cashfree adapter (`payments_cashfree.py`) exist; Cashfree has a webhook route. `docs/SCRIPTLIV_PLATFORM.md` still says "Stripe adapter" and "payments not configured". The spec lists Cashfree sandbox as the documented baseline. **Doc drift: confirm which provider is primary.**
- Neither adapter has been verified against a live provider in test mode (DOC-CLAIM in both the code docstring and readiness §14).
- Plan prices/minutes in spec are historical, not approved.

## 6. Open discrepancies found
1. Payments: Stripe vs Cashfree (see §5).
2. Spec baseline says Parakeet relay; docs/README show a second streaming path (EOU 120M + Nemotron refinement) that `docs/SCRIPTLIV_PLATFORM.md` and the staging launcher describe as the customer path (the platform doc says `STT_ENGINE` must not be `parakeet` for customer sessions). The code does not enforce this, and which engine customer sessions actually use has **not been verified** (as first written 2026-12-03: "the customer ASR path is undefined; ADR-004, N-07". Corrected 2026-12-04: the V1 architecture is selected under D-17; the deployed runtime configuration remains unverified, N-07). Two ASR paths to reconcile in an ADR. **Update 2026-12-04:** the owner confirmed the V1 customer-facing architecture as Parakeet TDT v2 plus Canary Qwen 2.5B refinement (D-17). The `SCRIPTLIV_PLATFORM.md` statement above therefore does not describe V1, and it has not been edited. Architecture selected; reproducibility, model provenance, accuracy and latency validation, deployment configuration and infrastructure readiness remain open (N-07).
3. `docs/SCRIPTLIV_PLATFORM.md` still says "Not committed" while the repo now has history on `reliability-refactor`.
4. `.github/workflows/ci.yml` triggers on `main` and `reliability-refactor`; `origin/main` is 76 commits behind this branch, and `origin/phases` has 1 commit this branch lacks (not inspected).
5. (Resolved: Flutter SDK constraint is satisfied; platform doc is stale.)
6. `personal_limit` enforcement disabled since 2026-11-26 (`usage.py`); platform doc still says it blocks sessions. See decision register N-01.
7. Throttle is Mongo-backed and shared (`throttle.py`); platform doc says in-memory.
8. Payments: `docs/SCRIPTLIV_LAUNCH_INPUTS.md` says India-first with Cashfree and GST. Billing is now ON HOLD by owner decision (D-01).
9. Updated by `PHASE0_DECISION_REGISTER.md` where they conflict (V1 scope, exclusions, holds).
10. **Customer ASR path: architecture selected 2026-12-04 (D-17: Parakeet TDT v2 plus Canary Qwen 2.5B refinement), but the docs still disagree and readiness is open (N-07).** Before that decision the path was undefined across docs (Parakeet alone; EOU + Nemotron; Parakeet + Canary), and the streaming worker source is missing from git. It was **located 2026-12-03** outside the repo at `stt\asr_worker\stream_worker.py` (untracked; version match with staging unproven). See `PHASE0_ASR_REPRODUCIBILITY.md` §7. CI built an unpinned whisper.cpp fork until `13e5801` (N-05; fork identity resolved 2026-12-04 and the pin committed and pushed in `13e5801`).
11. **Atlas facts supplied by the owner (not verified live):** Mumbai, 3-node replica set, backups inactive, 1 Search index, no linked App Services. Earlier text that said the region was unknown, or that there is no replica set, is superseded. See `PHASE0_ATLAS_REGION_AND_BACKUP.md`.
12. **Search index has no repo evidence** (no `$search`, no index definition). Created outside the repo.
13. **Relay writes to Mongo directly** (`mongo_mirror.py`), not only through the API. Both processes need Atlas network access.
14. `docs/architecture/ACCOUNT_DELETION.md` and ADR-002 assume no replica set / no transactions; reconcile with the replica-set fact (documentation only).
15. **No active Atlas backup configuration is reported (owner); restore capability is unconfirmed; RPO and RTO are undefined.** Retained snapshots were not independently checked. Runbook §7 target (PITR >= 7 days, tested restore) is unmet. Atlas tier, backups, data size and recovery strategy are **Pending — Owner Decision**; Atlas stays unchanged.
16. `personal_limit`: lifetime-promo defect reproduced and already fixed in `d324c1e`; the full reported symptom is not explained. See `PHASE0_PERSONAL_LIMIT_ANALYSIS.md`.
17. Consent: no stored first-recording acknowledgement or viewer banner. Requirements drafted in `PHASE0_CONSENT_UX_REQUIREMENTS.md` (legal wording pending). Registration consent is not stored; turning sharing on has no confirmation (code read, not run on a device).
18. **Relay viewer ignores share revocation and deletion** (N-13): it checks the session id, plus an access code only where one was set (web-recorded sessions set none), and replays from relay SQLite. Inferred from code, not tested. This contradicts consent requirement C4 and the public Privacy and delete-data text.
19. **Account deletion leaves records** (N-12): the cascade excludes `payments`, `feedback`, `email_deliveries`, `throttle` and `provider_events`; the relay SQLite has no owner column and is never pruned. Retention decisions pending. Findings only.
20. **Native ASR path is not covered by CI** (N-11): fixtures never in Git; local status of the 2 native `test_engines` tests UNKNOWN.
21. **Streaming worker identity:** the located `stream_worker.py` has an earlier-source compiled cache and cannot be tied to the staging log (UNVERIFIED); `multitalker` is advertised config only and unsupported.
22. **Backup and recovery** (N-14): public "backups overwritten on their normal cycle" claim is unsupported; relay SQLite likely lost on container recreate (`docker-compose.yml` mounts no data volume; read, not run); TTL indexes only on `throttle` and `email_tokens`.
