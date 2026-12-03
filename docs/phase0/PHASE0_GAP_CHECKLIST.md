# Phase 0 — Outstanding-gap checklist

Draft (first committed in `0adae4f`). Evidence baseline: `reliability-refactor` @ `a46c582`; HEAD `38ddb65` = `origin/reliability-refactor`, all five CI jobs green on it (run 47156416179). Date: 2026-12-03.
Owner's 12 closure items, with state after this pass. States: DONE (evidence gathered), PARTIAL, BLOCKED, HUMAN, OPEN.

| # | Item | State | Findings / next step |
|---|---|---|---|
| 1 | Skipped tests (4 API, 13 relay) | DONE (investigated) | **API 4**: all skipped because `personal_limit` enforcement was disabled 2026-11-26 (`test_promo.py:88,100`; `test_usage.py:92,134`). This is a known unresolved bug (N-01), not a harmless skip. **Relay 13**: all need the native Parakeet library (`parakeet.dll`), the ~669 MB model, the JFK sample or fixtures (`test_engines.py:57`, `test_phase7_asr.py:171,184,235,242`). Environment-dependent; the native ASR path is not covered by CI. Personal-limit root cause investigated (`PHASE0_PERSONAL_LIMIT_ANALYSIS.md`): one defect reproduced and already fixed, full symptom unexplained, fix proposed not applied. Next: owner runs or approves the read-only data queries in that doc §11 |
| 2 | Web lint, typecheck, build | DONE | `tsc --noEmit` clean, lint clean, `npm run build` exit 0, `npm test` 28 passed |
| 3 | Flutter reproducible environment, analysis, tests | DONE (fix `c2d2773` pushed; CI `app` job passed) | Installed Flutter 3.44.6 / Dart 3.12.2 satisfies `pubspec.yaml` (`^3.12.0`), so the earlier doc claim of a mismatch is stale. Historical, at `a46c582`: `pub get` on 3.44.6 rewrote `pubspec.lock` (4 transitive packages) and I reverted it each time. Resolved: the owner approved regenerating the lock under 3.44.6, it is part of `c2d2773`, `flutter pub get --enforce-lockfile` passes, and the lock was unchanged after verification. At `a46c582`: `analyze` 5 info, 0 errors; `test` 69 pass, 1 fail (promo panel needed `INTER_TTF`). **Fix approved by the owner and committed as `c2d2773` (pushed):** vendored Inter 4.1 OFL fixture, temp-dir output, stronger assertions, CI pinned to Flutter 3.44.6 with `--enforce-lockfile`, `pubspec.lock` regenerated under 3.44.6 (4 transitive packages). Local result: `analyze` 4 info, 0 errors; `test` 71 of 71 pass with no environment variables. **GitHub CI observed:** the `app` job passed (`pub get --enforce-lockfile`, analyze, test) in runs 47149890445 and 47156416179; CI test counts not seen. See `PHASE0_FLUTTER_TEST_ENV_PROPOSAL.md` |
| 4 | Docker image builds | PARTIAL | GitHub CI `images` job succeeded (runs 47149890445 and 47156416179): `scriptliv_api`, `scriptliv_web` and the relay image (`relays_phase7c/Dockerfile`, whisper.cpp fork fetched unpinned, N-05) all built. A successful build does not show the image runs, and the relay image does not exercise ASR. Local builds not run: Docker daemon not running; the owner can start Docker Desktop if a local build is wanted. (An earlier version of this row said the relay image build was not in CI; that was wrong) |
| 5 | ASR path and reproducibility | OPEN (investigated, ADR-004 drafted) | Three candidate customer paths, docs disagree (N-07). Parakeet: partly reproducible (whisper.cpp unpinned in CI, model untracked and unchecksummed, N-05). EOU + Nemotron: **not reproducible from git**; `stream_worker.py` never committed (N-06) but **located 2026-12-03 outside the repo** (`stt\asr_worker\`, untracked, secrets-clean, protocol-compatible; version match with staging unproven, lacks `multitalker`). Parakeet + Canary: partly, env unpinned and GPU needed. See `PHASE0_ASR_REPRODUCIBILITY.md` §7. Owner must confirm that file is the staging version, approve tracking it, and choose the launch path |
| 6 | Consent and recording indicator | PARTIAL (requirements drafted) | `PHASE0_CONSENT_UX_REQUIREMENTS.md`: first-recording acknowledgement (A1-A7), recording-state visibility (B1-B6), shared-viewer notice (C1-C6), owner-helper text (D1-D3), acceptance tests. All wording is placeholder `[LEGAL]`; lawyer questions listed. Not implemented, not approved |
| 7 | `/internal/*` exposure | PARTIAL | Production Caddyfile returns 404 for `/internal/*` and `/sl/internal/*`; docker-compose does not publish port 8790. That is configuration reading only. The docs' "restrict at network level" is therefore done in the deploy files but **not tested against a live deployment**; the staging setup (combined proxy / tunnel) was not checked. Residual: the relay-to-API call still depends on one shared secret |
| 8 | Rate-limit documentation | DONE | `throttle.py` stores hits in Mongo (`throttle` collection, TTL index), shared across workers; keyed by account/email and IP; `X-Forwarded-For` trusted only with `SCRIPTLIV_TRUST_PROXY=1`. `docs/SCRIPTLIV_PLATFORM.md` "in memory per process" is stale. Next: correct the doc |
| 9 | Database and infrastructure regions | PARTIAL | Atlas: Mumbai `ap-south-1`, MongoDB 8.0.39, 3-node replica set (OWNER-provided, not verified live). AWS: ap-southeast-2 (Sydney), fixed by account type, production stack torn down. **No live backend or relay region exists**: staging is a laptop plus Cloudflare tunnel. Vercel region unpinned. Cross-region risk is prospective and unmeasured; measurement plan in `PHASE0_ATLAS_REGION_AND_BACKUP.md` §3. Owner action: tier, Search index details, compute plan, approve measurement |
| 13 | Atlas tier, backups, data size, recovery strategy (added) | **Pending — Owner Decision** (deferred 2026-12-03) | Atlas stays unchanged: no upgrade or downgrade, no paid backups, no region change, no migration. Facts: no active backup configuration reported (OWNER); retained snapshots unverified, so restore capability unconfirmed; RPO/RTO undefined; runbook §7 unmet; no logical export; retention interacts with deletion `[LEGAL]`. Does not block other Phase 0 work. See `PHASE0_ATLAS_REGION_AND_BACKUP.md` and D-16 |
| 10 | Unresolved policies and ADRs with owners/status | DONE (drafted) | `PHASE0_DECISION_REGISTER.md`, `PHASE0_PROPOSED_ADRS.md` |
| 11 | WER study plan | DONE (drafted) | `PHASE0_WER_STUDY_PLAN.md` |
| 12 | Human / legal / security review items | DONE (listed) | See section below |

## Items that require humans (not done, not claimed)

| Item | Who |
|---|---|
| 15 customer interviews across recruitment, technology delivery, sales | Owner / product |
| 5 observed workflows with consent | Owner / product |
| Legal review of Terms, Privacy, retention schedule, consent wording, recording-law implications | Lawyer |
| Penetration test and incident-response plan review | Security reviewer |
| Atlas tier, Search index details, region confirmation, backup decision and a tested restore | Owner (Atlas console) |
| ~~Locate `stream_worker.py`~~ done (parent folder). Owner to confirm it is the staging version, say whether `multitalker` ever worked, approve adding it to the repo, and choose the launch ASR path | Owner |
| Run or approve the `personal_limit` read-only data queries | Owner |
| Payment provider selection and test-mode run | Owner (billing on hold) |
| Labelled audio supply for the WER study | Owner (or approved sourcing) |
| Provide Docker Desktop / `aws login` if further checks are wanted | Owner |

## Other drift found (documentation only; nothing edited in repo docs)

- `docs/SCRIPTLIV_PLATFORM.md`: says "Not committed"; says personal limit blocks sessions (disabled, N-01); throttle in memory (stale); Flutter SDK mismatch (stale); "Stripe adapter" vs Cashfree.
- `docs/SCRIPTLIV_RELEASE_READINESS.md` blocker 4 "move throttling to shared storage": already done.
- CI triggers on `main` and `reliability-refactor`; `origin/main` is behind this branch and `origin/phases` has a commit this branch lacks (not inspected).

## Phase 0 exit gate (spec)

| Condition | State |
|---|---|
| Current build reproducible | **CI checks:** all five GitHub CI jobs (api, web, app, relay, images) pass for the covered components at `38ddb65` (run 47156416179). **Overall build and ASR reproducibility remain PARTIAL** because native ASR coverage, external model dependencies and the untracked streaming worker remain unresolved: CI does not cover the native ASR path (13 relay skips) or `personal_limit` (4 API skips); whisper.cpp is unpinned in CI (N-05); model checkpoints are unpinned and unchecksummed; the EOU + Nemotron streaming worker is **not** reproducible from git (N-06; source located outside the repo, untracked). Detail: the relay job was red at `0adae4f` from an undeclared test dependency (`mongomock`), fixed in `38ddb65`; Flutter 71/71 locally and the `app` job green in CI; Docker image builds green in CI, local Docker not run |
| Critical risks known | Yes, and now sharper: restore capability unconfirmed, no active Atlas backup configuration reported, retained snapshots unverified (D-16), personal_limit root cause only partly explained (N-01), consent gap (N-03), customer ASR path undefined (N-07), unmeasured Atlas/compute split (D-08) |
| Launch scope agreed | Yes for V1 (D-02, D-03); policies, region and backups still REQUIRES APPROVAL |
| Baseline measurements exist | Partial: performance/cost (Parakeet path only); no WER, no EOU+Nemotron capacity, no DB latency, no failure-rate data |

Phase 0 documentation was first committed in `0adae4f` and pushed together with the owner-approved Flutter-only commit `c2d2773`; the relay requirements fix `38ddb65` was pushed afterwards. This CI-record update is a separate docs-only commit on top of `38ddb65`, committed locally and not yet pushed. Phase 0 remains open; Phase 1 has not started.
