# P3.2.5 Stage 2 — Evidence Package

**Document type: evidence consolidation only. Does not itself accept, reject, or declare complete any
milestone or criterion.** The formal decision lives in a separate document:
`P3_2_5_STAGE_2_OWNER_DECISION_RECORD.md`. Criteria wording and status mapping live in a separate document:
`P3_2_5_STAGE_2_CRITERIA_TRACEABILITY_MATRIX.md`.

Prepared 2026-12-29. Sources: direct repository inspection performed as part of preparing this document
(file reads, `git status`, `pytest` runs, read-only MongoDB queries — all noted individually below as
"independently re-verified this task"), plus the conversation record of this engagement's prior turns,
noted as "owner-provided historical report" wherever this document did not itself re-produce the evidence.

---

## 1. Scope and authorization history

| Date | Event | Source |
|---|---|---|
| 2026-12-16 | P3.2.5 Stage 1 (OAuth foundation, state/PKCE/lifecycle hardening) — implementation complete | `phase3_2_implementation_plan.md` §33 |
| 2026-12-28 | P3.2.4 (Credential Encryption and Local KEK Storage) — **ACCEPTED**, local-pilot scope only | `phase3_2_implementation_plan.md` §35.1 |
| 2026-12-28 | Criterion 14 — resolved via owner-accepted residual risk (Option A), local-pilot scope only, **not** a technical verification | `P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md` §6 |
| 2026-12-28 | P3.2.5 Stage 2 — **AUTHORIZED**, Jira Cloud OAuth 2.0 (3LO), sandbox-only, conditioned on 4 named security design points | `P3_2_5_STAGE_2_OWNER_AUTHORIZATION.md` §12 |
| 2026-12-28 | Jira OAuth gap-closure work (Atlassian contract verification against official docs, `audience`/`prompt` params, accessible-resources/cloud-id resolution, refresh-rotation docstring correction, env-based deployment activation) | This engagement's conversation record |
| 2026-12-28 | Stable callback hostname established: `https://ouch-devouring-unhelpful.ngrok-free.dev/__api/v1/oauth/callback` (fixed ngrok domain, confirmed live and re-bound this engagement) | This engagement's conversation record |
| 2026-12-28 | Real Jira credentials configured in `staging_secrets/api.env` (owner-entered directly, never pasted into chat by design — one exception: `JIRA_CLIENT_ID` was pasted once; confirmed low-risk since client IDs are not confidential) | This engagement's conversation record |
| 2026-12-28 | macOS Keychain KEK provisioned for the first time on this machine, via the existing sanctioned `app.credentials.get_or_create_kek` path | This engagement's conversation record |
| 2026-12-28/29 | Real Jira sandbox OAuth lifecycle executed end-to-end (see §4) | This engagement's conversation record; connector state independently re-verified this task (§4) |
| 2026-12-29 | Refresh error-mapping fix (`502` → `409 reauthorization_required` for local reauthorization refusals) | This engagement's conversation record; code re-verified this task |
| 2026-12-29 | Revocation audit-event accuracy fix (atomic previous-status retrieval; new `revocation_repeated` reason) | This engagement's conversation record; code re-verified this task |
| 2026-12-29 | This evidence package prepared | This document |

**What remains explicitly NOT authorized or NOT done, unchanged:** production deployment; multi-user or
multi-tenant hosting; any OAuth provider other than Jira; P3.2.6; any reinterpretation of Criterion 14 as
technically verified; owner acceptance of P3.2.5 Stage 2 itself (pending — see the decision record).

---

## 2. Implementation evidence

### A. OAuth foundation (`app/oauth_foundation.py`, `app/oauth_lifecycle.py`)

- **Authorization lifecycle.** `CredentialLifecycleStatus` (`pending_authorization`/`active`/`needs_reauth`/
  `revoked`) with `_LEGAL_TRANSITIONS` defining `revoked` as terminal (empty outgoing set). Re-verified this
  task: `transition()`/`_LEGAL_TRANSITIONS` exist but are **not called** by `complete_authorization`/
  `refresh_credential`/`revoke_credential` — these functions construct `OAuthAuditEvent`s directly rather
  than routing through the transition-validation graph. This is an existing design characteristic, not
  something changed by this engagement's work, and is noted here as an observed fact rather than a defect
  assessment.
- **State validation and replay protection.** `_consume_pending` — single atomic `find_one_and_update`
  (filter: `state` matches AND `used=False`; update: `used=True`), closing a previously real two-request
  replay race. Proven under genuine concurrent-process conditions by an existing test
  (`test_concurrent_callbacks_on_the_same_state_only_one_succeeds`), unmodified by this engagement.
- **Connector permission revalidation.** `revalidate_connector_permission` re-checks admin rights at
  callback/exchange time via `app.connectors.get_connector_for_caller`, using `initiated_by_user_id`
  captured on the pending-authorization record at connect time — added this engagement, covered by
  `test_revalidate_connector_permission_raises_when_membership_is_removed_mid_flow`.
  `ConnectorPermissionRevoked` raised distinctly from `ConnectorNotFound`.
- **Adapter registration and provider isolation.** `_ADAPTER_REGISTRY`/`register_adapters`/`get_adapters`,
  defaulting every unregistered provider to `DisconnectedAdapter` (every method raises
  `NotImplementedError`). Re-verified this task: `app/oauth_jira_adapter.py` is the **only** module in the
  repository that calls `register_adapters`, and it registers exactly one provider key, `"jira"`.
- **Atomic refresh-claim behavior.** `claim_credential_for_refresh`/`release_credential_refresh_claim` —
  single `find_one_and_update` on a `refreshing` boolean field, same idiom as state consumption. Proven
  under genuine thread-level concurrency by `test_concurrent_refresh_claims_only_one_succeeds`.
- **Credential persistence and audit-event handling.** `complete_authorization`/`refresh_credential`/
  `revoke_credential` sequence exchange → scope validation → persistence → a best-effort audit write
  (`_best_effort_audit`, swallows and logs an audit-write failure without masking the real operation's
  outcome). `connectors.status` is kept in sync with credential-level state via `_set_connector_status`
  (added this engagement — see §2.A gap note below).
- **Gap found and fixed this engagement:** `connectors.status` (the field `GET /v1/connectors` surfaces
  directly) was never updated by any Stage 2 orchestration function prior to this fix — a connector could
  be fully active with working credentials while still reporting `needs_reauth`. Fixed via
  `_set_connector_status`, called from all three orchestration functions on every real state change.
  Regression tests: `test_complete_authorization_success_persists_and_audits` (extended),
  `test_refresh_credential_success_sets_connector_status_active`,
  `test_refresh_credential_failure_sets_connector_status_needs_reauth`,
  `test_revoke_credential_also_updates_the_connector_status_field`.

### B. Jira Cloud adapter (`app/oauth_jira_adapter.py`)

Official Atlassian contract requirements (verified against `developer.atlassian.com`, fetched 2026-12-28)
vs. this implementation's decisions, kept explicitly separate:

| Item | Official Atlassian requirement | Implementation decision/observed behavior |
|---|---|---|
| Authorization endpoint | `https://auth.atlassian.com/authorize` | Hardcoded module constant `AUTHORIZATION_ENDPOINT` — a fixed, platform-wide Atlassian URL, not deployment-specific, so not made env-configurable |
| Token endpoint | `https://auth.atlassian.com/oauth/token` | Hardcoded module constant `TOKEN_ENDPOINT`, same rationale |
| `audience` parameter | Documented **required**: `api.atlassian.com` | Applied via `ProviderConfig.extra_authorize_params` (a new, generic, provider-agnostic escape hatch on the shared `build_authorization_url`, not hardcoded into that shared function) |
| `prompt` parameter | Documented **required**: `consent` | Same mechanism as `audience` |
| `offline_access` scope | Required in requested scope to receive a refresh token at all | Left to deployment-time `JIRA_SCOPES` configuration — not hardcoded or defaulted; this implementation does not invent a scope list |
| Refresh-token rotation | Documented: rotates on every use | `JiraRefreshAdapter` logs a warning (never raises) if a refresh response omits a new token, since that would contradict documented behavior; does not hard-fail, since this was not independently confirmed by a live call before this correction |
| Accessible-resources endpoint | `https://api.atlassian.com/oauth/token/accessible-resources`, one call returns all accessible sites with each site's cloud `id` | `fetch_accessible_resources()`, called once per connector (not on every refresh) from `JiraCredentialPersistenceAdapter.persist`, best-effort (a failure here never blocks the actual token persistence) |
| Cloud ID → Jira API URL construction | `https://api.atlassian.com/ex/jira/{cloudid}/...` | **Not built** — no code anywhere in this repository makes an authenticated Jira REST API call; that is explicitly out of scope (P3.2.6). This implementation only resolves and stores the cloud id as connector metadata for a future milestone to use |
| PKCE (`code_challenge`/`code_verifier`) | **Not mentioned** in official docs either way | Sent anyway, unconditionally, as defense-in-depth (`ProviderConfig.pkce_required` defaults `True`) — costs nothing if Atlassian ignores it |
| Token revocation endpoint | **Not documented** — Atlassian exposes grant revocation only through the Connected Apps UI, no programmatic endpoint found | `JiraRevocationAdapter` raises `JiraProviderError` unless `revocation_endpoint` is explicitly configured; none is configured in this deployment. This implementation does not guess at a URL |
| `offline_access` echo-back in token response's `scope` field | **Not independently confirmed** either way via official docs | Flagged as an open, unresolved question in the module's own docstring — not resolved by assumption |

**Cloud ID persistence** — observed in the real sandbox run (§4): `connectors.provider_metadata =
{"jira_cloud_id": "8472d45a-390d-4244-936a-b4b2150b79b0", "jira_site_url":
"https://scriptliv.atlassian.net"}`, re-confirmed this task via a direct, read-only MongoDB query against
connector `6b3297df2431b4496d098b6a`.

**Scope validation** — `validate_granted_scopes` (pure function, pre-existing from Stage 1) is called inside
`complete_authorization` before any persistence; a narrowed grant raises `GrantedScopeError` and nothing is
written.

**Provider configuration / environment-based setup** — `app.config.Settings` adds `jira_client_id`,
`jira_client_secret`, `jira_redirect_uri`, `jira_scopes` (env vars `JIRA_CLIENT_ID`/`JIRA_CLIENT_SECRET`/
`JIRA_REDIRECT_URI`/`JIRA_SCOPES`, all empty by default). `configure_jira_from_env(settings)` activates Jira
**only if all four are set** — confirmed by `test_configure_jira_from_env_is_a_noop_if_any_var_missing`
(parametrized over all four fields). Called once from `app/main.py` at import time; logs only whether
activation succeeded, never a value.

### C. Credential security and KEK provisioning (`app/credentials.py`)

- **Keychain identifiers** (re-verified this task, direct file read): service `com.snypar.scriptliv.
  connector-kek`, account `scriptliv-api`.
- **KEK verification.** Provisioned via the existing, pre-authorized `get_or_create_kek()` — generation
  (`secrets.token_bytes(32)`), `SwiftKeychainKEKStore.create()`, built-in readback verification. Observed
  result: type `bytes`, length `32` (AES-256-sized).
- **Independent Keychain readback.** A separate, explicit call to `get_kek()` (distinct from the
  provisioning call) returned a value identical to what was just provisioned.
- **Disposable credential round trip.** One `api_key`-type credential created under a throwaway connector
  id via `create_credential`, decrypted via `decrypt_credential_for_internal_use`, plaintext matched
  exactly.
- **Cleanup.** The disposable credential row was deleted (`delete_one`); absence confirmed by a follow-up
  `find_one` returning `None`.
- **Storage boundary.** The KEK was written only to the real macOS Keychain via the sanctioned
  `SwiftKeychainKEKStore` interface — never to `.env`, source code, MongoDB, or Git. No key material is
  reproduced anywhere in this document or in any prior conversation turn.
- This provisioning event is **new infrastructure state on this machine**, distinct from, and in addition
  to, P3.2.4's own already-accepted Keychain architecture and Criterion 14's residual-risk acceptance — it
  does not reopen or reinterpret either.

### D. Refresh error mapping (`app/routers/oauth.py`)

- **Original behavior (before this engagement's fix):** `decrypt_credential_for_internal_use` raises
  `CredentialNeedsReauth` for any credential whose status is not `"active"` — including a revoked one —
  *before* any provider adapter call is reached. The `/oauth/refresh` router only special-cased
  `CredentialNotFound`; `CredentialNeedsReauth` fell through to a generic `502 provider_refresh_failed`,
  mislabeling a correct local refusal as a provider failure.
- **New mapping:** `CredentialNeedsReauth` → `409 Conflict`, `{"code": "reauthorization_required",
  "message": "This connector must be authorized again before it can refresh its token."}`.
- **Proof the provider adapter is never called for a local refusal:**
  `test_refresh_never_calls_the_provider_adapter_for_a_local_reauthorization_refusal` — a counting fake
  refresh adapter asserts zero calls; confirmed structurally by code inspection too (`decrypt_credential_
  for_internal_use` runs strictly before `adapters.refresh.refresh(...)` in `refresh_credential`, outside
  any exception handler that could suppress the raise).
- **Genuine provider failures still 502**, unchanged: `test_refresh_genuine_provider_failure_still_returns_502`.

### E. Revocation and audit-event semantics

- **Local terminal revocation.** `connector_credentials.update_many(...status: "revoked")` is
  unconditional, independent of provider-call outcome. Unchanged by this engagement's audit-accuracy fix.
- **Provider confirmation.** `provider_confirmed_revoked` is tracked as a fact entirely separate from local
  revocation — `False` whenever no `revocation_endpoint` is configured (true for Jira in this deployment,
  since Atlassian documents none) or the provider call itself fails; `True` only if the provider call
  actually succeeds. Never upgraded to imply provider-side invalidation without evidence.
- **Idempotent repeated requests.** Calling revoke twice produces the identical externally-visible result
  (`revoked: true`, same `provider_confirmed` value) both times — unchanged business behavior.
- **Atomic previous-status retrieval.** `db.connectors.find_one_and_update(..., return_document=
  ReturnDocument.BEFORE)` — same atomic idiom already used by `_consume_pending`/`claim_credential_for_
  refresh` elsewhere in this file; not a new locking mechanism.
- **First revocation event:** `previous_status: "active"` (or whatever the connector's real prior status
  actually was), `new_status: "revoked"`, `reason: "revoked_by_user"`.
- **Repeated-request event:** `previous_status: "revoked"`, `new_status: "revoked"`, `reason:
  "revocation_repeated"` (new `OAuthAuditReason` enum member added this engagement — an extension of a
  closed Python enum's value set, not a change to the stored document shape or a database migration).
- **Concurrency regression test:** `test_two_concurrent_revocations_cannot_both_record_a_genuine_transition`
  — two threads racing the same connector; exactly one records `revoked_by_user`, the other
  `revocation_repeated`, never two `revoked_by_user` events.
- **Append-only audit persistence.** `persist_audit_event` only ever calls `insert_one`; no `update`/
  `delete` call exists anywhere in the audit-event code path. Confirmed by
  `test_revocation_audit_records_remain_append_only_across_repeats` (document count strictly
  non-decreasing across repeated calls) and by direct inspection of `app/oauth_foundation.py` this task.
- **Explicit statement, as required:** local revocation is demonstrated, both in unit tests and in the real
  sandbox run (§4). **Provider-side invalidation of the Jira access/refresh token is NOT confirmed** — no
  Atlassian revocation endpoint is configured or documented, and nothing in this engagement's evidence
  claims otherwise.

---

## 3. Real Jira sandbox lifecycle evidence

**Provenance note, as required:** this lifecycle was executed and reported during this engagement's prior
conversation turns (owner-provided historical report for the narrative/sequence). The **final persisted
state** was independently re-verified this task via direct, read-only MongoDB queries against the real
staging database (not mongomock) — results below are current, not assumed from the earlier report.

| Step | Description | Evidence |
|---|---|---|
| 1 | Connect initiation | `POST /v1/connectors/{id}/oauth/connect` against the live backend, real connector `6b3297df2431b4496d098b6a`, fresh state/PKCE pair generated — historical report |
| 2 | Atlassian consent | Approved by the owner in-browser as `sriharshith.g@snypartech.com` — historical report |
| 3 | Callback and state validation | `GET /__api/v1/oauth/callback` through the live ngrok tunnel, real authorization code and state consumed exactly once — historical report (the raw callback URL, containing a real authorization code, was briefly visible in the chat transcript at the time; the code was already single-use-consumed by the time it was pasted, and is not reproduced in this document) |
| 4 | Connector permission revalidation | `revalidate_connector_permission` executed as part of `complete_authorization` — historical report, consistent with code structure (§2.A) |
| 5 | Token exchange | Real `JiraTokenExchangeAdapter.exchange_code` call succeeded against `auth.atlassian.com/oauth/token` — historical report |
| 6 | Granted-scope validation | Passed (scopes requested: `offline_access read:jira-user read:jira-work`) — historical report. **Re-analyzed this task (acceptance-gap closure, Investigation D):** `validate_granted_scopes` performs an exact-match check against all three requested scopes before persistence; since persistence is independently confirmed to have happened (step 7), Atlassian's real token response's `scope` field must have echoed `offline_access` alongside the other two. This resolves the previously-flagged `offline_access` scope-echo uncertainty — see evidence package §6 |
| 7 | Encrypted credential persistence | **Independently re-verified this task:** `connector_credentials` holds `oauth2_access_token` and `oauth2_refresh_token` rows for this connector, both currently `status: "revoked"`, `version: 2` (reflecting the later refresh and revocation steps below) |
| 8 | Accessible-resources lookup and Cloud ID resolution | **Independently re-verified this task:** `connectors.provider_metadata = {"jira_cloud_id": "8472d45a-390d-4244-936a-b4b2150b79b0", "jira_site_url": "https://scriptliv.atlassian.net"}` |
| 9 | Refresh-token rotation | `POST /oauth/refresh` returned `{"refreshed": true}` — historical report. Whether Atlassian's response specifically rotated the refresh token value, versus the adapter falling back to the prior one, could not be independently confirmed either way (a pre-existing, unrelated logging gap means nothing reaches `logs/api.log` for this process). **Acceptance-gap closure (2026-12-29, Investigation C):** confirmed the persistence layer behaves correctly in EITHER case via a new test (`test_persist_on_refresh_without_a_new_refresh_token_leaves_the_existing_one_untouched`) — if no new token is returned, the existing one is left byte-identical, never cleared or overwritten with an invented value. This resolves the code-correctness half of the question; the historical real-call outcome itself (did Atlassian actually rotate on that specific call) remains unconfirmed, since a new real refresh was not attempted — the only real connector that ever held usable credentials is now revoked |
| 10 | Re-encryption and version increment | **Independently re-verified this task:** both credential rows show `version: 2` (incremented from `1` by the refresh) |
| 11 | Local revocation | **Independently re-verified this task:** `connectors.status = "revoked"`; both credential rows `status: "revoked"` |
| 12 | Idempotent repeated revocation | `POST /oauth/revoke` called twice against this connector, both times before this engagement's audit-accuracy fix existed — **independently re-verified this task:** exactly 2 `oauth_audit_events` rows for this connector carry `reason: "revoked_by_user"` each (both claiming `previous_status: "active"`), which is precisely the inaccurate-audit pattern the later fix (§2.E) corrects going forward. This historical connector's own audit rows were **not** retroactively corrected — append-only audit behavior was preserved, consistent with this task's own instruction not to mutate existing records |
| 13 | Refusal to refresh revoked credentials | `POST /oauth/refresh` on this now-revoked connector returned `502 provider_refresh_failed` wrapping `CredentialNeedsReauth` at the time it was run (before this engagement's refresh-error-mapping fix existed) — historical report. The **current** code (§2.D) would return `409 reauthorization_required` for the identical scenario; confirmed by `test_refresh_of_revoked_credential_returns_409_reauthorization_required`, not re-run against this specific historical connector (doing so would require a fresh OAuth flow, outside this task's authorization) |

**Redaction confirmation:** no authorization code, access token, refresh token, client secret, KEK
material, or full authorization URL (containing `code`/`state`) is reproduced anywhere in this document.

---

## 3b. Gap A closure — fresh authorization + authenticated business-data operation (2026-12-29)

A second, fully fresh OAuth authorization was performed this task specifically to close Gap A (no real
Jira business-data operation had ever been demonstrated — see §6 item 9). **All steps below were performed
and independently verified this task**, not carried forward from an earlier report.

| Step | Evidence |
|---|---|
| Preflight (11 checks) | Repo/branch confirmed (`pre-asr-readiness`); backend live (`PID` confirmed, `cwd` matches this repo); `staging_secrets/api.env` loaded (confirmed `run_staging.py`'s own load path); all 4 `JIRA_*` keys present (names only checked, no values printed); `JIRA_REDIRECT_URI` matches the approved ngrok callback exactly; `JIRA_SCOPES` matches `offline_access read:jira-user read:jira-work` exactly; ngrok+Caddy reachable (`/__api/healthz` → 200 through the tunnel); KEK readable via `get_kek()` (32 bytes, read-only, no write); new connector created fresh (`6b3371eb06c3feecf6f31f22`), confirmed distinct from the 3 pre-existing Jira connectors, none of which were touched |
| Connector creation | `POST /v1/connectors` under a fresh test account — new, not reused |
| First `/oauth/connect` attempt | Authorization URL generated and verified (correct host, `audience`, `prompt`, redirect_uri, scopes, PKCE) — **state expired** before the real Atlassian consent screen was completed (10-minute TTL, `OAUTH_STATE_TTL_SECONDS` in `app/oauth_lifecycle.py`); confirmed root cause via a read-only query showing zero `oauth_pending_states` documents remained for this connector (TTL-indexed deletion, not a replay, not a bug) |
| Second `/oauth/connect` attempt | Fresh state generated; consent completed within the window this time |
| Callback | `GET /__api/v1/oauth/callback` returned `{"validated": true, "status": "active", "detail": "authorization complete; credentials encrypted and persisted"}` |
| State validation, permission revalidation, token exchange, scope validation, persistence | All implied by the successful callback response and independently confirmed by direct MongoDB query: `connectors.status = "active"`; `oauth2_access_token`/`oauth2_refresh_token` both `status: "active"`, `version: 1` |
| Accessible-resources / Cloud ID | `provider_metadata = {"jira_cloud_id": "8472d45a-390d-4244-936a-b4b2150b79b0", "jira_site_url": "https://scriptliv.atlassian.net"}` — same real site as the earlier connector, confirming consistency |
| Audit trail | Exactly one event: `pending_authorization → active`, reason `authorized` |
| **Authenticated business-data operation** | `GET https://api.atlassian.com/ex/jira/{cloudid}/rest/api/3/myself`, Bearer token obtained via `app.credentials.decrypt_credential_for_internal_use` (the existing sanctioned internal path — never returned to any router, never logged). **HTTP 200.** Response field names present: `accountId, accountType, active, applicationRoles, avatarUrls, displayName, emailAddress, expand, groups, locale, self, timeZone` — a genuine Jira identity payload, structurally distinct from the OAuth-internal accessible-resources response. Only the `active` field's value (`true`) and field *names* are recorded here; `accountId`/`displayName`/`emailAddress` values are personal data and are not reproduced |
| Data modification | None — a single GET request; no write, no second request of any kind was made (stop condition honored) |
| Security/persistence verification (post-operation) | Connector remains `active`; both credential rows remain encrypted (`ciphertext` field, `bytes`, lengths 2769/2086 — not plaintext); the 3 pre-existing Jira connectors confirmed unchanged (`needs_reauth`, `needs_reauth`, `revoked` — identical to the pre-operation baseline); exactly 1 audit event exists for the new connector (no incidental refresh/revoke was triggered); KEK was only ever read via the sanctioned `SwiftKeychainKEKStore`, never written, never exported |
| New connector preserved | Left `active`, not refreshed, not revoked, per the explicit stop condition |

**This closes Gap A.** Item #6 of the ten-item final-evidence list (§7 cross-check in the traceability
matrix) is now demonstrated: an authenticated connector operation succeeded, using ScriptLiv's persisted
credentials, against Jira's real business-data API — not merely the OAuth-internal accessible-resources
endpoint.

---

## 4. Test evidence

### Historical reports (as stated by the user's own summary, carried forward unmodified)

| Test scope | Reported result |
|---|---:|
| Refresh-focused API tests | 8 passed |
| OAuth API + foundation + credential tests after refresh fix | 126 passed |
| Full backend after refresh fix | 1,131 passed, 4 skipped |
| Full backend after audit correction | 1,139 passed, 4 skipped |
| Git diff check | Clean |

### Independently re-verified this task (commands run, results recorded separately as required)

| Command | Result |
|---|---:|
| `pytest tests/test_oauth_api.py -k "refresh" -q` | 8 passed, 17 deselected |
| `pytest tests/test_oauth_api.py tests/test_oauth_foundation.py tests/test_credentials.py -q` | **134 passed** — higher than the historical "126" because 8 new revocation-audit-accuracy tests were added to `test_oauth_foundation.py` *after* that historical figure was recorded; this is expected growth, not a discrepancy |
| `pytest -q` (full backend suite, from `scriptliv_api/`) | **1,139 passed, 4 skipped, 0 failed** — exact match to the final historically reported figure |
| `git diff --check` (from repository root) | Clean, exit 0 |

No test was rerun against a real provider or real credentials; all reruns above are mongomock/TestClient-backed, consistent with the existing suite's own stated discipline.

### Acceptance-gap closure additions (2026-12-29) — recorded separately, on top of the above

| Command | Result | Why the count changed |
|---|---:|---|
| `pytest tests/test_oauth_api.py -k "mutation_style" -v` | 3 passed | 3 new Criterion-16 mutation-style tests added this task |
| `pytest tests/test_oauth_api.py tests/test_oauth_foundation.py tests/test_oauth_lifecycle.py tests/test_oauth_providers.py tests/test_oauth_jira_adapter.py tests/test_credentials.py -q` | 224 passed | 223 (prior) + 1 new persistence test (Investigation C) |
| `pytest -q` (full backend suite) | **1,143 passed, 4 skipped, 0 failed** | 1,139 (prior final figure) + 3 mutation-style tests + 1 Investigation-C persistence test = 4 new, 1,143 total. Explicitly accounted for — no unexplained drift |
| `git diff --check` | Clean, exit 0 | — |

---

## 5. Changed-file inventory

Re-verified this task via `git status --short --untracked-files=all` and direct file mtimes. Several files
below were already untracked from the start of this engagement's session (and in one case, from earlier in
this project's history) — ordinary `git diff` produces no output for an untracked file, so file content and
mtime were inspected directly rather than relying on diff output, per this task's own instruction.

| File | Git status | Nature of change this engagement |
|---|---|---|
| `scriptliv_api/app/oauth_foundation.py` | Untracked (`??`) | Adapter registry, permission revalidation, atomic refresh-claim, connector-status sync, revocation audit-accuracy fix |
| `scriptliv_api/app/oauth_lifecycle.py` | Untracked (`??`) | Added `OAuthAuditReason.REVOCATION_REPEATED`; comment correction on `REVOKED_BY_USER` |
| `scriptliv_api/app/oauth_providers.py` | Untracked (`??`) | Added `client_secret`, `revocation_endpoint`, `extra_authorize_params` fields to `ProviderConfig` |
| `scriptliv_api/app/oauth_jira_adapter.py` | Untracked (`??`) | New file this engagement — the only module with real Jira adapters |
| `scriptliv_api/app/routers/oauth.py` | Untracked (`??`) | `/connect`, `/refresh`, `/revoke` routes; 409 reauthorization-required mapping |
| `scriptliv_api/app/credentials.py` | Untracked (`??`) | Pre-existing from P3.2.4; not modified by this engagement's Stage 2 work (consistent with the original authorization's own commitment to call this interface unmodified) |
| `scriptliv_api/app/config.py` | Modified (`M`, pre-existing modification from earlier session work) | Added `jira_client_id`/`jira_client_secret`/`jira_redirect_uri`/`jira_scopes` settings fields |
| `scriptliv_api/app/deps.py` | Modified (`M`) | Added `store_dep` (real `SwiftKeychainKEKStore` constructor for FastAPI dependency injection) |
| `scriptliv_api/app/main.py` | Modified (`M`) | Added `oauth_jira_adapter.configure_jira_from_env(get_settings())` call at import time |
| `scriptliv_api/tests/test_oauth_jira_adapter.py` | Untracked (`??`) | New test file this engagement |
| `scriptliv_api/tests/test_oauth_foundation.py` | Untracked (`??`) | Extended throughout this engagement (connector-status sync, revocation audit-accuracy) |
| `scriptliv_api/tests/test_oauth_api.py` | Untracked (`??`) | Extended throughout this engagement (connected-provider router tests, refresh error-mapping tests); **this task (2026-12-29) added 3 Criterion-16 mutation-style authorization tests** |
| `scriptliv_api/tests/test_oauth_jira_adapter.py` | Untracked (`??`) | **This task (2026-12-29) added 1 test** (`test_persist_on_refresh_without_a_new_refresh_token_leaves_the_existing_one_untouched`, Investigation C) |
| `scriptliv_api/tests/test_oauth_providers.py` | Untracked (`??`) | One test updated to reflect the new `client_secret` field (previously asserted its absence) |
| `staging_secrets/api.env` | Git-ignored (confirmed via `git check-ignore -v`), not tracked by Git at all | `JIRA_REDIRECT_URI`/`JIRA_SCOPES` added by this engagement; `JIRA_CLIENT_ID`/`JIRA_CLIENT_SECRET` added directly by the owner, never by this agent |
| `docs/phase3_workflow_integrations/P3_2_5_STAGE_2_OWNER_AUTHORIZATION.md` | Untracked (`??`) | Edited once, at the start of this engagement, to record the §12 authorization decision |
| `docs/phase3_workflow_integrations/P3_2_5_STAGE_2_EVIDENCE_PACKAGE.md`, `_CRITERIA_TRACEABILITY_MATRIX.md`, `_OWNER_DECISION_RECORD.md` | Untracked (`??`), created two tasks ago | Updated in the immediately prior task (Criterion 14 wording, Criterion 16 evidence, Investigations C/D) and again this task (Gap A closure — §3b, residual risk item 9) |

**No application code was modified by this specific acceptance-gap-closure task — and no test code either.**
This task's only changes are the 3 documentation files listed above, plus one real external operation (a
fresh OAuth authorization and one read-only Jira API call, both against the real sandbox, neither of which
touches this repository's own files). Confirmed via `pytest -q` before and after this task's work: **1,143
passed, 4 skipped, 0 failed** both times — identical, as expected with zero code changes. The table above
otherwise reflects the cumulative state of this entire engagement, inspected fresh this task.

---

## 6. Residual risks and limitations

| # | Limitation | Observed evidence | Accepted residual risk | Deferred work | Unverified behavior |
|---|---|---|---|---|---|
| 1 | Provider-side revocation | Local revocation proven, repeatedly, including under concurrency (§2.E) | None yet accepted by the owner specifically for this point — flagged for the decision record | A provider-side introspection/revoke mechanism, if one is ever documented by Atlassian | Whether the Jira access/refresh token is actually invalidated at Atlassian's end after a ScriptLiv-side revoke — **not confirmed, and not claimed** |
| 2 | Credential storage (Keychain/KEK) | Round-trip proven this engagement (§2.C), on top of P3.2.4's own already-accepted Keychain implementation | P3.2.4's Criterion 14 residual-risk acceptance (Option A, 2026-12-28) — unchanged, not reopened or reinterpreted by this document | The three deferred physical-Mac D9 tests (reboot/LaunchAgent, locked Keychain, no-GUI-session) remain deferred, per the existing P3.2.4 decision record | Keychain accessibility-class enforcement remains technically unverified — explicitly unchanged from the existing P3.2.4 record |
| 3 | Deployment boundary | Single real sandbox connector exercised, single operator, single physically-controlled host | The existing local-pilot boundary from P3.2.4's acceptance — not expanded by anything in this engagement | Production, hosted, multi-user, or multi-tenant deployment — entirely out of scope, not attempted, not designed | N/A |
| 4 | Other OAuth providers | Zero — `DisconnectedAdapter` remains the only implementation for every provider except Jira (re-verified this task) | N/A | Google Calendar, Google Meet, or any other provider integration — not started | N/A |
| 5 | P3.2.4 deferred criteria | Criterion 14 resolved within its own approved scope (2026-12-28); the 3 deferred D9 rows remain exactly as recorded | Unchanged from the existing P3.2.4 acceptance record | The 3 deferred D9 rows (same as item 2 above) | Same as item 2 above |
| 6 | `offline_access` scope echo-back | **RESOLVED this task (2026-12-29).** Re-analysis of the already-completed real sandbox exchange: `validate_granted_scopes` performs an exact-match check against `config.scopes` (which included `offline_access`) before persistence; persistence independently confirmed to have happened. This is only possible if Atlassian's real response echoed `offline_access` | Not applicable — resolved via real evidence, not a residual risk accepted by assertion | None remaining on this specific point | Official Atlassian documentation itself still does not address this either way (re-checked this task) — the resolution comes from the project's own real-call evidence, not from the provider's documentation |
| 7 | Refresh-token rotation confirmation | **Partially resolved this task (2026-12-29).** Code/persistence-layer correctness confirmed by a new test regardless of whether Atlassian rotates or not (`test_persist_on_refresh_without_a_new_refresh_token_leaves_the_existing_one_untouched`) | None accepted — informational only | A fresh real refresh call, if a usable connector exists in the future, would resolve the remaining question | Whether Atlassian's documented "rotates on every use" behavior was actually exercised on the one real refresh call already performed — still unconfirmed; the only connector that ever held usable credentials is now revoked, and a new OAuth flow was not authorized for this task |
| 8 | Dead `transition()`/`_LEGAL_TRANSITIONS` validation path | Noted in §2.A — exists in `oauth_lifecycle.py`, never invoked by any Stage 2 orchestration function | None accepted — observational finding only, not previously flagged in any prior closure record | Whether to wire this validation in is an open design question for a future task, not decided here | N/A |
| 9 | Authenticated Jira business-data operation | **RESOLVED this task (2026-12-29), via a separately owner-authorized fresh OAuth flow — see §3b.** `GET /rest/api/3/myself` against the real sandbox, through a newly created connector (`6b3371eb06c3feecf6f31f22`), returned `200` with a genuine Jira identity payload. The prior blocked attempt (same date, earlier in this engagement) correctly stopped rather than initiating an unauthorized OAuth flow; this resolution came only after the owner separately authorized exactly that | Not applicable — resolved via real evidence | None remaining on this specific point | None — resolved with direct, independently-verified evidence |

**This package does not minimize any of the above to make an acceptance case appear stronger** — each row
states the actual observed evidence and the actual gap, without resolving the gap by assertion.

---

## 7. Traceability to acceptance criteria

See `P3_2_5_STAGE_2_CRITERIA_TRACEABILITY_MATRIX.md` for the full criterion-by-criterion mapping, using the
exact wording from `phase3_2_implementation_plan.md` §15.

---

## 8. What this document does not do

Does not declare P3.2.5 Stage 2 accepted. Does not authorize or begin P3.2.6. Does not modify any
application or test code, this repository's credential-encryption architecture, the macOS Keychain KEK, or
any existing/other MongoDB connector or credential record. **Does** reflect one real, explicitly
owner-authorized external operation performed this task: a fresh Jira OAuth 2.0 (3LO) authorization and one
read-only `GET /rest/api/3/myself` call against the real sandbox (§3b) — a one-time, single-request
external action, not a code change, and not repeated after success per that authorization's own stop
condition. Does not modify any Jira business data. Does not reinterpret Criterion 14 or the existing
P3.2.4 acceptance record. Does not fabricate any log, timestamp, API response, test output, or screenshot
not actually produced by this task or a prior turn of this same engagement.
