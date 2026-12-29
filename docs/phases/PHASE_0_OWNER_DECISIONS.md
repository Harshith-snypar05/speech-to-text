# Phase 0 — Owner Decision Record

Decisions approved by the business owner against `docs/phases/PHASE_0_CLOSURE_CHECKLIST.md`. This record
captures what was decided, not what was built or verified — see the status note under each item for what's
actually closed versus still open.

**Source note carried forward**: a "Product Master Blueprint and Developer Execution Specification" was referenced
as having been shared earlier in this conversation. It was not found in the repository, and its content is not
currently available to the documents in this branch (possibly lost to context compaction earlier in this working
session, not confirmed absent). It was **not** used as a source here. The owner has indicated it should become a
separate source of truth and eventually be added to the repository as an approved copy — tracked as an open
action below, not yet done.

---

## Approved decisions

| # | Decision | Status |
|---|---|---|
| 1 | First market: **India** | Decided. Matches what's already built (rupee pricing, GST, Cashfree). No further engineering change needed to act on this. |
| 2 | Initial customer segment: **individual professionals, students, educators, and small teams** | Decided. No product work has been built specifically *for* this segment yet — the product is general-purpose today. Customer discovery (item 6 below) should validate this against the segment, not assume it's already confirmed by usage. **Open sub-question this decision does not resolve**: the original Phase 0 scope asked for research "across recruitment, technology delivery and sales" — business functions, not a demographic segment. Whether those functions should also be a required research category is still the owner's to decide (see the scope note in `PHASE_0_CUSTOMER_DISCOVERY_MATERIALS.md` and closure checklist item 1). |
| 3 | V1 platforms: **Web + Android**; **iOS deferred** | Decided. iOS build is verified working (Xcode 27.2, `Runner.app` builds clean) but has never been run on a simulator or device — "deferred" means deferred from launch, not abandoned; the build verification already done should not be re-litigated when iOS re-enters scope. |
| 4 | Initial language: **English-only** | Decided. Matches the current engine (Parakeet TDT 0.6B v2 is English-only by deliberate design, not a limitation to lift with a config change). |
| 5 | V1 feature set: **real-time transcription, history, editing, sharing, usage management** | Decided. All of these are built and tested end-to-end today. |
| 6 | **Exclude** diarization, summaries, Q&A, integrations from V1 | Decided. None of these exist in the codebase at all — this decision formalizes a current fact rather than cutting built functionality. |
| 7 | Keep current pricing (Basic free/300min, Pro ₹999+GST/2500min, Add-on ₹499+GST/1000min) as **proposed** launch pricing | Decided as the proposed structure, explicitly **subject to final approval** per the owner's own wording — not yet a final, irreversible commitment. Cashfree is still sandbox-only; going live needs business KYC + live keys + one verified real payment and refund before any real user sees it (`PRODUCTION_RUNBOOK.md` §4), separate from this pricing decision. |
| 8 | **Fix the relay accumulator bug before release** | Decided as a correctness blocker, not a recommendation to weigh. See "Non-negotiables" below — this is now a firm release gate, not an optional fast-follow. |
| 9 | **Require legal/privacy review before public launch** | Decided as a hard gate. Review itself has not started. |

---

## Non-negotiables (owner-stated, carried forward verbatim in intent)

### A. Relay accumulator bug — correctness blocker, not optional

`test_partial_accumulator_resets_across_a_final` (`relays_phase7c/tests/test_phase7_regressions.py`) fails today.
Confirmed pre-existing (reproduced on commit `922c695`, predating this branch's recent work) — not a new
regression, but real: if stale words from a prior utterance can remain visible after a sentence is finalized,
a live user sees an incorrect transcript mid-session. **Decision: must be fixed and regression-tested before
release.** Not yet investigated or fixed — still open. No code was touched to produce this record.

### B. Customer discovery — scope reduction must be documented, not silently substituted

The original Phase 0 scope asked for 15 interviews and 5 observed workflows. **Zero have been done.** If the
business owner decides to run a reduced research pass instead, the reduced target must be written down as its
own explicit decision (number of interviews, which segment, what workflows) — it must **not** be recorded as
having satisfied the original 15/5 requirement. This record does not set a reduced number; none has been given
yet. Still fully open.

### C. Hosting and capacity — do not treat estimates as guarantees

Two numbers exist in this repository and neither is a production guarantee:
- **~3 concurrent live streams**, measured on the *retired* EOU120M/Nemotron worker architecture on one specific
  development machine (`SCRIPTLIV_RELEASE_READINESS.md` §11). The currently deployed engine (in-process Parakeet
  TDT v2) has never had an equivalent concurrent-load test run against it to failure.
- **Apple M4 (MPS) and cloud/GKE sizing estimates** in `STT_Performance_Infrastructure_Report.pdf`, explicitly
  labeled in that report as extrapolated estimates from one laptop's measurements, not a deployed and billed
  environment.
Decision carried forward: whichever hosting provider/instance type is eventually selected (item 7 of the closure
checklist — still open, no provider or budget chosen yet) must be benchmarked for real, on that actual
infrastructure, before its capacity is relied on for launch planning. Neither number above may be cited as if it
already answers that question.

---

## What this record settles vs. what's still open

Cross-referenced against `docs/phases/PHASE_0_CLOSURE_CHECKLIST.md`'s ten areas:

| Checklist area | Before this record | After this record |
|---|---|---|
| 1. Target customer / market | NOT STARTED | **Decided** (market + segment named) |
| 2. Launch scope and exclusions | PARTIAL | **Decided** (platforms, language, feature set, exclusions all named) |
| 3. Supported languages | PARTIAL | **Decided** (English-only confirmed) |
| 4. Accuracy/latency targets | NOT STARTED | **Still NOT STARTED** — no target number was part of this decision set |
| 5. Pricing/subscription policy | PARTIAL | **Decided as proposed**, not final — Cashfree live-mode switch still unstarted |
| 6. Customer discovery | NOT STARTED | **Still NOT STARTED** — no reduced target has been given yet (see non-negotiable B) |
| 7. Hosting + cost-per-audio-hour | NOT STARTED | **Still NOT STARTED** — no provider/budget chosen; non-negotiable C now formally blocks using estimates as a substitute |
| 8. Technical risk triage (relay bug) | PARTIAL | **Decided**: fix is now a release gate, not a recommendation. Bug itself still unfixed. |
| 9. iOS validation | PARTIAL | **Decided**: deferred from V1, build verification stands, run-on-device still unstarted |
| 10. Security/privacy/consent | PARTIAL | **Decided**: legal review is a hard gate. Review itself still unstarted. |

**Four areas remain genuinely open and are not resolved by this record**: accuracy/latency targets (4), customer
discovery (6), hosting provider/budget (7), and actually completing the legal review (10) and fixing the relay
bug (8) — those last two now have a *decided requirement*, not a *completed action*.

---

## Phase 0 status after this record

**Still not formally closed.** This record converts several previously-undecided items into decisions, which is
real progress, but it does not complete the work those decisions require (the bug isn't fixed, discovery hasn't
run, hosting isn't chosen, legal review hasn't happened). Phase 0's exit gate — "baseline measurements exist" and
"launch scope agreed" — is now closer on the scope side and unchanged on the measurement side.

No code, configuration, or database was changed to produce this record. Not committed or pushed.
