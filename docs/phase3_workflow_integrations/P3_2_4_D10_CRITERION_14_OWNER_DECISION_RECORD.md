# P3.2.4 — D10 / Criterion 14 Owner Decision Record

**Status: OPTION A APPROVED — LOCAL-PILOT SCOPE ONLY (decided 2026-12-28).** §1–§5 below are preserved
unedited as the historical decision context both options were originally weighed against; §6 now records
the actual decision. This approval resolves Criterion 14 **only** within D10's own already-approved
local-pilot scope — it does not accept P3.2.4 as a whole, does not resolve Criterion 15, does not
establish production readiness, does not claim the Keychain accessibility attribute has been technically
verified, does not mark C14-02b/02c/06 as passed, and does not authorize OAuth Stage 2 or P3.2.6. See §6
and §7 for the complete scope of what this decision does and does not do.

Source documents (unedited by this record): `docs/phase3_workflow_integrations/phase3_2_implementation_
plan.md` §15 (acceptance criteria), §30.12 (D10), §32.1/§32.2 (D9 pass/deferred record, Criterion 14
status); `docs/phase3_workflow_integrations/P3_2_4_CRITERION_14_ACCEPTANCE_TEST_PLAN.md` (the consolidated
test plan, including C14-01b's execution record).

## 1. The question this record exists to settle

Criterion 14 (§15, verbatim): *"The chosen local KEK-storage mechanism is confirmed appropriate for the
actual pilot machine's OS before P3.2.4 is considered complete — not assumed from this dev environment's
own OS."*

D10 (§30.12, verbatim, excerpted): *"P3.2.4-D10 Option C(i): Retain the Existing Legacy Keychain
Architecture for the Local Pilot — OWNER APPROVED, 2026-12-15... This is an explicit, scoped residual-risk
acceptance. It is NOT a claim that the original D2 accessibility requirement has been technically
satisfied... This exception does not establish production readiness and does not, by itself, advance D9
or P3.2.4 acceptance."*

**The unresolved question, stated precisely:** does D10's existing, owner-approved acceptance of the
residual risk described above *also* satisfy Criterion 14 — a differently-worded, separately-numbered
acceptance criterion — within D10's own approved local-pilot scope? Or does Criterion 14's own wording
("confirmed appropriate... not assumed") require something D10 explicitly says it is not (a technical
confirmation), regardless of D10's own approval?

## 2. Current evidence state (unchanged by this record)

- **5 of 8 D9 real-machine rows PASS**, with dated evidence: initial KEK creation, existing KEK retrieval,
  KEK rotation, missing-KEK fail-closed, process restart (§32.1).
- **3 of 8 remain DEFERRED**, physical Mac access required: Row 6 (reboot/LaunchAgent), Row 7 (locked
  Keychain), "no active GUI session" (§32.1).
- **C14-01b (concurrent KEK creation, independent processes) — PASS**, executed 2026-12-15 (test plan
  §C14-01b). **This is a mechanical/race-safety result only.** It confirms `get_or_create_kek` behaves
  correctly under genuine process-level concurrency — it does not touch, and does not advance, the
  accessibility-enforcement question this record exists to resolve. Recording it as evidence toward
  Criterion 14's *confirmation* requirement would overstate its scope; it is not cited as such anywhere in
  this record.
- **The accessibility attribute itself remains unobservable** on the current legacy-keychain configuration
  (§30.1–3, re-confirmed incidentally during C14-01b's own execution: `verify_accessibility()` still
  raises `accessibility_attribute_missing`) — this is the specific, unresolved technical fact both options
  below have to account for.

## 3. Option A — D10 satisfies Criterion 14 for the local-pilot scope

**Scope limitations.** This option would resolve Criterion 14 *only* within D10's own already-approved
boundary: a single, physically-controlled Mac mini, local pilot deployment. It would not extend to
production deployment, multi-user/multi-tenant hosting, a different execution context (e.g. a confirmed
system-context `LaunchDaemon`), or any deployment where the physical-control assumption no longer holds —
D10's own mandatory review conditions (§30.12) already name these triggers.

**Accepted residual risk, restated exactly as D10 already records it (§30.12):** the legacy Keychain
implementation is operational; `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` is requested at creation; the
accessibility attribute is not independently observable or verifiable through the current implementation;
successful creation and retrieval do not prove accessibility enforcement; the approved accessibility
guarantee therefore remains unverified. Choosing Option A would mean accepting this exact residual risk a
second time, now against Criterion 14 specifically, not discovering a new or different risk.

**Mandatory reassessment triggers, unchanged from D10 (§30.12):** production deployment beyond the local
pilot; multi-user or multi-tenant hosting; moving to a different execution context; changing the
credential-storage architecture; any deployment where the physical-control assumptions no longer hold. Any
one of these would require Criterion 14 to be reopened and reassessed under its own terms, not grandfathered
by this decision.

**Why the three deferred physical tests would not be required under this option:** C14-02b/02c (reboot,
no-GUI-session) and C14-06 (locked Keychain) exist specifically to observe the Keychain's *behavioral*
response to session-state changes a production-grade unattended deployment would need to survive. If the
owner accepts that this deployment is not, and is not yet intended to be, that kind of unattended
production deployment — only a single-operator, physically-controlled local pilot — then the specific
failure modes those three tests probe for are not yet the deployment's actual operating conditions, and
deferring them under D10's already-accepted residual risk is a defensible, bounded choice, not a shortcut
around them. They would remain required the moment any of D10's own reassessment triggers fires.

**Consistency with Criterion 14's literal wording — the genuine tension, stated plainly, not resolved
here:** Criterion 14 says "confirmed appropriate... not assumed." D10's own text says the opposite of
"confirmed" — it says "unverified," explicitly. **Option A is not a claim that this tension doesn't exist**
— it is a claim that, *for this specific, narrow, physically-controlled scope*, the owner may reasonably
decide that D10's residual-risk acceptance is an adequate substitute for full confirmation, given the
actual, accepted threat model (§30.8: exploiting the gap requires local code execution as the same user on
a single-tenant host already under the operator's physical control). This is a judgment call about
residual risk tolerance, not a technical reinterpretation of Criterion 14's words — the words themselves
would not be changed.

## 4. Option B — D10 does not satisfy Criterion 14's confirmation requirement

**Why residual-risk acceptance is not equivalent to confirmation.** D10 is a decision to *proceed despite
not knowing* whether the accessibility class is enforced. Criterion 14 asks whether the mechanism has been
*confirmed* appropriate. These are different epistemic states: one says "we accept this gap exists and
choose to continue anyway, within a bounded scope"; the other asks "has the gap actually been closed with
evidence." No amount of owner approval of the first claim logically produces the second — D10's own text
goes out of its way to say this explicitly (§30.12: "It is NOT a claim that the original D2 accessibility
requirement has been technically satisfied").

**Why C14-02b, C14-02c, and C14-06 would remain mandatory under this option.** These three tests are the
only evidence sources that could actually observe whether `kSecAttrAccessibleWhenUnlockedThisDeviceOnly`'s
real-world behavior matches its documented semantics — the *only* ones that put the Keychain into the
exact session states (reboot/pre-login, full logout, explicit lock) the accessibility class is supposed to
govern. Nothing else in the existing 13-row test plan, including C14-01b's own fresh PASS, touches this
question at all. Under Option B, Criterion 14 remains open until all three run and their results are
assessed against the documented pass criteria (§(P3.2.4-D9) table; test plan §C14-02b/02c/06).

**Required evidence before acceptance, under this option:** physical access to the pilot Mac mini;
execution of C14-02b, C14-02c, and C14-06 exactly as specified in the test plan, including their own
explicit availability-success-vs-fail-safe-success distinction (a fail-safe-only result does not, by
itself, satisfy this option either — see the test plan's own C14-02b/02c correction); a dated report of
actual results against documented pass criteria; and, only then, a separate review of whether those actual
results — not an assumption — confirm the mechanism is appropriate.

## 5. What this record does not do

Does not choose between Option A and Option B. Does not imply either is approved, recommended, or
preferred by default. Does not change Criterion 14 or Criterion 15's wording, scope, or independence from
each other — both remain exactly as recorded in §15, §32.2, and the test plan's own §1. Does not alter
D10, D9, or any historical closure record. Does not mark P3.2.4 accepted under either option — Option A
would resolve *Criterion 14 specifically*, not the full P3.2.4 acceptance record, which has its own
additional criteria and D9 evidence-review step.

## 6. Decision record (recorded 2026-12-28)

| Field | Value |
|---|---|
| Owner | Authorized ScriptLiv project owner |
| Decision date | 2026-12-28 |
| Option selected | **Option A** — D10's existing owner-approved residual-risk acceptance (§30.12) satisfies Criterion 14, within D10's own approved local-pilot scope only |
| Rationale | As recorded in §3 above, adopted as the decision's own reasoning, not restated differently here: for this specific, narrow, physically-controlled single-host local pilot, D10's already-accepted residual risk (accessibility attribute not independently observable; successful creation/retrieval does not prove enforcement; accessibility guarantee remains unverified) is accepted as an adequate substitute for full confirmation, given the accepted threat model (§30.8 — exploiting the gap requires local code execution as the same user on a single-tenant host already under the operator's physical control). This is a decision about residual-risk tolerance for this scope, not a technical claim that the tension between Criterion 14's wording and D10's own "unverified" language has been resolved — it has not; see §3's own tension paragraph, unedited. |
| Scope of this decision | Identical to D10's own approved scope (§30.12): a single, physically-controlled Mac mini, local-pilot deployment only. Does not extend to production, multi-user/multi-tenant hosting, a different execution context, or any deployment where the physical-control assumption no longer holds. |
| Conditions under which this decision must be revisited | The same 5 mandatory reassessment triggers already recorded in D10 §30.12, restated in full in §7 below — any one of them reopens Criterion 14 under its own terms, not grandfathered by this decision. |
| Signature / approval | Recorded via this task's own explicit instruction, dated 2026-12-28, in lieu of a personal signature — no individual name is invented or attributed here. |

**Criterion 14 is resolved — for the approved local-pilot scope only — as of this decision.** Outside that
scope, or upon any reassessment trigger in §7, Criterion 14 reverts to UNRESOLVED and must be reassessed
under Option A or B's own terms again, not assumed still-resolved.

## 7. Explicit scope boundaries of this decision

**This decision resolves Criterion 14 only, within D10's local-pilot scope. It does NOT:**
- Accept P3.2.4 as a whole — P3.2.4 has its own additional acceptance criteria and its own D9
  evidence-review step, neither completed by this decision.
- Resolve Criterion 15 (the OAuth real-provider-sandbox requirement) — Criterion 15 remains **UNRESOLVED**,
  entirely independent of this decision, unchanged.
- Establish production readiness — explicitly excluded by D10 §30.12's own wording, unchanged by this
  decision.
- Claim the Keychain accessibility attribute has been technically verified — it has not; the accepted
  residual risk in §6 above says the opposite, plainly.
- Mark C14-02b, C14-02c, or C14-06 as PASS, or as technically verified — they remain **DEFERRED**, not
  executed, not scored either way; this decision makes them *not required to close Criterion 14 within
  the approved scope*, which is a different thing from marking them passed.
- Authorize OAuth Stage 2 or P3.2.6 — neither is touched, started, or newly unblocked by this decision.
- Modify any application code or existing test.

**Mandatory reassessment triggers (unchanged from D10 §30.12, restated here in full for this decision's
own record):**
1. Production deployment beyond the local pilot.
2. Multi-user or multi-tenant hosting.
3. A change to the execution context (e.g. from the undetermined user-context status to a confirmed
   system-context `LaunchDaemon`, or vice versa).
4. A change to the credential-storage architecture.
5. Loss of the physical-control assumptions this deployment currently relies on.

**Any one of these occurring requires Criterion 14 to be reopened and reassessed from scratch — this
decision grants no advance approval for any expanded deployment, and no trigger above is pre-waived.**

## 8. Cross-reference — final P3.2.4 milestone acceptance (2026-12-28)

On the same date, the P3.2.4 milestone itself (not just this one criterion) was separately, explicitly
accepted by the owner — `phase3_2_implementation_plan.md` §35. That is a distinct owner act from this
record: this record resolves Criterion 14 specifically; §35 is the milestone's own final, holistic
review-and-acceptance step. §35 does not reinterpret anything decided here — the residual-risk acceptance
recorded in §6 above remains exactly as written, not upgraded to a technical verification by the later,
separate milestone acceptance.
