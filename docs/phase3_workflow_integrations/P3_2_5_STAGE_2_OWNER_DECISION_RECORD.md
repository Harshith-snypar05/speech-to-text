# P3.2.5 Stage 2 — Owner Decision Record

**Status: ACCEPTED, 2026-12-29, within the bounded pilot scope (§1), with three residual limitations
explicitly recorded as accepted (not resolved) — see §8.**

Prepared 2026-12-29, following the format already established by
`P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md`. Source evidence: `P3_2_5_STAGE_2_EVIDENCE_PACKAGE.md`
and `P3_2_5_STAGE_2_CRITERIA_TRACEABILITY_MATRIX.md` (both prepared alongside this record, same date, and
both updated again later the same date once Gap A — the authenticated business-data operation — was
separately authorized and closed).

**Update, same date:** both acceptance-evidence gaps identified during the original review of this record
(Criterion 16's mutation-style test requirement, and the missing authenticated business-data operation)
have since been closed — see §4 item 1 and item 6 below. This update presents more complete evidence; it
does not change the decision itself, which remains the owner's own act.

---

## 1. Decision requested

Whether to **accept** or **reject** P3.2.5 Stage 2 — real Jira Cloud OAuth 2.0 (3LO) token exchange,
encrypted credential persistence, refresh, and revocation — **within the explicitly bounded pilot scope**
already established for this project:

- Provider: Jira Cloud only.
- OAuth model: OAuth 2.0 (3LO).
- Environment: Jira sandbox (not a real customer account).
- Deployment: single-operator, single-host, physically-controlled local pilot.
- Explicitly excluded from this decision: production deployment; multi-user or multi-tenant hosting; any
  additional OAuth provider; P3.2.6.

**This decision does not imply production readiness, regardless of outcome.** See §6. **Decided: ACCEPTED, 2026-12-29 — see §8.**

---

## 2. Evidence reviewed

- `P3_2_5_STAGE_2_EVIDENCE_PACKAGE.md` — full implementation evidence (OAuth foundation, Jira adapter,
  credential security/KEK provisioning, refresh error mapping, revocation audit-event semantics), real
  sandbox lifecycle evidence, test results (historical and independently re-verified), changed-file
  inventory, residual risks.
- `P3_2_5_STAGE_2_CRITERIA_TRACEABILITY_MATRIX.md` — criterion-by-criterion mapping using the exact wording
  from `phase3_2_implementation_plan.md` §15, plus a cross-check against the ten-item final acceptance
  evidence list from `P3_2_5_STAGE_2_OWNER_AUTHORIZATION.md` §7.
- `P3_2_5_STAGE_2_OWNER_AUTHORIZATION.md` — the original Stage 2 authorization (2026-12-28), including its
  four named security-design conditions and its own explicit scope exclusions.
- `P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md` and `phase3_2_implementation_plan.md` §35 — the
  existing, unmodified P3.2.4 acceptance record and Criterion 14 resolution this decision does not reopen.

---

## 3. Criteria and evidence mapping

See `P3_2_5_STAGE_2_CRITERIA_TRACEABILITY_MATRIX.md` in full. Summary of the criteria most directly
implicated by Stage 2 specifically:

| Criterion | Evidence status |
|---|---|
| 9 — Token revocation prevents future use | Demonstrated (real sandbox) and implemented/tested (unit + concurrency) |
| 10 — OAuth state validation rejects invalid callbacks | Implemented/tested; additionally demonstrated live |
| 15 — OAuth tunnel-based callback demonstrated end-to-end against a real provider sandbox | Demonstrated |
| 16 — No new endpoint reachable without the §8 authorization check, confirmed by a mutation-style negative test | Implemented and tested — closed 2026-12-29 (3 new tests, one per new route) |

Evidence status is not acceptance status — see §1 and the matrix document's own header note.

---

## 4. Known limitations (not resolved by this record)

1. **RESOLVED 2026-12-29 — an authenticated Jira business-data operation has now been demonstrated.** A
   prior closure attempt this same day correctly stopped (found every existing connector unusable: two
   never completed a real exchange, one was revoked by earlier testing) and did not initiate an
   unauthorized fresh OAuth flow. The owner then separately, explicitly authorized exactly that. Under that
   authorization: a fresh connector (`6b3371eb06c3feecf6f31f22`) completed a real OAuth exchange, and
   `GET https://api.atlassian.com/ex/jira/{cloudid}/rest/api/3/myself` returned `HTTP 200` with a genuine
   Jira identity payload — distinct from the OAuth-internal accessible-resources endpoint. This was item #6
   of the ten-item final-evidence list; it is no longer open.
2. **Provider-side token revocation is not confirmed.** No Atlassian revocation endpoint is documented or
   configured; `provider_confirmed_revoked` is honestly `False` throughout. Local revocation (ScriptLiv's
   own future use of the token) is demonstrated; the provider's own acceptance of that token afterward is
   not.
3. **`offline_access` scope echo-back behavior — RESOLVED 2026-12-29.** Re-analysis of the already-
   completed real sandbox exchange shows `validate_granted_scopes`'s exact-match check against a scope list
   that included `offline_access` must have passed for persistence to have happened (which it did,
   independently confirmed). No longer an open limitation on this specific point; official Atlassian
   documentation itself still does not address it either way, but the project's own real-call evidence now
   does.
4. **Refresh-token rotation on the specific real call could not be confirmed either way**, due to a
   pre-existing, unrelated logging gap (nothing reaches `logs/api.log` for the `run_staging.py` process).
   **Partially addressed 2026-12-29:** the persistence layer's own correctness in either case (rotated or
   not) is now covered by a dedicated test; the historical real call's actual outcome remains unconfirmed,
   and cannot be resolved without a fresh OAuth flow against a usable connector, which this closure task was
   not authorized to initiate.
5. **Not every failure mode in the original Stage 2 authorization's own §6 security matrix was exercised
   against the real sandbox** — notably, a deliberately forged PKCE verifier was never attempted against
   Atlassian directly; coverage for this item rests on unit tests only.
6. **RESOLVED 2026-12-29.** A dedicated "forgot to add the authorization check" mutation-style negative
   test was added for each of the three new Stage 2 routes (`test_connect_mutation_style_proof_
   authorization_check_is_load_bearing`, `test_refresh_mutation_style_proof_authorization_check_is_load_
   bearing`, `test_revoke_mutation_style_proof_authorization_check_is_load_bearing`, all in
   `tests/test_oauth_api.py`) — each proves the protected downstream call is unreachable while the real
   check rejects a non-owner caller, and becomes reachable the moment that check is stubbed to
   unconditionally succeed. All 3 pass. Criterion 16's mutation-style bar is now met for these three routes.

---

## 5. Residual risks

See `P3_2_5_STAGE_2_EVIDENCE_PACKAGE.md` §6 for the full table (8 items: provider-side revocation,
credential storage/Keychain, deployment boundary, other providers, P3.2.4 deferred criteria, scope
echo-back, refresh-rotation confirmation, dead `transition()` validation path). None are resolved by this
record; each is carried forward as stated there.

---

## 6. Deferred items

- The three P3.2.4 D9 physical-machine tests (reboot/LaunchAgent, locked Keychain, no-GUI-session) remain
  **DEFERRED**, unchanged — not reopened, not newly required, by anything in this Stage 2 evidence.
- Any other OAuth provider integration (Google Calendar, Google Meet, or otherwise) remains **not
  started**.
- P3.2.6 remains **not started** and **not authorized** by this record regardless of the decision made
  below.
- Item #6 of §4 above (an authenticated Jira business-data operation) is effectively deferred to whichever
  future milestone first needs to make one — not scheduled by this record.

---

## 7. Explicit statement on production readiness

**Acceptance of P3.2.5 Stage 2 under this record does not establish, imply, or authorize production
readiness, hosted deployment, multi-user or multi-tenant operation, or any OAuth provider other than
Jira.** It is scoped identically to the existing local-pilot boundary already established by the P3.2.4
acceptance record and the Stage 2 authorization package — a single, physically-controlled host, a sandbox
Jira site, one real connector. Any reassessment trigger that would reopen Criterion 14 (per
`P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md` §7) applies with equal force here.

---

## 8. Decision record

| Field | Value |
|---|---|
| Milestone | P3.2.5 Stage 2 — Jira Cloud OAuth 2.0 (3LO) sandbox implementation |
| Decision requested | Accept or reject, within the bounded pilot scope (§1) |
| **Decision** | **ACCEPTED** |
| Decision date | 2026-12-29 |
| Decision authority | Authorized ScriptLiv project owner |
| Accepted scope | Identical to §1 — Jira Cloud only, OAuth 2.0 (3LO), sandbox environment, single-operator/single-host/physically-controlled local pilot. Does not extend to production, multi-user/multi-tenant hosting, any other OAuth provider, or P3.2.6 |
| Residual limitations explicitly accepted (not resolved) by this decision | 1. **Provider-side token revocation is not confirmed** — no Atlassian revocation endpoint is documented or configured; `provider_confirmed_revoked` is honestly `False` throughout; local revocation (ScriptLiv's own future use) is demonstrated, the provider's own acceptance of the token afterward is not. 2. **Refresh-token rotation on the real sandbox call was never independently confirmed** — a pre-existing, unrelated logging gap means the historical real call's actual outcome is unknown; the persistence layer's own correctness in either case is covered by a dedicated test, but that is a code-correctness guarantee, not a confirmation of what Atlassian actually did. 3. **Not every failure mode in the original Stage 2 authorization's own §6 security matrix was exercised against the real sandbox** — notably, a deliberately forged PKCE verifier was never attempted against Atlassian directly; coverage for this item rests on unit tests only |
| Signature / approval | Recorded via this task's own explicit instruction, dated 2026-12-29, in lieu of a personal signature — no individual name is invented or attributed here, consistent with the convention already used in `P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md` §6 |

**Owner decision statement, recorded as given:**

> accept P3.2.5 Stage 2 with the three residual limitations explicitly recorded

This acceptance does not establish production readiness, does not authorize P3.2.6, does not reinterpret
Criterion 14 or the existing P3.2.4 acceptance record, and does not expand the approved local-pilot
deployment boundary — all unchanged, per §7's own statement above, which this decision does not override.
The three limitations above remain exactly as stated — accepted as residual risk within this scope, not
claimed as resolved.

---

## 9. What this record does

**P3.2.5 Stage 2 is ACCEPTED, 2026-12-29, within the bounded pilot scope — see §8.** This acceptance does
not authorize or begin P3.2.6. Does not reopen, reinterpret, or modify the existing P3.2.4 acceptance
record or Criterion 14 decision. Does not retroactively modify any application code, test, credential,
Keychain entry, MongoDB record, or external Jira resource — this record is a documentation act only.
