# P3.2.6 — Security Hardening and Regression Testing: Closing Report

**Status: ACCEPTED, 2026-12-29. P3.2 FORMALLY CLOSED, 2026-12-29.** See §10 for the complete decision
record. This acceptance does not establish production readiness and does not authorize or begin P3.3 —
see §9 and §10.

Prepared 2026-12-29. Note on source paths: this task's own instructions referenced
`docs/phase3_2_implementation_plan.md` and `docs/phase3_1_architecture_and_decisions.md`; those files do
not exist at that path in this repository. The correct, existing paths —
`docs/phase3_workflow_integrations/phase3_2_implementation_plan.md` and
`docs/phase3_workflow_integrations/phase3_1_architecture_and_decisions.md` — are what this report actually
reviewed and cites below.

---

## 1. Scope and objectives

Per `phase3_2_implementation_plan.md` §13, P3.2.6's own definition: run the full §12 security-test suite
together; run a full regression pass confirming M1-M9 and every pre-existing test still passes unchanged;
document what's genuinely ready vs. still open heading into P3.3. **P3.2.6 adds no new functionality by
its own definition** — it is a verification and documentation milestone.

Objective for this specific task: consolidate the evidence already produced by the P3.2.6 scoping,
security audit, and two-finding remediation work into one closing report, and present the formal owner
decision as PENDING — not to produce new evidence, not to make any code change.

---

## 2. Evidence reviewed

- `P3_2_6_SCOPING_DOCUMENT.md` — P3.2.6's own scope (verbatim from §13/§12/§15), dependency-satisfaction
  check (P3.2.1 through P3.2.5 Stage 2 all accepted), and the owner's four scope decisions.
- `P3_2_5_STAGE_2_OWNER_DECISION_RECORD.md` — P3.2.5 Stage 2's acceptance (2026-12-29) and its three
  explicitly-recorded residual limitations, carried forward unchanged (§6 below).
- `P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md` and `phase3_2_implementation_plan.md` §35 — P3.2.4's
  acceptance and Criterion 14's residual-risk resolution, unchanged, not reopened (§6 below).
- `phase3_2_implementation_plan.md` §12 (security requirements, verbatim), §13 (P3.2.6's own definition).
- `phase3_1_architecture_and_decisions.md` §11 (OAuth/credential architecture — the "immediate,
  irreversible deletion... not soft-deleted" requirement that Finding 2 closed against).
- Direct inspection of the current test suite (`scriptliv_api/tests/`) and application code
  (`scriptliv_api/app/`) performed during this engagement's own P3.2.6 audit and remediation work.

---

## 3. Security coverage matrix (§12)

| §12 requirement | Status | Evidence |
|---|---|---|
| Cross-workspace isolation | Covered | `test_cross_workspace_idor_a_real_admin_of_workspace_b_cannot_touch_workspace_as_connector` (`tests/test_connectors.py`), `test_cross_workspace_idor_a_real_admin_of_another_workspace_cannot_touch_it` (`tests/test_connectors_api.py`) — read, confirmed genuine (real HTTP, real rejection), not just name-matched |
| IDOR protection | Covered | Broad coverage across `test_api.py`, `test_connectors.py`, `test_connectors_api.py`, `test_oauth_api.py`, `test_workspaces.py` |
| Role enforcement / escalation prevention | Covered | `test_viewer_cannot_create_or_configure_or_revoke` (`tests/test_connectors_api.py`, read, confirmed genuine) for connector-management routes; **closed this milestone for the 3 OAuth routes specifically** via Finding 1 (§4) |
| Credential encryption / decryption | Covered | `test_round_trip_encrypt_decrypt_credential` (`tests/test_credentials.py`) — read, confirms ciphertext ≠ plaintext and exact decrypt recovery |
| Secret redaction | Covered | 13+ dedicated tests across the backend, including OAuth-specific ones (`test_callback_access_log_never_contains_state_or_code_sentinels`, `test_configure_jira_from_env_never_logs_the_client_secret`) |
| OAuth CSRF protection (`state` handling) | Covered | Pre-existing from Stage 1: forged/replayed/expired-state tests in `test_oauth_lifecycle.py`/`test_oauth_foundation.py`, including genuine concurrent-process replay proof |
| Membership revocation | Covered | `invalidate_connector_grants_for_member` (`app/connectors.py`) — code-confirmed to touch only `connector_permissions`, never `connectors`; personal connectors (`owner_workspace_id: None`) structurally unreachable by this function's own query |
| Connection revocation | **Closed this milestone** | Finding 2 (§5) — now hard-deletes, matching `phase3_1_architecture_and_decisions.md` §11 exactly; previously soft-deleted only |
| Deletion propagation (member removal must not cascade-delete connectors) | Covered | Confirmed by direct code read of `invalidate_connector_grants_for_member`'s own docstring and implementation — connector documents are never touched by membership-removal cleanup |

---

## 4. Finding 1 — shared-workspace OAuth authorization (CLOSED, no defect)

**Gap identified during the P3.2.6 audit:** no test exercised a real shared-workspace Member or Viewer
(as opposed to a wholly unrelated owner) against the three OAuth routes specifically.

**Closure:** 6 new tests in `tests/test_oauth_api.py` —
`test_shared_workspace_role_below_admin_cannot_call_connect`,
`test_shared_workspace_role_below_admin_cannot_call_refresh`,
`test_shared_workspace_role_below_admin_cannot_call_revoke`, each parametrized over `role in
["member", "viewer"]`.

- All unauthorized requests rejected: `404`.
- Protected downstream operations (`create_pending_authorization` / `refresh_credential` /
  `revoke_credential`) confirmed never invoked, via a call-counting spy on each — count `0` in every case.
- **No application-code change was necessary** — the existing `get_connector_for_caller(..., "admin")`
  check, already proven load-bearing by the earlier mutation-style tests, held against a real role too.

---

## 5. Finding 2 — credential deletion on revocation (CLOSED, Option A implemented)

**Gap identified:** `app.oauth_foundation.revoke_credential` performed a soft revoke (`status: "revoked"`
flag on the existing row), diverging from the already-approved architecture
(`phase3_1_architecture_and_decisions.md` §11: "delete the `ConnectorCredential`'s encrypted material
immediately, irreversibly... not soft-deleted"). The pre-existing `DELETE /v1/connectors/{id}` route
already correctly implemented hard deletion via `app.credentials.delete_credentials_for_connector`; the
newer OAuth-specific revoke route did not.

**Closure (Option A, owner-approved):**

- `revoke_credential` now calls the existing, unmodified `delete_credentials_for_connector` — the same
  function `app.connectors.revoke_connector` already uses. No new deletion mechanism was written.
- **Connector lifecycle record retained for audit** — only the `connector_credentials` rows are deleted;
  `connectors.status` is still set to `"revoked"` via the same atomic `find_one_and_update` the earlier
  audit-accuracy fix already established.
- **Reauthorization-required behavior preserved**: `refresh_credential` gained an upfront check —
  if `connector.status == "revoked"`, it raises `CredentialNeedsReauth` immediately, before ever
  attempting to read a (now possibly nonexistent) credential row. This is what lets a revoked connector
  keep returning `409 reauthorization_required` on refresh even with zero credential rows left, while a
  connector that genuinely never had one still returns `404`.
- **Audit accuracy preserved**: the previous/new-status and repeat-vs-transition logic from the earlier
  P3.2.5 Stage 2 revocation-audit-accuracy fix is untouched and still correct — confirmed by regression,
  not reopened or redesigned.
- **Concurrency**: no new locking mechanism. `delete_many` is naturally idempotent; the only step
  requiring atomicity (determining the connector's real previous status) was already atomic. Confirmed
  under genuine thread concurrency.

**Files changed:** `scriptliv_api/app/oauth_foundation.py` (`revoke_credential`, `refresh_credential`
only), `scriptliv_api/tests/test_oauth_foundation.py`, `scriptliv_api/tests/test_oauth_api.py`. The router
(`app/routers/oauth.py`) and `app/credentials.py` were **not** touched — confirmed via unchanged file
modification times at the time of that work.

**New/updated tests:** `test_revoke_credential_deletes_the_encrypted_credential_material`,
`test_refresh_credential_raises_needs_reauth_for_a_revoked_connector_even_with_no_credential_row_left`,
plus 6 existing tests updated from "row status == revoked" assertions to "row is `None`" assertions
(`test_revoke_credential_sets_local_terminal_state_even_if_provider_call_fails`,
`test_connector_stays_revoked_and_credential_stays_deleted_after_repeated_revocation_requests`,
`test_two_concurrent_revocations_cannot_both_record_a_genuine_transition`,
`test_revoke_endpoint_deletes_credential_material_and_marks_connector_revoked`,
`test_refresh_409_response_contains_no_credential_or_token_material`, and
`test_refresh_refuses_a_revoked_credential_at_the_foundation_level`, the last of which also needed a
stale-in-memory-snapshot fix the new design exposed).

---

## 6. Regression results

| Suite | Reported result | Verification performed this task |
|---|---:|---|
| Focused OAuth/connectors/credentials tests | 287 passed | Consistent with the prior task's own reported figure; not independently rerun by this documentation-only task, per its own restriction against test execution |
| Full backend suite | 1,151 passed, 4 skipped, 0 failed | Same — carried forward from the prior task's own run, not rerun here |
| Frontend tests | 118 passed | Same |
| Frontend typecheck | Clean | Same |
| Frontend build | Succeeded, 24 routes | **This was run once, during the initial P3.2.6 audit, before Finding 1/2 remediation — not rerun after.** No frontend file was touched by either finding's remediation (both were backend-only, confirmed in §5), so there is no reason to expect a different result, but per this task's own explicit instruction, this report does not claim it was rerun without fresh evidence, and none was produced this task |

**This task did not execute any test, build, or regression suite itself** — it is documentation-only, per
its own scope restriction. The figures above are carried forward from the immediately prior
implementation task's own run, not independently re-verified by this one.

---

## 7. Remaining limitations and residual risks (preserved, not resolved, not reopened)

**P3.2.5 Stage 2's three residual limitations — unchanged:**
1. Provider-side Jira token revocation remains unconfirmed — no Atlassian revocation endpoint is
   documented or configured.
2. Actual refresh-token rotation during the historical real sandbox call was not independently confirmed
   (pre-existing logging gap).
3. Not every security-matrix failure mode was exercised against the real Jira sandbox — notably, no
   forged-PKCE attempt was made against Atlassian directly.

**P3.2.4 / Criterion 14 — unchanged:**
- P3.2.4 accepted only within the bounded, single-operator, single-host, physically-controlled local-pilot
  scope.
- Keychain accessibility-class enforcement remains an accepted residual risk (Option A, 2026-12-28) — **not**
  a technical verification.
- The three deferred D9 tests (reboot/LaunchAgent, locked Keychain, no-active-GUI-session) remain
  **DEFERRED** — not executed, not passed, not represented as such anywhere in this report.

**New, from this milestone's own audit (not previously recorded):**
- The `transition()`/`_LEGAL_TRANSITIONS` validation graph exists in `app/oauth_lifecycle.py` but is never
  actually invoked by any Stage 2 orchestration function — an observational finding, not a defect, carried
  forward for whoever next touches that code.

---

## 8. What is genuinely ready heading into P3.3

- The workspace/connector/credential/OAuth security model (§12's nine requirements) has been audited
  against real test evidence, not just assumed from milestone-by-milestone acceptance records in
  isolation — eight of nine requirements were already adequately covered; the ninth (connection
  revocation) has been brought into conformance with its own originally-approved architecture.
- Role enforcement on every new P3.2.5-era OAuth route is now demonstrated against a real shared-workspace
  caller, not only against an unrelated stranger.
- Full backend and frontend regression suites pass as of the last actual run (§6) — no regression
  introduced by any P3.2.1–P3.2.6 work currently in the repository, as far as that run shows.

## 9. What remains outside the accepted scope

- No production, hosted, multi-user, or multi-tenant deployment is established or claimed anywhere in this
  report.
- No OAuth provider other than Jira exists.
- No real Jira OAuth flow or external Jira API call was made during this milestone's own work.
- **No P3.3 implementation or scoping has started.**

---

## 10. P3.2.6 OWNER DECISION — RECORDED

| Field | Value |
|---|---|
| Milestone | P3.2.6 — Security Hardening and Regression Testing |
| Decision requested | Accept or reject P3.2.6, and, if accepted, whether that decision also constitutes the formal P3.2 closure gate (per `phase3_2_implementation_plan.md` §13's own stated intent) |
| **Decision** | **ACCEPTED** |
| Decision date | 2026-12-29 |
| Decision authority | Project Owner |
| P3.2 formal closure | **FORMALLY CLOSED, 2026-12-29** — per §13's own stated milestone gate, this acceptance is the gate that closes P3.2 and permits P3.3 to begin scoping/implementation under a **separate, future authorization** (not granted here) |
| Owner name / signature | Electronically authorized by explicit owner instruction, dated 2026-12-29, in lieu of a personal signature — no individual name is invented or attributed here, consistent with the convention already used in `P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md` §6 and `P3_2_5_STAGE_2_OWNER_DECISION_RECORD.md` §8 |

**Owner decision statement, recorded as given:**

> The project owner has reviewed the P3.2.6 closing evidence and formally accepts P3.2.6. The owner also
> confirms formal closure of P3.2 under the milestone gate defined in the implementation plan.

This acceptance does not establish production readiness, does not expand the accepted local-pilot scope,
does not reinterpret Criterion 14 or any other previously accepted decision, and does not itself begin,
scope, or authorize any P3.3 work — all three residual P3.2.5 Stage 2 limitations (§7) and the P3.2.4
Criterion 14 residual risk and its three deferred tests remain exactly as originally recorded, unweakened,
unremoved.

---

## 11. Final verification

- `git diff --check`: clean (exit 0).
- Files modified to record this decision: this file (§10) and
  `docs/phase3_workflow_integrations/phase3_2_implementation_plan.md` (its own top-of-document status
  banner only — the authoritative, single current-status location; its mid-document, dated historical
  acceptance records in §13 and elsewhere are unedited).
- No application code, test code, credential, Keychain entry, MongoDB record, or external Jira resource
  was touched by this or the immediately prior task.
- No evidence was fabricated; where an earlier version of this report could not independently re-verify a
  figure (the full regression suites, the frontend build), it said so explicitly rather than claiming
  re-execution — unchanged by this update.

**P3.2.6: ACCEPTED**
**P3.2: FORMALLY CLOSED**
**P3.3: NOT STARTED — READY FOR SEPARATE SCOPE AND IMPLEMENTATION AUTHORIZATION**

**P3.2.6 evidence review: COMPLETE.**
**P3.2.6 owner acceptance: PENDING.**
**P3.2 formal closure: PENDING.**
**P3.3 implementation: NOT STARTED.**
