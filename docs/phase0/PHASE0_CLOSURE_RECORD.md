# Phase 0 — Closure record (closed with known exceptions)

Date: 2026-12-04. Branch `reliability-refactor`. Status: **Phase 0 closed administratively by owner directive, with known exceptions.** This is a closure of the Phase 0 *process*, not a claim that the exit gate passed and not a launch approval.

## 0. What this record is and is not

- **Is:** the single consolidated statement of what Phase 0 did and did not establish, the risks carried forward, and what must be resolved before any external customer launch. It uses only evidence already in `docs/phase0/` and the repository; no new investigation, run or measurement was done to write it.
- **Is not:** an audit sign-off. The exit-gate conditions (section 7) are **not all met**. It does not approve Phase 1, production deployment, infrastructure spend, any AWS or Atlas change, or a launch. It does not turn any documented risk into a resolved one, and it does not turn any proposed ADR into approved architecture.
- **Owner boundary (kept verbatim):** closing Phase 0 does not mean the unresolved security and data-protection issues are safe for an external launch.
- **Git state at writing.** `origin/reliability-refactor` is `13e5801` (CI run 47320466584 green on all five jobs, conclusions only). The local branch is **ahead of it and unpushed**: `bd3a36b` and `ded2663` (both docs only), then `a46efa2` (the C-04 code and tests, committed locally with the owner's approval). Before the commit that adds this record, HEAD was `a46efa2`, three commits ahead. This record and the register and checklist edits go in that following docs-only commit; `git log` is authoritative for the hash. Nothing is pushed or deployed, and a push needs separate approval. This supersedes the earlier "latest local commit is `bd3a36b`, one ahead" wording in the register and gap checklist.

## 1. Label key

| Label | Meaning |
|---|---|
| TESTED | Automated tests ran and passed locally (or CI conclusions seen). Says nothing about live behaviour unless stated |
| UNTESTED | Written or read only; nothing run, or not run live |
| SELECTED | Owner chose it. A decision, not evidence that it works |
| DEFERRED | Known gap, owner chose not to act in Phase 0 |
| PENDING | Needs something not yet done (an approval, a pin, a run) |

## 2. Completed work

| Item | Label | Evidence |
|---|---|---|
| Baseline code evidence at `a46c582`: API 367 pass / 4 skip; relay 214 pass / 13 skip; web 28 pass, `tsc`, lint, build clean | TESTED (local) | Register section 1 |
| Flutter test reproducibility fix (`c2d2773`): 71/71 locally, CI pinned to Flutter 3.44.6, lockfile enforced | TESTED (local and CI `app` job conclusion) | N-02 |
| Relay CI red-to-green (`38ddb65`, undeclared `mongomock`) | TESTED (CI conclusion) | Register section 1a |
| whisper.cpp fork identity resolved and CI pinned to `231638a0717b7822784297e5980965ffcec05810` (`13e5801`) | TESTED (CI conclusion); fork identity verified two ways | N-05 |
| All five CI jobs (api, web, app, relay, images) green at `13e5801`. Conclusions only; CI test counts never seen. A green image build does not show the image runs | TESTED (build) | Register section 1a |
| Decision register D-01 to D-17, issues N-01 to N-14, ADR drafts, WER study plan, consent requirements, Atlas analysis, AWS inventory, personal-limit analysis | Documented | `docs/phase0/` |
| V1 scope and exclusions (D-02, D-03); V1 ASR architecture (D-17) | SELECTED | Section 6 |
| **C-04 relay viewer sharing gate** (local code only, section 4) | TESTED locally, UNTESTED live, COMMITTED LOCALLY (`a46efa2`, unpushed), UNDEPLOYED | Section 4 |

## 3. Not completed (stated plainly)

- The Phase 0 audit is **not signed off**.
- **Backup and restore:** no active Atlas backup configuration is reported, the tier is owner-reported as Free, restore has never been tested, and RPO and RTO are undefined (D-16, N-14). Atlas stays "Pending — Owner Decision".
- **ASR (C-02, C-03):** Parakeet v2 + Canary Qwen 2.5B is **selected, not validated and not reproducible**. The only measurements (performance, cost) are for Parakeet **v3**. They are **not** a v2 + Canary baseline. No WER was measured; the refinement gain is unmeasured; no v2 latency baseline exists in the tree. The pair has not been pinned, launched or verified end to end (N-07).
- **Retention and deletion (C-05):** gaps recorded, none remediated (section 5).
- **`personal_limit` (C-06):** root cause unproven; the read-only data queries Q1 to Q5 were never run (no authorized operator).
- **Consent:** requirements drafted; no first-recording acknowledgement decision, nothing implemented.
- **Human items:** 15 customer interviews, 5 observed workflows, legal review, incident-response review, Atlas console verification: not done.
- **Billing:** on hold (D-01); no provider approved.
- No live backend or relay host exists. Staging runs on the owner's laptop behind a tunnel.

## 4. C-04 sharing fix (committed locally as `a46efa2`; unpushed and undeployed)

Finding N-13: the relay viewer websocket checked only a well-formed session id and, where set, an access code. It ignored share revocation, transcript deletion and account deletion, and replayed from relay SQLite.

Fix (local code edit only; files: `relays_phase7c/core/viewer_gate.py` (new), `relays_phase7c/core/session_manager.py`, `scriptliv_api/app/routers/internal.py`, plus tests in `relays_phase7c/tests/test_viewer_gate.py` (new) and `scriptliv_api/tests/test_api.py`):

- The relay asks the API (`POST /internal/v1/sessions/viewable`, relay-secret authenticated) before admitting a viewer and every 10 s while connected. The API says viewable only if the session row exists, a share link is currently set, and the owner account is not tombstoned or gone.
- **Share generation:** the API also returns a digest of the current share token (first 16 hex characters of its SHA-256; the token never leaves the API). A viewer is bound to the generation they were admitted under and is dropped when it changes, so revoke-then-re-share does not let an earlier viewer carry on.
- **Fail closed:** a new viewer is refused on API error, unknown state, an old API without `generation`, or a malformed reply (a database error is HTTP 500, never an allow). Close codes: 4401 not shared, 1013 try again later. A connected viewer survives a short outage for 60 s, then is closed. An unexpected error in the recheck is treated as "could not verify".
- **Accepted windows (two distinct guarantees):** (1) with a healthy API, a connected viewer is dropped within about 15 s of a revoke, delete, re-share or account deletion (10 s recheck plus 5 s cache); a revoke between the admission check and the end of history replay is caught by the first recheck. (2) During an API outage that guarantee does not hold: a connected viewer is kept for up to 60 s (the grace), so revocation can be delayed by up to 60 s plus one recheck interval, and a new viewer is refused throughout. The 15 s figure must not be quoted as the outage behaviour.
- **Not protected:** the legacy path without accounts (gate off when `billing.enabled()` is false). Relay SQLite retention and the missing owner column (C-05) are unchanged.
- **Deploy order if ever approved:** API first, then relay. A new relay against an old API refuses every viewer.
- **Tests (local):** 19 relay gate tests and 4 API tests (generation, database error, share state, tombstoned owner); full suites in section 8. Never run against a live relay or API.

## 5. Accepted and deferred gaps; known security and operational risks

Everything here is a **known, unresolved risk**. "Deferred" means the owner chose not to act in Phase 0, not that it is safe.

| ID | Risk | State |
|---|---|---|
| C-01 / D-16 / N-14 | No verified backup or restore; Free tier (owner-reported); public delete-data page claims backups are overwritten on a cycle, unsupported; relay SQLite `transcripts.db` likely lost on container recreate (file read, not run); TTL indexes only on `throttle` and `email_tokens` | PENDING owner decision; nothing changed |
| C-05 / N-12 | Account deletion does not cover `payments`, `feedback` (email plus free text), `email_deliveries`, `throttle`, `provider_events`; relay SQLite has no owner column and is never pruned; no admin audit trail; customer JWT is sent as a websocket `?token=` query parameter (web and Flutter), whether any proxy logs it is unverified; no per-token revocation list (7-day expiry); an expired access token exists in git history (commit `7480cfe`) | DEFERRED; no remediation, scrubbing or rotation approved |
| N-08 | Atlas Search index exists per the owner, absent from the repo; if it covers transcript text, privacy and deletion scope widens | UNVERIFIED |
| C-06 / N-01 | `personal_limit` enforcement disabled for everyone since 2026-11-26; 4 API tests skipped; one defect reproduced and fixed (`d324c1e`), full root cause unproven; Q1 to Q5 not run | **Enforcement stays disabled until a fix is verified.** Usage limits are not enforced meanwhile |
| C-04 residual | Fix committed locally (`a46efa2`) but not pushed, deployed or verified live; legacy no-account path unprotected; relay SQLite replay data persists | See section 4 |
| N-03 | No stored consent: registration stores no terms acceptance, no first-recording acknowledgement, no indicator for shared-link viewers, no confirmation when sharing is turned on | PENDING owner decision and `[LEGAL]` |
| N-11 | Native ASR path not covered by CI; 13 relay skips locally; fixture WAVs never committed; the 2 native `test_engines` tests' result is UNKNOWN | DEFERRED; manual pre-release gate |
| N-06 | `stream_worker.py` (EOU + Nemotron) never committed; not the V1 path | Not adopted; not added to the repo |
| D-08 / C-07 | Data region: **Mumbai `ap-south-1` provisional for V1 data (owner, 2026-12-04)**. Compute placement deferred; no migration. If compute lands in Sydney, cross-border transfer needs `[LEGAL]` review | PROVISIONAL |
| Operational | Staging on a laptop; no production host or GPU; Vercel region unpinned; four ASR launchers disagree; whisper model file and Canary checkpoint source/revision untracked | Open |

## 6. Final V1 scope

**SELECTED (owner):** web + Android; English only; real-time transcription; transcript history; editing; sharing; usage management (D-02). **Excluded (future roadmap only):** iOS, diarisation, AI summaries and action items, transcript Q&A, external integrations (D-03). **ASR:** Parakeet TDT v2 primary, Canary Qwen 2.5B refinement (D-17). No raw-audio storage (D-05). Billing on hold (D-01, D-04). Pricing, retention schedule and sharing and consent policy are **not agreed** (they need owner approval).

## 7. Exit gate, honestly stated

| Condition | State at closure |
|---|---|
| Current build reproducible | PARTIAL. CI green for covered components; native ASR, model files, Canary pin and the V1 pair are not reproducible |
| Critical risks known | Mostly known. Known is not fixed: nothing in section 5 is remediated |
| Launch scope agreed | PARTIAL. Scope and ASR architecture selected; retention, sharing and consent policy, pricing, subprocessors and release plan not agreed |
| Baseline measurements exist | PARTIAL. Parakeet v3 only; no WER; no v2 + Canary baseline |
| Audit signed off | **NO** |

## 8. Test evidence for this record

Local, Python 3.13.5, no model, GPU, network or database. Relay suite run with the 3 native `test_engines` model tests deselected (not run; their result stays UNKNOWN).

| Suite | Result |
|---|---|
| API | 371 passed, 4 skipped (the 4 are the `personal_limit` skips) |
| Relay | 231 passed, 12 skipped, 3 deselected (measured after the final C-04 edit) |

The numbers are local only, not CI. The C-04 gate has never been exercised against a live relay, API or database.

## 9. External-launch blockers (all must be resolved or explicitly risk-accepted by the owner)

1. **Backup and restore:** an active backup, a tested restore, defined RPO and RTO, and the public backup claim made true or removed.
2. **C-04 fix:** reviewed, committed, deployed API-first then relay, and verified against a live deployment; decide what to do about the legacy no-account path.
3. **Retention and deletion (C-05):** a retention schedule (`[LEGAL]`); deletion covering the collections listed in section 5; relay SQLite owner column, volume and pruning; the websocket JWT query-parameter ticket decision; the token in git history.
4. **Consent:** first-recording acknowledgement, stored terms acceptance, shared-viewer notice, `[LEGAL]` wording.
5. **Usage limits:** Q1 to Q5 run by an authorized operator, root cause established, fix verified, enforcement re-enabled.
6. **ASR:** pin and reproduce Parakeet v2 + Canary (model provenance, Canary revision, locked environment, one launcher); a WER study on owner-supplied reference audio; a v2 + Canary latency baseline; native-path manual gate run.
7. **Infrastructure:** an approved production host and GPU, a region decision (Mumbai provisional; Sydney compute needs `[LEGAL]`), the Atlas tier.
8. **Billing:** provider selection and a test-mode run (billing is on hold).
9. **Legal and review:** Terms, Privacy, retention and consent wording, incident-response review, cross-border review if applicable.

## 10. Prioritized next development phase (proposal only; Phase 1 is not approved by this record)

1. Land C-04 (review, commit, staging deploy API-first, live verification).
2. Atlas backup and a tested restore.
3. C-05 retention and deletion work, starting with relay SQLite.
4. Consent and sharing UX.
5. `personal_limit` queries, fix and re-enable.
6. ASR pinning, then the WER run, then v2 + Canary baselines.
7. Production host, region and billing provider.

## 11. Owner-only decisions outstanding (listed once)

Commit and push approvals are separate. Already committed locally and unpushed, needing push approval only: `bd3a36b` and `ded2663` (docs only) and `a46efa2` (the C-04 code and tests). The commit that adds this record and the register and checklist edits is likewise local and unpushed. Still needing owner decisions: the push of those commits; deploy order and any deploy; the Atlas tier change and backup; C-05 sub-decisions (retention per collection, relay SQLite retention and owner column, the websocket token ticket, the token in git history); who runs Q1 to Q5; the first-recording acknowledgement; who supplies WER reference audio and approval of each Option A step; `[LEGAL]` review (C-10); human items (C-11).
