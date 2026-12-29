# Phase 0 — Closure Checklist

Prepared against commit `32e0b46` on branch `phases`. Source documents: `docs/phases/PHASE_0_DISCOVERY.md`,
`docs/SCRIPTLIV_LAUNCH_INPUTS.md`, `docs/SCRIPTLIV_RELEASE_READINESS.md`, plus direct inspection of the current
codebase for items those three docs didn't already settle.

**Source note**: "The complete ScriptLiv Product Master Blueprint and Developer Execution Specification" was not
found anywhere in this repository (checked by filename and content pattern). It was not used as a source for
this checklist. If it exists outside the repo, point me to it and I'll reconcile this checklist against it.

No code, database, or configuration was touched to produce this document. Nothing was committed or pushed.

**Status update note**: `docs/phases/PHASE_0_OWNER_DECISIONS.md` records business-owner decisions against items 1,
2, 3, 5, 8, 9, and 10 below. Each of those items and the summary table has been annotated accordingly. A decision
being approved is **not** the same as the underlying work being complete — the owner-decisions record itself
states it "captures what was decided, not what was built or verified," and that distinction is preserved below
rather than marking anything PASS on the strength of a decision alone.

---

## 1. Target customer and first market

**Decision/requirement**: Confirm the first customer segment and first geographic market.

**Why it matters**: Drives marketing copy, pricing validation, support language, and whether non-India payment/tax
handling needs to be built before launch.

**Current evidence and status**: `SCRIPTLIV_LAUNCH_INPUTS.md` §B.1 lists six candidate segments (students,
journalists, people with hearing loss, meeting-heavy professionals, churches/events, businesses buying for a
team) and asks India-only vs. also Canada/US — both marked TO CONFIRM, unanswered. The product is already *built*
India-first (rupee pricing, GST, Cashfree, no USD handling, no sales-tax logic) — that's an engineering fact, not
yet a confirmed business decision.

**Requires**: Business-owner approval + ideally customer research (ties into item 6).

**Recommended default**: Confirm India as the first market (matches what's already built — lowest-risk choice,
changing it later means building USD pricing and a non-Cashfree payment route). For segment, start narrow — one
segment, not all six — since the product has no segment-specific features yet to differentiate messaging.

**Risk of delaying**: Marketing/sales work has nothing concrete to aim at; engineering may build features nobody
asked for.

**Acceptance criteria for closure**: Written decision naming the first segment and first market, signed off by
the business owner.

**Owner decision recorded**: `PHASE_0_OWNER_DECISIONS.md` #1–#2 — first market **India**, first segment
**individual professionals, students, educators, and small teams**. The decision is made; the acceptance
criterion above (a signed-off written decision) is satisfied by that record. What is **not** yet done: no product
work has been built *for* this segment specifically (the product is still general-purpose), and customer
discovery (item 6) has not yet validated the segment choice against real users.

**Open sub-question, not resolved by the decision above**: the original Phase 0 scope text asked for research
"across recruitment, technology delivery and sales" — department/function labels — which don't map cleanly onto
the approved demographic segment. `PHASE_0_CUSTOMER_DISCOVERY_MATERIALS.md`'s scope note flags this same mismatch.
Whether those three business functions should *also* be a required research category, alongside or instead of
the approved segment, is a decision only the business owner can make — it is still open and is not addressed by
owner decision #2.

---

## 2. Initial launch scope and explicit exclusions

**Decision/requirement**: A written list of what ships in v1 and what's explicitly out.

**Why it matters**: Prevents scope creep into Phase 1 and sets correct expectations for users and support.

**Current evidence and status**: What's *built* is clear (Phase 0 discovery §1): live transcription, history,
sharing, accounts, Pro/add-on purchase, admin. What does **not exist at all**: diarization, summary/Q&A, any
language beyond English. What's built but **unverified**: iOS (builds, not run), real Cashfree live payments,
real email delivery. None of this has been turned into an explicit "ships / doesn't ship in v1" statement.

**Requires**: Business-owner approval (engineering can supply the current-state facts; the ship/no-ship call is
a product decision).

**Recommended default**: Ship web + Android only for v1 (both are tested end-to-end); exclude iOS until it's
actually run on a simulator or device; exclude diarization/summary/Q&A (don't exist — not a "cut," just not
built); exclude non-English (current engine is English-only by design).

**Risk of delaying**: Without an explicit exclusion list, "is iOS ready?" gets asked and re-answered informally
every time it comes up, instead of once.

**Acceptance criteria for closure**: A short, dated scope document the business owner has signed off on.

**Owner decision recorded**: `PHASE_0_OWNER_DECISIONS.md` #3, #5, #6 — V1 ships **web + Android** (iOS deferred,
not abandoned), feature set **real-time transcription, history, editing, sharing, usage management**, and
explicitly **excludes** diarization, summaries, Q&A, and integrations. This matches the recommended default
above and satisfies the acceptance criterion as a written, signed-off scope decision. What is **not** yet done:
the exclusions mostly formalize things that don't exist in the codebase rather than cutting built functionality,
and iOS "deferred" still means item 9's simulator/device run has not happened.

---

## 3. Supported languages and dialects

**Decision/requirement**: Confirm English-only is acceptable for v1, or decide a language-expansion priority.

**Why it matters**: The engine (Parakeet TDT 0.6B v2) was deliberately switched from a multilingual model to an
English-only one this build cycle, because the multilingual model misrecognized short English utterances as
other languages. Re-adding languages means either accepting that accuracy trade-off again or sourcing/evaluating
different per-language models — real engineering work, not a config flag.

**Current evidence and status**: Settled as an engineering fact (English-only, intentional, documented in commit
history and `docs/SCRIPTLIV_BACKEND.md`). Not yet confirmed as an acceptable *business* constraint for launch.

**Requires**: Business-owner approval (is English-only acceptable for the first market from item 1?).

**Recommended default**: Accept English-only for v1 given the India-first market already matches heavy English
usage in the target professional/meeting segments; revisit only if item 1's chosen segment specifically needs
another language.

**Risk of delaying**: None urgent — this one has a stable, low-risk default. Mainly needs a formal "yes, that's
fine" rather than active debate.

**Acceptance criteria for closure**: Business owner confirms English-only is acceptable for v1 launch scope.

**Owner decision recorded**: `PHASE_0_OWNER_DECISIONS.md` #4 — **English-only** confirmed for V1, matching the
current engine. This item is fully settled: there is no further "decided vs. done" gap here, since the engineering
fact and the business confirmation are now the same thing.

---

## 4. Transcription accuracy and latency targets

**Decision/requirement**: A stated minimum acceptable accuracy (e.g. a WER ceiling) and latency target (e.g.
time-to-first-word, finalization time) that the product must meet to be considered launch-ready.

**Why it matters**: Without a target, "is it good enough" has no answer. Real measured numbers exist (Phase 0
discovery §4) but nothing says whether they're *sufficient*.

**Current evidence and status**: Measured, real baselines exist: ~130ms inference on an 11s clip, ~0.75–0.93s
time-to-first-word, ~70–185ms actual compute at finalization (the rest is a deliberate 0.6s silence-hang, a UX
choice not a performance limit). Accuracy: a single data point, Canary-Qwen scored 6.8% WER on one 60-clip Indian-
English dataset (Svarah); Parakeet itself has never been scored on a labeled dataset in this repository's
history. No target/SLA for either latency or accuracy has been written down anywhere found.

**Requires**: Business-owner approval for the target number; engineering work to build the formal multi-
dimension WER suite (by accent, noise, speaking speed) needed to actually measure against it.

**Recommended default**: Do not invent a target number here — recommend the business owner pick a number
informed by competitor benchmarks (Otter, Google Live Transcribe, Rev — none evaluated yet, see item 6) rather
than an arbitrary one. Flagging this as a real gap, not filling it with a guess.

**Risk of delaying**: Low immediate risk, but without a target, nobody can say "we're ready" with any rigor — it
stays a subjective call indefinitely.

**Acceptance criteria for closure**: A written accuracy/latency target exists, and the WER suite needed to
measure against it is at least scoped (doesn't need to be run before Phase 0 closes, but should be scoped).

---

## 5. Pricing, subscription and usage policies

**Decision/requirement**: Confirm current pricing (Basic free/300min, Pro ₹999+GST/2500min, Add-on ₹499+GST/1000min)
is the launch pricing, or decide changes before go-live.

**Why it matters**: Pricing is already fully built and charged correctly (GST computed and verified at checkout).
Changing it post-launch is more disruptive than confirming it now.

**Current evidence and status**: Fully implemented and verified end-to-end against Cashfree's **sandbox**.
**Never run against Cashfree's live/production mode** — no real payment, no real refund has ever been made. Going
live requires: Cashfree business KYC completion, live API keys, live webhook registration, live plan creation,
and one real test payment + refund before telling any real user (`PRODUCTION_RUNBOOK.md` §4).

**Requires**: Business-owner approval on the price points themselves; engineering + business-owner joint action
on the Cashfree live-mode switch (KYC is the owner's task; the code-level switch is a near-trivial engineering
change once live keys exist).

**Recommended default**: Keep current pricing for launch (it's real, tested, and GST-correct) — don't block
Phase 0 closure on repricing; do block actual launch on completing the Cashfree live-mode steps.

**Risk of delaying**: Low for the pricing numbers themselves; moderate for the live-mode switch — it has a real,
multi-step dependency chain (business KYC can take real calendar time) that should start now if launch timing
matters.

**Acceptance criteria for closure**: Business owner confirms pricing stands; Cashfree KYC is at least started
(doesn't need to finish before Phase 0 closes, but should be in motion given its lead time).

**Owner decision recorded**: `PHASE_0_OWNER_DECISIONS.md` #7 — current pricing kept as the **proposed** launch
structure, explicitly subject to final approval, not yet a final commitment. This is a partial close on the
acceptance criterion: the pricing numbers themselves are confirmed as the working proposal, but not yet locked,
and Cashfree KYC/live-mode switch has not been started — the live-mode half of this item is still fully open.

---

## 6. Customer discovery: 15 interviews and 5 observed workflows

**Decision/requirement**: Complete real customer research per Phase 0's original scope.

**Why it matters**: Every other open decision in this checklist (segment, market, pricing validation, accuracy
target) is better made with real customer input than without it.

**Current evidence and status**: **NOT STARTED.** Zero interviews conducted, zero workflows observed. This is
explicitly called out in the Phase 0 discovery document and cannot be fabricated or inferred from the
repository — it's real, unstarted human research work.

**Requires**: Customer research (business owner or a researcher they assign; not an engineering task).

**Recommended default**: None — there's no safe default for skipping real user research. Recommend scoping it
down if 15 interviews is impractical on the current timeline (e.g., 5–8 interviews concentrated in the segment
chosen in item 1, rather than 15 spread across unconfirmed segments), but that's a scope-reduction decision for
the business owner to make explicitly, not one to assume.

**Risk of delaying**: High for product-market fit confidence; every pricing/scope/accuracy decision made without
this is a guess dressed up as a decision.

**Acceptance criteria for closure**: At minimum, a reduced-but-real research pass completed and findings written
up, OR an explicit business-owner decision to proceed without it and accept that risk in writing.

---

## 7. Hosting architecture and cost-per-audio-hour measurement

**Decision/requirement**: Stand up real production hosting for the backend (API, relay, optional Canary worker),
then measure actual cost per audio-hour transcribed.

**Why it matters**: The backend currently runs on a developer's Mac behind a free ngrok tunnel — there is no
real hosting to measure cost against, and this setup cannot survive a restart of that one machine.

**Current evidence and status**: Frontend is genuinely hosted (Vercel, `scriptliv.com` + `www.scriptliv.com`,
valid TLS, verified working end to end). Backend is **not hosted** — `PRODUCTION_RUNBOOK.md` describes a target
architecture (Docker Compose, Caddy TLS, relay on a GPU-capable host) that has never been deployed; the Docker
images are written but, per the runbook's own words, "not built on the author's machine." A GKE/cloud-sizing
estimate exists in `STT_Performance_Infrastructure_Report.pdf` (§9b) but it's extrapolated from this one Mac's
measured numbers, not a deployed-and-billed environment.

**Requires**: Engineering work (deploy per the runbook) + business-owner approval on hosting budget/provider
before that work starts, since GPU-capable hosting has real recurring cost implications.

**Recommended default**: Don't default a provider/budget here — genuinely needs an owner decision given the cost
range between a CPU-only instance and a GPU instance for Canary is large (see the infrastructure report's own
estimates). Recommend approving a budget ceiling first, then let engineering pick the specific instance type
within it.

**Risk of delaying**: The entire system remains a demo, not a product, until this is resolved — it's the single
largest gap between "works today" and "launchable."

**Acceptance criteria for closure**: Hosting budget approved and deployment started (doesn't need to be live
before Phase 0 closes, but should be scoped and budgeted, matching item 5's Cashfree KYC treatment).

---

## 8. Outstanding technical risks, including the known relay test failure

**Decision/requirement**: Triage and prioritize known technical risks; decide which block Phase 1 vs. which can
run in parallel with it.

**Why it matters**: Some of these are cosmetic gaps (missing dependency scan), others describe a real,
reproducible behavior bug.

**Current evidence and status**:
- **`test_partial_accumulator_resets_across_a_final`** (`relays_phase7c/tests/test_phase7_regressions.py`) is
  currently failing. Verified this session: it fails identically on a much older commit (checked via a git
  worktree at commit `922c695`, well before this branch's recent work), so it's a **pre-existing bug**, not a
  regression introduced by Cashfree/Parakeet-v2/Canary work. The assertion describes a real product-facing
  property — after a sentence is finalized, the next partial text should start empty, not carry over
  stale words — so this is worth treating as a genuine latent bug, not just a flaky/ignorable test, until someone
  actually investigates why the accumulator isn't resetting.
- No penetration test has been run.
- No dependency scan of `relays_phase7c/requirements.txt` or the Flutter package set (API and web dependencies
  *are* scanned in CI via `pip-audit`/`npm audit`, per `PRODUCTION_RUNBOOK.md` §10).
- No edge rate limiting on the WebSocket or public share endpoints.
- Real email delivery (Gmail OAuth2, Resend/Outlook) has only ever been mock-tested, never sent to a real inbox.

**Requires**: Engineering work for all of the above; business-owner approval only on sequencing/priority (e.g.,
is the relay bug a launch blocker or a fast-follow).

**Recommended default**: Treat the relay accumulator bug as a Phase 1 blocker (it's a correctness bug a real user
could notice mid-conversation) — recommend investigating and fixing before Phase 1 feature work starts, not
after. Pen test, dependency scans, and rate limiting are launch blockers (per the runbook) but not necessarily
Phase 0/1 boundary blockers — they can run in parallel with Phase 1 engineering work.

**Risk of delaying**: The accumulator bug, if real, degrades the core live-transcription experience — the
highest-risk item on this list to leave unexamined.

**Acceptance criteria for closure**: Either the accumulator bug is root-caused and fixed, or a business-owner-
accepted written decision exists to ship with it as a known issue and track it for a fast-follow.

**Owner decision recorded**: `PHASE_0_OWNER_DECISIONS.md` #8 and non-negotiable A — the relay accumulator bug
**must be fixed and regression-tested before release**; this is now a firm release gate, not an optional
fast-follow to weigh. That resolves the sequencing/priority call this item asked for. It does **not** satisfy the
acceptance criterion above: the bug itself has not been root-caused or fixed, and no "ship with it as a known
issue" exception was granted — the opposite was decided. The remaining work here is purely engineering.

---

## 9. iOS simulator/device validation

**Decision/requirement**: Decide whether iOS blocks launch, and if it's in scope, actually run it (not just
build it).

**Why it matters**: iOS was previously assumed completely unbuildable in this environment; that assumption was
wrong (Phase 0 discovery, new finding this pass).

**Current evidence and status**: `flutter build ios --no-codesign --simulator` succeeds and produces a real
`Runner.app` on this machine's Xcode 27.2 / CocoaPods 1.17.0. No iOS Simulator *runtime* is installed, so the
build has never been launched or interacted with — mic capture, background audio behavior, permission prompts,
Universal Links (`https://scriptliv.com/s/<token>`), and the App Store submission checklist remain genuinely
unverified.

**Requires**: Engineering work (download a simulator runtime or get a physical iPhone, then run the real app
flow) + business-owner decision on whether iOS is in v1 scope at all (ties to item 2).

**Recommended default**: If iOS is excluded from v1 (recommended default in item 2), this item doesn't block
Phase 0 closure — just needs to be revisited when iOS re-enters scope.

**Risk of delaying**: Low if iOS is genuinely out of v1 scope; otherwise this is a real, not-yet-started
verification task with its own lead time (App Store review alone takes real calendar days).

**Acceptance criteria for closure**: Either iOS is formally excluded from v1 (see item 2), or it has been run
on a real simulator/device with the core flow (register → record → share → view) verified.

**Owner decision recorded**: `PHASE_0_OWNER_DECISIONS.md` #3 — iOS is **deferred** from V1 launch, not abandoned;
the build verification already done (Xcode 27.2, clean `Runner.app`) stands and should not be re-litigated when
iOS re-enters scope. This satisfies the first branch of the acceptance criterion ("formally excluded from v1") —
this item no longer blocks Phase 0 closure. Running the app on a real simulator/device remains unstarted and
only becomes relevant again once iOS re-enters scope.

---

## 10. Security, privacy and consent requirements

**Decision/requirement**: Decide which of the known-open security/legal items are launch blockers vs. acceptable
to carry into early launch with a tracked remediation plan.

**Why it matters**: Several of these are real legal/compliance exposure, not just engineering nice-to-haves.

**Current evidence and status** (from Phase 0 discovery §5 and the runbook):
- Terms & Privacy pages are an **unreviewed legal draft** — real legal exposure if launched as-is.
- No data retention policy sign-off; a draft exists (`PRODUCTION_RUNBOOK.md` §8) but the payment-record retention
  period explicitly needs accountant confirmation.
- No independent penetration test; no scan of relay/Flutter dependencies.
- Cashfree sandbox-only — no live payment, no live webhook, ever exercised.
- Consent: there is no separate "you are being recorded" disclosure screen beyond the record button's own
  state change. This matches a self-recording product (the speaker records themselves) rather than a
  third-party-recording product, which is a reasonable default, but it has not been explicitly confirmed as
  correct by the business/legal owner — worth a deliberate yes rather than an assumed one, especially if a
  future feature lets someone record a call with others present.

**Requires**: Legal review (Terms/Privacy, retention policy) — business-owner task, likely needs outside counsel.
Pen test and dependency scans — engineering/security task. Consent-model confirmation — business-owner decision.

**Recommended default**: Do not launch publicly with unreviewed Terms/Privacy — treat legal review as a hard
launch blocker, not a fast-follow. Pen test and dependency scans are strongly recommended before launch but can
run in parallel with other Phase 1 work if timeline pressure requires it.

**Risk of delaying**: High — this is the category most likely to create real legal/compliance liability if
skipped, as opposed to a product-quality risk.

**Acceptance criteria for closure**: Legal review scheduled or completed; retention policy signed off; pen test
and dependency scans at minimum scheduled with a date.

**Owner decision recorded**: `PHASE_0_OWNER_DECISIONS.md` #9 — legal/privacy review is now a **hard gate before
public launch**, not a fast-follow or an acceptable-to-carry-forward item. That resolves the "blocker vs.
acceptable to carry into early launch" call this item asked for, in favor of the strictest option. It does **not**
satisfy the acceptance criterion above: the review itself has not started, the retention policy is still
unsigned, and no pen test or dependency scan has a scheduled date.

**Consent draft, explicitly not legal clearance**: `PHASE_0_CUSTOMER_DISCOVERY_MATERIALS.md` §2 contains a draft
consent script for use in customer-discovery interviews/observations. That script is explicitly marked in that
document as a draft the researcher reads aloud, "not a legal document," and "not been through the legal review
that closure checklist item 10 requires." It must not be read, here or anywhere else, as satisfying any part of
this item's acceptance criteria — the legal-review gate above covers Terms/Privacy/retention for the *product*,
and separately, actual data-handling/consent practices must be checked against that review before any real
interview or observation begins. Nothing in this checklist or the owner-decision record treats the draft script
as sufficient on its own.

---

## Summary table

Two separate columns, deliberately: **Decision status** reflects whether the business owner has made a call (per
`PHASE_0_OWNER_DECISIONS.md`). **Execution status** reflects whether the underlying work is actually done. A row
can be fully decided and still not executed — that is the normal, expected state for most rows below, not a
contradiction.

| # | Area | Decision status | Execution status (PASS / PARTIAL / NOT STARTED) | Owner |
|---|---|---|---|---|
| 1 | Target customer and first market | **Decided** (market + segment named; function-vs-segment sub-question still open) | NOT STARTED (no segment-specific product work; discovery hasn't validated it) | Business owner |
| 2 | Launch scope and exclusions | **Decided** (platforms, feature set, exclusions all named) | PARTIAL (facts known and now signed off as a decision; iOS run-on-device still outstanding) | Business owner |
| 3 | Supported languages | **Decided** (English-only confirmed) | PASS (engineering fact and business confirmation now match) | Business owner |
| 4 | Accuracy/latency targets | Not decided — no target number given | NOT STARTED (baselines exist, targets don't) | Business owner + engineering |
| 5 | Pricing/subscription policy | **Decided as proposed**, not final | PARTIAL (built and tested; live-mode switch not started) | Business owner + engineering |
| 6 | Customer discovery | Not decided — no reduced target given (non-negotiable B) | NOT STARTED | Business owner / research |
| 7 | Hosting + cost-per-audio-hour | Not decided — no provider/budget chosen (non-negotiable C) | NOT STARTED (no real hosting exists yet) | Business owner + engineering |
| 8 | Technical risk triage (incl. relay bug) | **Decided**: fix is a release gate, not optional | PARTIAL (bug itself still unfixed; other risks identified, not all triaged) | Engineering |
| 9 | iOS validation | **Decided**: deferred from V1 | PARTIAL (build verification stands; run-on-device still unstarted, not currently blocking) | Engineering (+ business owner on scope) |
| 10 | Security/privacy/consent | **Decided**: legal review is a hard gate | PARTIAL (gaps known; review itself not started; consent draft is not legal clearance) | Business owner (legal) + engineering |

---

## Final recommendation on Phase 0 closure

**Still not ready for formal closure, but materially closer on the decision side than when this checklist was
first written.** `PHASE_0_OWNER_DECISIONS.md` has since settled items 1, 2, 3, 5, 8, 9, and 10 as business
decisions — that is real, recorded progress, not a reassessment of this checklist's original findings. But a
decision being made does not mean the corresponding work is done, and Phase 0's own exit gate (*launch scope
agreed* and *baseline measurements exist*) is judged on execution, not on decisions alone.

**What execution genuinely remains, cutting across both the original checklist and the owner-decision record**:
item 4 (accuracy/latency targets — no target number exists), item 6 (customer discovery — zero interviews,
zero observations, no reduced target given), item 7 (hosting — no provider or budget chosen), item 8's bug fix
(decided as a release gate, but the bug itself is unfixed), and item 10's actual legal review (decided as a hard
gate, but the review hasn't started). These five are not engineering blockers in the sense of "unknown how to do
them" — they're work that hasn't started, now with clearer business direction on priority than before.

Two items are no longer open at all in any sense relevant to Phase 0 closure: item 3 (English-only, fully
settled) and item 9 (iOS formally deferred from v1, so its remaining gap — run-on-device — doesn't block
closure).

**Recommended path, updated**: continue treating this checklist plus the owner-decision record together as the
Phase 0 closure work. The decisions already made resolve the *business* half of items 1, 2, 3, 5, 8, 9, and 10;
nothing further is needed from the business owner on those seven specifically to call Phase 0 "decision-complete."
What's left to actually close Phase 0 is now narrower and better defined: get a real (even if reduced) customer
discovery pass done and documented as its own decision, pick a hosting provider/budget, set an accuracy/latency
target, fix the relay bug, and start the legal review. None of those five are blocked on any further paperwork —
they're the real remaining work. Two items from the prior review remain explicitly unresolved and are **not**
closed by this update: whether "recruitment, technology delivery and sales" should also be a required research
category (item 1's open sub-question), and confirming that the discovery-materials consent draft has been
checked against actual data-handling practice before any real interview or observation begins (item 10).
