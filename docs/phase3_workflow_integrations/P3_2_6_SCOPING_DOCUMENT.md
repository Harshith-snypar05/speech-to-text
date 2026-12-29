# P3.2.6 — Security Hardening and Regression Testing: Scoping Document

**Status: SCOPING ONLY. Not an implementation authorization.** This document exists to let the project
owner decide whether, and how, to authorize P3.2.6 — it does not itself start any implementation, run any
new test, or modify any file beyond this one. Per the owner's own instruction, no implementation begins
under P3.2.5 Stage 2's acceptance alone; P3.2.6 requires its own, separate authorization.

Prepared 2026-12-29. Source: `phase3_2_implementation_plan.md` §12 (security requirements), §13 (P3.2.6's
own milestone definition, verbatim below), §15 (acceptance criteria 11–13), plus direct inspection of the
current test suite's existing coverage.

---

## 1. Why P3.2.6 can be scoped now

P3.2.6's own stated dependency (§13): **"P3.2.1-5 all complete."** Verified this task, not assumed:

| Milestone | Status | Source |
|---|---|---|
| P3.2.1 — Workspace data model | **ACCEPTED**, 2026-12-11 | `phase3_2_implementation_plan.md` §13 |
| P3.2.2 — Membership, roles, authorization | **ACCEPTED** | `phase3_2_implementation_plan.md` §13 (line 3265: "Owner accepted") |
| P3.2.3 — Connector ownership and permissions | **ACCEPTED**, 2026-12-12 | `phase3_2_implementation_plan.md` §13 |
| P3.2.4 — Credential encryption and KEK storage | **ACCEPTED**, 2026-12-28 | `phase3_2_implementation_plan.md` §35 |
| P3.2.5 Stage 1 — OAuth foundation | Implementation complete | `phase3_2_implementation_plan.md` §33 |
| P3.2.5 Stage 2 — Jira OAuth sandbox | **ACCEPTED**, 2026-12-29 | `P3_2_5_STAGE_2_OWNER_DECISION_RECORD.md` §8 |

**This is the first point in the project's history where P3.2.6's own dependency is satisfied.** That is
the only thing this fact establishes — it does not itself authorize P3.2.6.

---

## 2. P3.2.6's scope, verbatim from §13

> **P3.2.6 — Security hardening and regression testing.**
> *Scope:* the full §12 security-test suite, run together; a full regression pass confirming M1-M9 and
> every pre-existing test still passes unchanged; documentation of what's genuinely ready vs. still open
> heading into P3.3. *Dependencies:* P3.2.1-5 all complete. *Deliverables:* the test suite itself; a short
> closing report, same discipline as M1-M9's own acceptance records. *Security requirements:* this
> milestone's entire point. *Tests:* everything in §12, run as one suite, plus the full existing
> backend/frontend suites for regression. *Acceptance criteria:* criteria 11-13. *Rollback:* N/A — this
> milestone doesn't add new functionality, only verifies 3.2.1-5's. **Owner approval gate:** the formal
> P3.2 acceptance decision, mirroring M1-M9's own signed-record convention — this is the gate that actually
> closes P3.2 and authorizes starting P3.3.

**Explicitly, by its own definition: P3.2.6 adds no new functionality.** It is a verification and
documentation milestone, not a feature-development one.

---

## 3. The §12 security-test requirements, verbatim

> - **Cross-workspace isolation:** a request authenticated as a member of Workspace A must never be able
>   to read or act on Workspace B's connectors, memberships, or (once they exist) action proposals.
> - **IDOR prevention:** every lookup by id (`connector_id`, `membership_id`, etc.) must also check that
>   the resolved object actually belongs to a workspace the caller is a member of — never trust an id
>   alone.
> - **Role enforcement:** per §8's matrix, server-side, every time.
> - **Credential encryption:** per §5.
> - **Secret redaction:** per §5's logging requirement.
> - **OAuth CSRF protection:** per §4's `state` handling.
> - **Membership revocation:** removing a member immediately revokes their ability to use workspace
>   connectors — their own *personal* connectors are unaffected.
> - **Connection revocation:** immediate, irreversible deletion of the encrypted credential.
> - **Deletion propagation:** removing a member must **not** cascade-delete workspace-owned connectors or
>   artifacts.
> - **Security tests required before P3.2 is considered complete:** cross-workspace isolation, IDOR
>   attempts on every new id-based lookup, role-escalation attempts (a Member trying to call an
>   Admin-only endpoint), credential-encryption round-trip, revocation-blocks-future-use.

---

## 4. Existing coverage vs. genuinely new work (evidence-based, checked this task)

A targeted search of the current test suite found existing coverage, spread across milestones' own
acceptance work, for every one of the five required security-test categories:

| §12 category | Files with apparent existing coverage | Assessment |
|---|---|---|
| Cross-workspace isolation | `test_connectors_api.py`, `test_connectors.py` | Likely substantial — P3.2.3's own acceptance record cites this explicitly |
| IDOR prevention | `test_api.py`, `test_connectors.py`, `test_connectors_api.py`, `test_feedback.py`, `test_oauth_api.py`, `test_workspaces.py` | Broad existing coverage across almost every router |
| Role-escalation (Member vs. Admin) | `test_connectors_api.py`, `test_connectors.py`, `test_workspaces_api.py`, `test_workspaces.py` | Likely substantial |
| Credential-encryption round trip | `test_credentials.py`, `test_oauth_lifecycle.py`, `test_oauth_providers.py`, plus unrelated-feature files (`test_feedback.py`, `test_payments_cashfree.py`) coincidentally matching the same search term | `test_credentials.py` is the authoritative one; P3.2.4's own acceptance record already cites it directly |
| Revocation blocks future use | `test_oauth_foundation.py` | Extensively covered — this was the explicit focus of two acceptance-gap-closure tasks earlier this engagement, including real-sandbox evidence |

**This search is a coverage SIGNAL, not a verified audit.** It found files that mention relevant terms; it
does not confirm each test is correctly scoped, passing, or actually exercising the specific scenario §12
describes. Confirming that is exactly what P3.2.6's own "run the full §12 suite together" step is for.

**Working hypothesis, to be confirmed (not assumed) if P3.2.6 is authorized:** given this existing spread,
P3.2.6 is likely closer to a **consolidation-and-certification exercise** — running what already exists
together, confirming each §12 category is genuinely covered end-to-end, and closing specific gaps found —
rather than a large volume of new test-writing from a blank slate. This should be verified, not assumed,
once work actually starts.

---

## 5. Acceptance criteria 11–13, verbatim (§15)

> 11. Existing Phase 1 and Phase 2 functionality remains unaffected. *(verified by the full regression run
>     in P3.2.6 — exact pass counts recorded at that time, not invented now)*
> 12. All new functionality has automated tests.
> 13. Rollback and migration compatibility are documented.

**Current regression baseline, for reference (not a P3.2.6-final count — that count is this milestone's
own job to produce):** `pytest -q` (full backend suite) → **1,143 passed, 4 skipped, 0 failed**, most
recently confirmed 2026-12-29 as part of the P3.2.5 Stage 2 Gap A closure.

---

## 6. Proposed deliverables, if authorized

1. One consolidated run of every test matching the five §12 categories (by file/test-name audit, not
   guessed), confirming genuine coverage of each named scenario — not just that a same-named test exists.
2. Any genuine gap found closed with a narrowly-scoped new test — no implementation-code change unless a
   genuine defect is discovered (same discipline as every prior acceptance-gap-closure task this
   engagement).
3. One full backend regression run, exact pass/skip/fail counts recorded.
4. A short closing report — same format as every other milestone's own acceptance record in §13 —
   documenting what's genuinely ready vs. still open heading into P3.3, explicitly distinguishing:
   - What was independently verified this milestone.
   - What was already verified by an earlier milestone's own acceptance record (not re-litigated).
   - What remains a disclosed, accepted residual risk (e.g., the three P3.2.5 Stage 2 limitations already
     on record) — carried forward, not re-opened, not silently resolved.
5. The formal P3.2 acceptance decision itself — per §13's own words, **"this is the gate that actually
   closes P3.2 and authorizes starting P3.3."** This decision remains the owner's own act, exactly like
   every other acceptance decision this engagement has recorded.

---

## 7. Explicit non-goals

- No new feature work of any kind — P3.2.6 adds no functionality, by its own definition (§2 above).
- No change to any already-accepted milestone's own acceptance record (P3.2.1–P3.2.5).
- No reopening of the three disclosed P3.2.5 Stage 2 residual limitations (provider-side revocation
  unconfirmed; refresh-rotation-on-the-real-call unconfirmed; PKCE-forgery-against-real-provider untested)
  — these were accepted as residual risk, not defects P3.2.6 is expected to resolve.
- No P3.3 work of any kind — P3.3 remains gated entirely behind P3.2.6's own closing decision.
- No production deployment, multi-user/multi-tenant hosting, or additional OAuth provider — unrelated to
  this milestone's own scope regardless.

---

## 8. Open questions for the owner, before authorizing implementation

1. **Scope confirmation:** does "the full §12 security-test suite, run together" mean literally running
   the existing, scattered tests identified in §4 as one consolidated pass with a single report, or does
   it mean something more — e.g., a dedicated, purpose-built `test_security_p326.py` file that exercises
   each §12 category explicitly and independently of wherever it happens to already live? The plan's own
   wording ("the full §12 security-test suite, run together") is closer to the former reading, but this is
   the owner's call, not assumed here.
2. **Gap tolerance:** if the coverage audit in §4 finds a genuine gap in one of the five categories, should
   closing it happen within P3.2.6 itself (as implied by §13's own "Tests: everything in §12... plus the
   full existing suites"), or should a gap trigger a stop-and-report back to the owner before any new test
   is written, consistent with the narrow-authorization discipline used throughout this engagement's
   acceptance-gap-closure tasks?
3. **Frontend regression:** §13 and §14 both mention "frontend suites" for regression — this scoping
   document has not inspected `scriptliv_web`'s own test suite or its current pass/fail state. Should that
   be in scope for P3.2.6, or is this milestone backend-only in practice?
4. **Timing relative to P3.3:** §13 states P3.2.6's closing decision "authorizes starting P3.3" — confirm
   this is still the intended sequencing (no P3.3 scoping work should begin before P3.2.6 closes).

---

## 9. What this document does not do

Does not authorize any implementation, test run, or code change. Does not modify any existing acceptance
record (P3.2.1 through P3.2.5 Stage 2). Does not start P3.3. Does not declare P3.2.6 complete, in progress,
or scheduled — only scoped, pending the owner's own decision on §8's open questions and an explicit
go-ahead to begin.
