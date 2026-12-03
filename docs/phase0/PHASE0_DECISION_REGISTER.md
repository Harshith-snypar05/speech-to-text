# Phase 0 — Decision register and evidence record

Status of this document: DRAFT. First committed and pushed as `0adae4f` (docs only). Section 1 and section 1a were updated afterwards to record the GitHub CI results; that update is a separate docs-only commit on top of `38ddb65`, committed locally and not yet pushed (a push needs its own approval).
Date: 2026-12-03.

## 1. Evidence record (code state all evidence refers to)

| Item | Value | How checked |
|---|---|---|
| Repo | `speech-to-text` (origin `https://github.com/Harshith-snypar05/speech-to-text.git`) | git |
| Branch | `reliability-refactor` | `git rev-parse --abbrev-ref HEAD` |
| Baseline commit | `a46c582642522f63250f96285a6fb15a2a8d6a08` | equals `origin/reliability-refactor`; all Phase 0 evidence below was gathered at this commit |
| Commits after the baseline | `c2d2773` (`test(app): make Flutter tests reproducible; pin CI to Flutter 3.44.6`; owner-approved, Flutter-only: `ci.yml`, `pubspec.lock`, the panel render test and `test/fixtures/fonts/`), `0adae4f` (12 new files under `docs/phase0/`, docs only) and `38ddb65` (`fix(relay): declare mongomock test dependency`; one line in `relays_phase7c/requirements.txt`). HEAD is `38ddb65`, equal to `origin/reliability-refactor` | `git log`, 2026-12-03 |
| Working tree | Clean at `38ddb65` before this update; this update changes only files under `docs/phase0/` | `git status --short`, 2026-12-03 |
| Committed | `docs/phase0/` was first committed in `0adae4f`. The CI-record update to these files is a separate docs-only commit on top of `38ddb65`, committed locally with the owner's approval; its push is not yet approved | — |
| Pushed | `c2d2773`, `0adae4f` and `38ddb65` are on `origin/reliability-refactor`. GitHub CI has been observed on `0adae4f` and `38ddb65` (section 1a). The CI-record update is not pushed; a push needs separate approval | — |
| Side effects during checks | Before `c2d2773`, `flutter pub get` modified `st_transcribe_app/pubspec.lock` and I restored it each time. The owner then approved regenerating it under Flutter 3.44.6; that regenerated lock is part of `c2d2773` | git status |
| Web build | `npm run build` leaves `.next/` locally (ignored build output) | — |

Owner confirmed the intended baseline in this session by asking that `a46c582` be preserved exactly. The results in the next table were gathered at `a46c582`. The Flutter rows are followed by their post-fix values at `c2d2773`. GitHub CI results are in section 1a.

| Check | Result |
|---|---|
| API pytest | 367 passed, 4 skipped |
| Relay pytest | 214 passed, 13 skipped |
| Web `npm test` | 28 passed |
| Web `tsc --noEmit` | no errors |
| Web `npm run lint` | no output (clean) |
| Web `npm run build` | exit 0 |
| Flutter `analyze --no-fatal-infos` | At `a46c582`: 5 info-level issues, 0 errors. At `c2d2773`: 4 info, 0 errors |
| Flutter `test` | At `a46c582`: 69 passed, 1 failed (`test/promo/panel_render_test.dart` needed env var `INTER_TTF`; marketing renderer, not product code). At `c2d2773`: **71 of 71 passed** with no environment variables; `flutter pub get --enforce-lockfile` succeeds; tracked marketing PNG hashes unchanged. Local run. The GitHub CI `app` job also passed (section 1a) |
| Docker image builds | Local: NOT RUN, Docker daemon not running (`dockerDesktopLinuxEngine` pipe missing). GitHub CI: the `images` job succeeded (section 1a) |

## 1a. GitHub CI record (observed 2026-12-03)

Source: the public GitHub Actions API (run, job and step conclusions). Job logs return HTTP 403 without authentication, so CI test counts were **not** seen; the only CI log text I have is the relay error pasted by the owner. Workflow: `.github/workflows/ci.yml`.

| Run | Commit | Result | api | web | app | relay | images |
|---|---|---|---|---|---|---|---|
| 47149890445 | `0adae4f` | failure | success | success | success | **failure** | success |
| 47156416179 | `38ddb65` | success | success | success | success | success | success |

- **Flutter (VERIFIED, step conclusions):** the `app` job passed in both runs on Flutter 3.44.6: `flutter pub get --enforce-lockfile`, `flutter analyze --no-fatal-infos` and `flutter test` all succeeded. This closes the earlier "CI not observed" gap for the Flutter fix.
- **Docker images (VERIFIED, step conclusions):** the `images` job built all three images in both runs: `scriptliv_api`, `scriptliv_web` and the relay image (`relays_phase7c/Dockerfile`, with the whisper.cpp fork fetched with no pinned `ref`). A successful build does not show the image runs, and the relay image does not exercise ASR. The unpinned whisper.cpp finding (N-05) is unchanged. Local Docker builds are still not run (daemon not running). An earlier version of the gap checklist said the relay image build was not in CI; that was wrong.
- **Relay failure at `0adae4f` (VERIFIED, owner-pasted log):** pytest stopped at collection with `ModuleNotFoundError: No module named 'mongomock'`. Cause: `relays_phase7c/tests/test_relay_deletion_barrier.py` (added in `1e8f9b5`) imports `mongomock`, which was declared only in `scriptliv_api/requirements.txt`. The relay job installs only `relays_phase7c/requirements.txt`. The suite passed on the owner's machine because `mongomock` was installed there for the API. Not caused by the Phase 0 commits. By the history, the relay job should have failed since `1e8f9b5` (INFERRED; earlier runs were not inspected).
- **Fix (`38ddb65`):** one line, `mongomock>=4.1`, in `relays_phase7c/requirements.txt`, matching the API pin. A fresh venv built from that file alone gives 214 passed, 13 skipped (Python 3.13.5, local). The relay job then passed in CI (run 47156416179; step conclusion only).
- **Not changed by green CI:** the native ASR path is still untested in CI (13 relay skips) and the `personal_limit` tests are still skipped (4 API skips, N-01).

## 2. Status vocabulary

- **CONFIRMED (owner)**: decided by the owner in this conversation.
- **RECOMMENDATION**: my proposal; not a decision.
- **REQUIRES APPROVAL**: unresolved; nobody may treat it as decided.

## 3. Decisions

| ID | Topic | Status | Decision / current position | Owner |
|---|---|---|---|---|
| D-01 | Payments / billing | CONFIRMED (owner): billing ON HOLD | No live checkout, subscriptions, retries or billing changes. Stripe and Cashfree adapters stay in code, neither approved for live use. Primary provider: REQUIRES APPROVAL. Note: `docs/SCRIPTLIV_LAUNCH_INPUTS.md` describes an India-first, Cashfree, GST-inclusive product, while `docs/SCRIPTLIV_PLATFORM.md` still says "Stripe adapter". Both docs need correcting to state "billing on hold" | Owner |
| D-02 | V1 scope | CONFIRMED (owner) | Web + Android, English-only, real-time transcription, transcript history, editing, sharing, usage management | Owner |
| D-03 | V1 exclusions | CONFIRMED (owner) | iOS, diarisation, AI summaries/action items, transcript Q&A, external integrations. Future roadmap only | Owner |
| D-04 | Pricing, currency, tax | CONFIRMED: no final commercial approval (billing on hold) | Existing INR + 18% GST in `plans.py` is code state, not an approved price | Owner |
| D-05 | Raw-audio storage | CONFIRMED (owner) | None without a separately approved requirement and retention policy | Owner |
| D-06 | Transcript retention | CONFIRMED in part | Keep existing user-controlled history and deletion. Final schedule: REQUIRES APPROVAL (needs review). Runbook section 8 is a draft needing legal review | Owner + legal |
| D-07 | Sharing | CONFIRMED in part | Explicitly user-initiated, never default-on, revocation preserved (verified in code: off by default, token is `secrets.token_urlsafe(16)`). Expiry and access-control requirements: to be investigated before launch (REQUIRES APPROVAL) | Owner |
| D-08 | Data region and compute placement | REQUIRES APPROVAL | Not decided. Facts: Atlas is Mumbai `ap-south-1` (OWNER-provided, not verified live; 3-node replica set; backups inactive; 1 Search index). AWS account region is fixed to ap-southeast-2 (Sydney) per audit, and the production-shaped stack there is torn down. Frontend on Vercel (region unpinned). **No live backend or relay region exists**: staging runs on the owner's laptop. The Mumbai/Sydney split is prospective, not current. Recommendation: measure first (no migration). See `PHASE0_ATLAS_REGION_AND_BACKUP.md` §3 and §8, and section 5 below | Owner |
| D-16 | Atlas tier, backup status, data size, recovery strategy | **Pending — Owner Decision** (deferred by owner 2026-12-03) | Current Atlas setup stays unchanged: no tier change, no paid backups, no region change, no migration, no configuration change. Facts: no active backup configuration is reported (OWNER); previously retained snapshots not independently verified, so restore capability is unconfirmed; RPO and RTO undefined; runbook §7 target unmet. Analysis kept in `PHASE0_ATLAS_REGION_AND_BACKUP.md` for when the owner reopens it. Nothing enabled or purchased | Owner |
| D-09 | ASR direction | CONFIRMED (owner) for testing only | Continue self-hosted ASR for controlled testing. No production infrastructure commitment. Parakeet benchmark is not evidence for the customer-facing EOU + Nemotron path | Owner |
| D-10 | New model / GPU / provider / multi-process | CONFIRMED (owner): not without approval | — | Owner |
| D-11 | Latency thresholds | CONFIRMED (owner) | Provisional engineering goals, not SLAs or unconditional release blockers. Do not loosen to pass a benchmark. Zero missing accepted finals is non-negotiable | Owner |
| D-12 | WER study | CONFIRMED (owner): approved to plan and prepare | See `PHASE0_WER_STUDY_PLAN.md`. No dataset purchase or external cost without approval | Owner |
| D-13 | AWS resources | CONFIRMED (owner): keep for now | No deletion, no new tasks, no AWS changes. AWS credentials not assumed. Inventory in `PHASE0_AWS_RESOURCE_INVENTORY.md` | Owner |
| D-14 | Phase 0 closure | CONFIRMED (owner): not closed, Phase 1 not started | See `PHASE0_GAP_CHECKLIST.md` | Owner |
| D-15 | Execution restrictions | CONFIRMED (owner) | No Phase 1 work, no production code or infra changes, no destructive DB ops, no AWS deletion, no billing change, no commit or push. Docs and ADR drafts only (originally uncommitted; see the update at the end of this cell). **Stays in force until the owner explicitly approves a documentation-only commit of `docs/phase0/`** (no application code, dependency, configuration or unrelated files; push needs separate approval). Atlas is also frozen: no tier, backup, region, migration or configuration change (D-16). **Update 2026-12-03:** the owner approved the Flutter-only commit `c2d2773`, the docs-only commit `0adae4f` and a push of both; the owner then approved the one-line relay requirements commit `38ddb65` and its push. The CI-record update to these docs was approved as a local commit only; its push, and every other commit or push, still needs its own approval | Owner |

## 4. Newly found issues needing an owner decision

| ID | Issue | Evidence | Label |
|---|---|---|---|
| N-01 | `personal_limit` enforcement is disabled for everyone since 2026-11-26 after a false-positive block at about 160 min against a 1000-min cap. Investigated: the lifetime-promo-sum defect was **reproduced** and is already fixed in `d324c1e`, but it does not explain the "briefly 2000" part, so the full root cause is **not proven**. Fix proposed (single-source ledger sum, deny payload, kill switch, decoupled test fixture), not implemented, enforcement not re-enabled. `docs/SCRIPTLIV_PLATFORM.md` still says the limit blocks sessions. 4 API tests skipped | `PHASE0_PERSONAL_LIMIT_ANALYSIS.md`; `usage.py` `_personal_room` returns `inf` | VERIFIED (reproduction on mongomock); root cause partial |
| N-02 | CI `flutter test` would fail: promo panel test needs `INTER_TTF`, and it also writes into a tracked PNG. Proposal: vendored OFL font fixture, temp output, stronger assertion, CI pinned to Flutter 3.44.6. **Committed as `c2d2773` 2026-12-03 and pushed; 71/71 tests pass locally and the CI `app` job passed (runs 47149890445 and 47156416179).** Lock regenerated under 3.44.6 (owner-approved; 4 transitive packages) and `--enforce-lockfile` enabled. RESOLVED | `PHASE0_FLUTTER_TEST_ENV_PROPOSAL.md`; register section 1a | VERIFIED locally and in CI (step conclusions) |
| N-03 | Consent: Terms and in-app help tell the user to only record people who know and to obtain consent themselves. Web record page shows a "Recording" status to the speaker. No stored acknowledgement and no indicator visible to shared-link viewers was found. Requirements A1-D3 drafted; wording and jurisdiction are `[LEGAL]` | `terms/page.tsx:52`, `record/page.tsx:22`; `PHASE0_CONSENT_UX_REQUIREMENTS.md` | VERIFIED (read) |
| N-04 | Docs drift: throttle is already Mongo-backed and shared; Flutter pubspec already `sdk: ^3.12.0` (installed Dart 3.12.2 satisfies it). Platform doc still says otherwise | `throttle.py`, `pubspec.yaml:22` | VERIFIED |
| N-05 | CI `images` job fetches the whisper.cpp fork with no `ref:`, so the relay image is built from whatever the fork's default branch is that day (local HEAD `231638a`). Not reproducible | `.github/workflows/ci.yml` | VERIFIED |
| N-06 | `asr_worker/stream_worker.py` (EOU 120M and Nemotron server) was never committed on any branch, so the streaming path cannot be rebuilt from git. **Located 2026-12-03** at `C:\Users\sriha\snypar\stt\asr_worker\stream_worker.py` (parent folder of the repo, not a git repo; 283 lines, SHA-256 `EA4A96ED...F922`, modified 2026-11-10; no secrets; protocol matches the relay). Still untracked and unpinned. It lacks the `multitalker` model the relay advertises, so it may not be the version staging ran. Adding it to the repo needs separate approval. No worker was running at inspection | `PHASE0_ASR_REPRODUCIBILITY.md` §7 | VERIFIED (read); version match UNVERIFIED |
| N-07 | Docs disagree on the customer ASR path: Parakeet alone (backend doc), EOU + Nemotron (platform doc, staging launcher), Parakeet + Canary (runbook §12); port 8781 is claimed by two different refiners | `PHASE0_ASR_REPRODUCIBILITY.md` §2 | VERIFIED (read) |
| N-08 | Atlas Search index (1) exists per the owner but has no trace in the repo; collection and fields unknown. If it covers transcript text, privacy and deletion scope widens | grep, `PHASE0_ATLAS_REGION_AND_BACKUP.md` §4 | ABSENT in repo; OWNER claim |
| N-09 | Relay opens its own direct Mongo connection (`core/mongo_mirror.py`), separate from the API. Relay default DB name `scriptliv` differs from API `scriptliv_staging`; confirm which databases exist | `mongo_mirror.py:25`, `db.py` | VERIFIED (read) |
| N-10 | `ACCOUNT_DELETION.md` and ADR-002 assume no replica set or transactions; the owner reports a 3-node replica set | doc vs OWNER claim | Docs to reconcile |

## 5. Data-region options (RECOMMENDATION, not a decision)

Facts: Atlas Mumbai `ap-south-1` (OWNER); Vercel region unpinned; AWS account fixed to ap-southeast-2 with no live compute; staging compute is a laptop; users India-first per launch inputs.

| Option | Implication |
|---|---|
| A. Atlas Mumbai + compute at an India-region provider | Short DB hop; adds a non-AWS subprocessor, conflicts with "keep AWS" except for auxiliary use |
| B. Atlas Mumbai + compute on AWS Sydney | Reuses AWS; permanent inter-region hop on every DB call; cross-border transfer `[LEGAL]` |
| C. Move Atlas to Sydney | Collocated; needs a data migration (not approved); farther from India users |
| D. Keep as is, measure first | No change, no spend; recommended |

Conservative default I propose: D, and no migration while restore capability is unconfirmed (a migration with no verified snapshot has no safety net). Full detail: `PHASE0_ATLAS_REGION_AND_BACKUP.md` §8. Pending owner approval.

## 6. Subprocessors known from repo docs (to be confirmed by owner)

MongoDB Atlas (DB; Mumbai per owner; Atlas Search index present), Vercel (web frontend per audit), AWS (ASR relay, ECR, S3 model storage, Secrets Manager, CloudWatch), Resend and Gmail API (email), Cashfree and Stripe (adapters; neither approved), Google (per runbook list). Source: `docs/PRODUCTION_RUNBOOK.md` section 9 and the AWS audit.
