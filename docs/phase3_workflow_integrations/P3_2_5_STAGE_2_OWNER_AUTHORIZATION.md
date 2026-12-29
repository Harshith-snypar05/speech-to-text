# P3.2.5 Stage 2 — Owner Authorization Package

**Status: AUTHORIZED, 2026-12-28. Provider: Jira Cloud OAuth 2.0 (3LO). Scope: sandbox-only. See §12 for
the full decision record.**

## 1. Purpose and current milestone status

Prepares a complete, evidence-based package for the owner to decide whether to authorize P3.2.5 Stage 2
(real OAuth token exchange, credential persistence, refresh, revocation, and a real provider sandbox
demonstration). This document does not itself authorize anything and does not implement anything.

Current, verified milestone status (re-confirmed this task, not assumed from prior reports):

| Item | Status |
|---|---|
| P3.2.4 | **ACCEPTED, 2026-12-28**, within the bounded single-operator, single-host, physically-controlled Mac mini local-pilot scope (`phase3_2_implementation_plan.md` §35) |
| Criterion 14 | Resolved through owner-accepted residual risk — **not** technical verification (§35.2, unchanged) |
| Criterion 15 | **Independently UNRESOLVED** — no real OAuth provider has ever been registered; no sandbox round trip has ever been run |
| P3.2.5 Stage 1 | Implementation complete (§33/§34) |
| P3.2.5 Stage 2 | **NOT AUTHORIZED** — this is what this package asks the owner to decide |
| P3.2.5 overall | **NOT COMPLETE** |
| P3.2.6 | **NOT STARTED** |
| Production readiness | **NOT ESTABLISHED** — P3.2.4's acceptance is explicitly local-pilot-only; nothing in this package proposes expanding that |

This package does not reinterpret Criterion 14's residual-risk acceptance as production approval, and does
not propose expanding the approved local-pilot deployment boundary in any way.

## 2. Verified repository baseline (this task, not assumed)

- Branch: `pre-asr-readiness`, confirmed via `git branch --show-current`.
- `DisconnectedAdapter` (`app/oauth_foundation.py:193`) remains the **only** implementation of
  `TokenExchangeAdapter`/`CredentialPersistenceAdapter`/`RefreshAdapter`/`RevocationAdapter` — confirmed by
  re-reading the file this task, not from a prior report.
- Repository-wide search for `exchange_code(`, `.persist(`, `.refresh(`, `.revoke(` outside their own
  `Protocol`/`DisconnectedAdapter` definitions: **zero matches** — re-run this task.
- `app/oauth_lifecycle.py`: state generation/validation (constant-time, malformed-input-safe, exact-
  boundary expiry), PKCE generation/verification (RFC 7636), `CredentialLifecycleStatus` state machine
  (`revoked` terminal, no arbitrary self-transitions), closed 6-code `OAuthAuditReason` enum,
  `OAuthAuditEvent` (runtime-rejects non-enum reasons).
- `app/oauth_providers.py`: `ProviderConfig` (no `client_secret` field — nothing in Stage 1 needs one),
  empty-by-default registry (`register_provider`/`get_provider_config`/`clear_registry`) — no real
  provider registered anywhere in this repository.
- `app/oauth_foundation.py`: `create_pending_authorization` (atomic, TTL-bound, bound to an already-
  authorized `connector_id`), `_consume_pending` (single `find_one_and_update` — closes a previously real
  replay race, confirmed by a concurrent-process test), `validate_callback`, `TokenExchangeResult` (has a
  `granted_scopes` field, zero existing construction sites), `validate_granted_scopes` (rejects a narrowed
  grant, tolerates a wider one).
- `app/routers/oauth.py`: `POST /v1/connectors/{connector_id}/oauth/connect` (behind
  `conn.get_connector_for_caller(..., "admin")` — the same check every connector-scoped route uses) and
  `GET /v1/oauth/callback` (deliberately not behind `current_user`, by the nature of a provider redirect;
  security rests entirely on `state`).
- `app/credentials.py`: `create_credential`/`update_credential`/`decrypt_credential_for_internal_use` take
  a `KeychainKEKStore` and a `connector` dict; AAD = `connector_id + credential_type + version` for
  ciphertext, `credential_id` only for DEK-wrap — this is the exact interface Stage 2's persistence adapter
  would call into, unmodified.
- **Test suite, re-run this task**: `test_oauth_lifecycle.py` + `test_oauth_providers.py` +
  `test_oauth_foundation.py` + `test_oauth_api.py` + `test_local_validation_entrypoints.py` +
  `test_credentials.py` → **156 passed, 0 failed** (matches the count in every prior closure record — no
  drift found). All mocked/mongomock-backed; **zero** tests in this set touch a real provider or a real
  Keychain.
- **What is, and is not, tested today:** unit-tested — state/PKCE primitives, lifecycle transitions, audit-
  reason validation, scope-validation logic, atomic replay prevention (including genuine concurrent-
  process races), connector-ownership authorization on the connect route, log redaction. **Not tested at
  all, anywhere, because the code doesn't exist yet:** token exchange, credential persistence integration,
  refresh, revocation, anything requiring a real provider.

## 3. Proposed Stage 2 scope

### A. Authorization-code exchange
A `TokenExchangeAdapter` implementation calling the provider's token endpoint with the authorization code,
PKCE verifier, and client authentication (client ID + secret for a confidential client, or PKCE-only for a
public client — provider-dependent, to be confirmed at implementation time). Bounded HTTP timeout; strict
validation of the provider's response shape before trusting any field; `code`, access token, refresh
token, and client secret never logged, never included in any exception message — extending the exact
redaction discipline `app/main.py`'s `redacted_access_log` middleware and `app/credentials.py`'s own
logging calls already establish.

### B. Credential persistence
Calls `app.credentials.create_credential`/`update_credential` unmodified — the exchanged access/refresh
tokens become the `plaintext` argument to the existing AES-256-GCM envelope-encryption path, inheriting
its AAD binding (connector_id + credential_type + version) exactly as every other credential type already
does. No new encryption primitive. Persistence failure must never set a connector's status to a connected/
active state — status only advances on an explicit, successful write confirmation, never optimistically.

### C. Token refresh and expiry
`oauth_lifecycle.needs_refresh` (already implemented, already tested) decides *whether* to refresh; a new
`RefreshAdapter` implementation would call the provider's refresh endpoint. Concurrent-refresh races need
the same atomic-consumption discipline already proven for state (`_consume_pending`'s pattern) — e.g. a
single `find_one_and_update` gated on the credential's own current expiry/version, so two concurrent
refresh attempts can't both succeed and silently produce two different token pairs. An expired or revoked
refresh token must mark the credential `needs_reauth` (existing lifecycle state, existing
`_mark_needs_reauth` convention) — never a silent retry loop.

### D. Revocation
A `RevocationAdapter` implementation calling the provider's revoke endpoint, best-effort (per
`phase3_1_architecture_and_decisions.md` §11's own design: local revocation must happen regardless of
whether the provider's own revoke call succeeds). `CredentialLifecycleStatus.REVOKED` is already modeled
as terminal — confirmed, no code path allows a transition back to `active`. **Local revocation status and
independently-proven provider-side invalidation are different claims** — this package does not propose
treating a successful local `revoke()` call as proof the provider has actually invalidated the token;
that would require a provider-side introspection call this stage does not design.

### E. Audit events
`OAuthAuditEvent`/`OAuthAuditReason` already exist (Stage 1) but have never been persisted — Stage 1
deliberately deferred this, since nothing real ever transitioned. Stage 2 would add the first persistence
layer for these events (a new, append-only collection, mirroring `db.py`'s existing TTL/index
conventions), writing one record per real lifecycle transition (`AUTHORIZED`, `REFRESH_SUCCEEDED`,
`REFRESH_FAILED`, `REVOKED_BY_USER`, etc.) with ids, status, timestamp, and the closed reason code only —
never a token, code, or raw provider payload. An audit-write failure must not silently produce a false
success on the underlying credential operation it was trying to record — the credential-side outcome is
authoritative; the audit record is a report of it, not a gate on it, unless the owner later decides
otherwise.

### F. Real provider sandbox integration — comparison and recommendation

| Dimension | Google Calendar | Google Meet | Jira Cloud |
|---|---|---|---|
| Sandbox/test-app availability | GENERAL KNOWLEDGE: "Testing" publishing status, up to 100 test-user emails, no Google verification review required for testing | Same Google infrastructure/constraints as Calendar | A free Atlassian Developer account + a free Jira Cloud site can be created directly, no company relationship or app-review gate for personal API access |
| Authorization-code + PKCE support | Yes (Google OAuth 2.0) | Yes (same) | Yes (Jira Cloud OAuth 2.0, "3LO") |
| Required scopes | Read-only calendar scope (per `phase3_1_architecture_and_decisions.md` §7's own already-approved recommendation) | Conference-records/transcript scopes (narrower, newer API surface) | `read:jira-work`, `write:jira-work` (or similar) — well-documented |
| Token exchange/refresh | Standard, well-documented | Standard, same family as Calendar | Standard, well-documented |
| Revocation support | GENERAL KNOWLEDGE: Google supports token revocation | Same | GENERAL KNOWLEDGE: Atlassian supports refresh-token rotation and revocation |
| Setup complexity | Google Cloud project + OAuth consent screen configuration + test-user allowlist | Same as Calendar, plus Meet-API-specific enablement | Atlassian Developer Console app registration — comparatively fewer moving parts |
| Marketplace/app-review gate | Not required for "Testing" status, per the GENERAL KNOWLEDGE caveat above — unlike the *meeting-platform* marketplace review `phase3_readiness_audit.md` §4 documents for live-bot capture, which is a different, unrelated gate | Same | **None** for simple OAuth API access (distinct from an Atlassian *Marketplace listing*, which this doesn't need) |
| Demonstrates full connect→use→revoke cycle | Yes, in principle | Yes, in principle | Yes, in principle |
| Reuses an already-owner-approved direction | Calendar was approved as a *future* priority (§7/§19), not yet scheduled for this stage | Meet was approved as the *meeting-platform* investigation priority (§6/§19) — a materially larger, live-capture-oriented milestone, not what Stage 2 needs | **Jira was already approved as the first downstream connector** (§8/§19 — "Jira, draft-only... Approved") |

**Recommendation: Jira.** It has the lowest setup friction (no Google-style consent-screen/verification
apparatus even in testing mode), it is the provider the owner has *already* approved as the first
downstream integration target (so Stage 2's OAuth-mechanism proof and P3.3's eventual business-logic
integration reuse the same provider relationship rather than building two throwaway ones), and its OAuth
model is no less capable for Criterion 15's purposes (authorization-code + PKCE, refresh, revocation all
present). This is a recommendation for **Stage 2's own real-sandbox demonstration**, not a claim that
Calendar/Meet's own, separately-approved priorities are superseded — those remain live for whenever that
work is scheduled.

**All of the above marked GENERAL KNOWLEDGE is exactly that — not independently verified by a live call in
this task, and to be re-confirmed against each provider's current documentation at actual implementation
time, consistent with this project's own stated documentation discipline throughout.**

## 4. Explicit out-of-scope activities (this authorization, if granted, would NOT cover)

- Any provider other than the one actually selected and registered.
- Production, multi-user, multi-tenant, or hosted deployment — the local-pilot boundary from P3.2.4's own
  acceptance is unchanged and unexpanded by this package.
- P3.2.6.
- Any retroactive reinterpretation of Criterion 14 as technically verified.
- Any OAuth Marketplace/App Store *listing* (distinct from simple API-access OAuth app registration).
- Storing, exchanging, or revoking a real customer's own credentials — sandbox/test accounts only.

## 5. Prerequisites and external credentials needed

- A free Jira Cloud sandbox site (owner-created, not something this task can create).
- An Atlassian Developer Console OAuth 2.0 (3LO) app registration — client ID (and, if the app type
  requires it, a client secret) created by the owner, never invented or guessed by this package.
- A redirect URI reachable during testing (the existing local Caddy/tunnel setup already demonstrated
  working in this repository could serve this, if the owner chooses — not decided here).
- No code in this repository currently holds any such credential; none should be committed in plaintext
  if and when Stage 2 proceeds — `app/oauth_providers.py`'s own design (no `client_secret` field on
  `ProviderConfig` in Stage 1) would need a secret-handling decision as part of Stage 2's own design, not
  assumed here.

## 6. Security and failure-mode matrix

| Threat/failure | Expected behavior | Implementation location | Required automated test | Required manual/sandbox verification | Blocks release? |
|---|---|---|---|---|---|
| Forged OAuth state | Rejected, constant-time compare | `oauth_lifecycle.validate_oauth_state` (exists) | Exists (`test_oauth_lifecycle.py`) | No | N/A — already covered |
| Replayed OAuth state | Rejected, atomic single-use | `oauth_foundation._consume_pending` (exists) | Exists, including genuine concurrent-process test | No | N/A — already covered |
| Expired OAuth state | Rejected, exact-boundary inclusive | `validate_oauth_state` (exists) | Exists | No | N/A — already covered |
| PKCE mismatch | Rejected by provider at token-exchange time | **Not yet implemented** (Stage 2) | New | Yes — sandbox exchange with a deliberately wrong verifier | **Yes** |
| Authorization-code replay | Rejected by provider (codes are single-use by OAuth spec); ScriptLiv's own state-replay guard already prevents re-submitting the same callback | Provider-side + existing state guard | New (confirm provider behavior) | Yes | **Yes** |
| Invalid provider response (malformed token response) | Reject, never trust partial/malformed fields | **Not yet implemented** | New | Yes | **Yes** |
| Token endpoint timeout | Bounded timeout, clean failure, no unbounded retry | **Not yet implemented** | New | Yes | **Yes** |
| Provider outage | Clean failure, connector marked appropriately, no silent plaintext fallback | **Not yet implemented** | New | Yes (simulate via sandbox or mock) | **Yes** |
| Missing or narrowed granted scopes | Rejected before persistence | `oauth_foundation.validate_granted_scopes` (exists, unwired) | Exists for the pure function; **new** for the wired path | Yes — sandbox consent screen with a scope denied | **Yes** |
| Encryption failure | Never produces a false "connected" status | Existing `app.credentials` encryption path (exists) | Existing credential tests cover the crypto; **new** for the OAuth-specific call site | No | **Yes** (for the new call site) |
| Credential persistence failure | Same as above | **Not yet implemented** | New | No | **Yes** |
| Concurrent refresh | Exactly one refresh succeeds per credential | **Not yet implemented** | New (mirror the existing concurrent-state test pattern) | No (can be done with mongomock + threads) | **Yes** |
| Expired refresh token | `needs_reauth`, never retried blindly | **Not yet implemented** | New | Yes | **Yes** |
| Revocation failure (provider-side call fails) | Local revocation proceeds regardless (best-effort provider call) | **Not yet implemented** | New | Yes | **Yes** |
| Duplicate callback | Already rejected (replay guard) | Existing | Existing | No | N/A — already covered |
| Connector permission changes during OAuth | A permission revoked mid-flow must block the eventual credential write | **Not yet implemented** — Stage 1's `connect` route checks permission once, at connect time only | New | Possibly (depends on design) | **Yes** |
| Audit persistence failure | Must not silently fabricate a success on the underlying operation | **Not yet implemented** | New | No | **Yes** |
| Accidental secret leakage via logs/exceptions | None, ever | Existing `redacted_access_log` middleware + `SecretStr` pattern from Stage 1 hardening; extends to the new exchange/refresh code paths | New (confirm the pattern is actually applied to the new code, not just assumed) | Yes — sandbox run with log inspection | **Yes** |

## 7. Acceptance criteria and evidence plan

Preserved, not weakened:
- **Criterion 9** — Token revocation prevents future use.
- **Criterion 10** — OAuth state validation rejects invalid callbacks.
- **Criterion 15** — OAuth tunnel-based callback demonstrated end-to-end against a real provider sandbox.

**None of these are satisfied by Stage 1's existing 156 passing unit tests alone** — those tests are all
mocked/mongomock-backed and, by design, touch no real provider.

**Verdict definitions for the matrix below:** PASS — executed, matched documented expected behavior, real
evidence recorded. FAIL — executed, did not match expected behavior. BLOCKED — cannot be executed yet
(missing prerequisite, e.g. no provider registered). NOT RUN — executable in principle but not yet
attempted.

| Test class | Example | Verdict (today) |
|---|---|---|
| Unit tests | State/PKCE/lifecycle/scope-validation primitives | PASS (156, re-run this task) |
| Integration tests (mocked adapter) | `validate_callback` → a *mocked* `TokenExchangeAdapter` → mocked persistence | NOT RUN — no such test exists yet, nothing in Stage 2 is implemented |
| Provider contract tests | Real HTTP call to the sandbox token endpoint, shape-validated | BLOCKED — no provider registered |
| Concurrency tests | Concurrent refresh race | NOT RUN |
| Security regression tests | Secret-leakage checks on the new code paths | NOT RUN |
| Sandbox end-to-end test | Full connect→callback→exchange→use→refresh→revoke against Jira sandbox | BLOCKED — requires owner-provisioned sandbox credentials (§5) |
| Full backend regression | Entire existing suite | PASS, 156/156 relevant subset re-run this task; full-repo count not re-run in this read-only task |

**Final acceptance evidence, once Stage 2 is authorized and built, must demonstrate all ten of:** sandbox
authorization succeeds; callback state/PKCE validation succeeds; code exchange succeeds; granted scopes
validated; tokens encrypted and persisted; an authenticated connector operation succeeds; refresh works;
revocation performed; revoked credential proven unusable afterward; failure cases never expose credentials
or report false success. None of these have evidence yet — this package does not claim otherwise.

## 8. Rollback and operational boundaries

- **Files expected to change** (if authorized): `app/oauth_foundation.py` (adapter implementations
  replacing `DisconnectedAdapter` for one provider), `app/oauth_providers.py` (one real provider
  registration — deployment-time config, not a code change to the registry mechanism itself),
  `app/routers/oauth.py` (callback route extended to actually call the exchange adapter), `app/db.py`
  (one new audit-event collection + index), `app/credentials.py` **unmodified** — Stage 2 calls its
  existing interface, doesn't change it.
- **Database schema/index changes:** one new collection for persisted audit events, TTL/index pattern
  matching existing conventions (`db.py::ensure_indexes`). No change to `connector_credentials`'s existing
  shape — OAuth tokens would use the same document shape every other credential type already uses.
- **Backward compatibility:** no existing credential type or route is changed; this is additive.
- **Feature flags / activation control:** the empty-by-default provider registry already functions as an
  activation gate — no code path can reach a real provider until one is explicitly registered at
  deployment time. No additional flag is strictly required, though the owner may want one anyway.
- **Disabling the integration safely:** clear the provider registry entry (or don't register it) — the
  connect/callback routes fail closed into `provider_not_configured` exactly as they do today.
- **Credentials created during a failed rollout:** delete the affected `ConnectorCredential` row(s)
  directly — the existing `delete_credentials_for_connector` function already does this, unmodified.
- **Recovery via reauthorization:** mark the connector `needs_reauth` (existing status, existing pattern)
  and have the user re-run the connect flow — never attempt to recover a plaintext secret, since none is
  ever retained outside the encrypted-at-rest `ConnectorCredential` document.
- **Stop conditions / rollback triggers:** any of the security/failure-mode matrix rows in §6 marked
  "Blocks release" failing its manual/sandbox verification; any sign of secret leakage in logs; any
  evidence of a false-success report on a failed operation.
- **No production deployment or multi-user/hosted deployment is authorized by this package**, and none is
  proposed.

## 9. Risks and unresolved questions

- Client-secret handling design is not yet decided — `ProviderConfig` currently has no field for one;
  Jira's OAuth 2.0 (3LO) app type and secret-storage approach need a decision before implementation.
- Whether connector-permission changes mid-flow (§6's matrix row) need a live re-check at the exchange
  step, not just at connect time, is an open design question, not resolved here.
- All "GENERAL KNOWLEDGE" rows in §3F's comparison table require re-confirmation against current provider
  documentation at actual implementation time — not independently verified by a live call in this task.
- Whether the Caddy/tunnel setup already demonstrated working in this repository is the intended redirect-
  URI mechanism for sandbox testing, or whether something else is preferred, is not decided here.

## 10. Final report — repository verification

- **Exact files changed by this task:** `docs/phase3_workflow_integrations/P3_2_5_STAGE_2_OWNER_AUTHORIZATION.md`
  (this document) — the only file created or modified.
- **No application source code, test, or existing documentation file was modified.**
- **No dependency installed. No OAuth provider registered. No provider API contacted. No token exchange,
  credential persistence, refresh, or revocation performed.**

## 11. Required manual/automated verification run this task

`git diff --check`: run, clean. `git status --short --untracked-files=all`: compared against this task's
own starting snapshot — identical except for this one new file.

## 12. Owner authorization decision

**AUTHORIZED.**

| Field | Value |
|---|---|
| Decision | **AUTHORIZED** |
| Decision date | 2026-12-28 |
| Provider approved for Stage 2 | Jira Cloud OAuth 2.0 (3LO) |
| Scope approved | P3.2.5 Stage 2, sandbox-only implementation and validation |
| Authorization source | Explicit owner approval stated directly in the project conversation, recorded here verbatim below |
| Conditions | The four security design points raised during review must be resolved as explicit prerequisites, not left to implementation-time judgment: (1) Jira OAuth client-secret handling (never hardcoded, never committed, never logged, separate from per-connector user tokens); (2) connector permission revalidation before credential persistence, not just at connect time; (3) atomic token-refresh concurrency coordination; (4) revocation must always enforce the local terminal `revoked` state and must never claim provider-side invalidation without evidence. No production deployment, multi-user/multi-tenant hosting, other OAuth providers, or P3.2.6 is authorized by this decision. |
| Signature / approval | No handwritten signature is fabricated. Authorization is recorded as given: an explicit "AUTHORIZED" decision stated directly by the authorized ScriptLiv project owner in this project's conversation, dated 2026-12-28. |

**Owner decision statement, recorded as given:**

> I explicitly authorize implementation of P3.2.5 Stage 2 using Jira Cloud as the first OAuth provider.

This authorization does not accept P3.2.5 as a whole, does not establish production readiness, does not
reinterpret Criterion 14 as technically verified, and does not expand the approved local-pilot deployment
boundary — all unchanged, per §4's own exclusions above, which this decision does not override.
