# ScriptLiv Phase 2, Milestone 9 — Corrections and Evaluation Feedback (Implementation Plan)

**Status: HUMAN-REVIEWED. Accepted with documented exceptions (see
`milestone_9_cross_milestone_checklist.md`'s Owner Decision, signed 2026-12-11).** No live-model evaluation
applies to M9 itself (no generation surface) — this acceptance covers implementation and deterministic-test
evidence only, the same convention every other milestone's acceptance record uses to distinguish live-model
quality from deterministic correctness. M1-M8 were each accepted earlier (M1: 2026-12-08; M2, M4:
2026-12-09; M3, M5, M6, M7, M8: 2026-12-10) — **Phase 2 is closed: all nine milestones now have an explicit
owner acceptance decision.**

## 1. What already existed (verified, not rebuilt)

Correction (`correct()`), regeneration (`regenerate()`), and version history (`version_list`/`version_detail`/
`_current_version`) already work for every `_TYPE_CONFIG`-registered artifact type (M1's `executive_summary`
through M6's `open_questions`, plus M8's six `meeting_template:<name>` types) via the shared architecture built
for M1 and extended, unchanged, by every milestone since. This already satisfies the spec's requirements 1-5:
users can correct generated content; the original generated `content` and a correction are both preserved on
the same version (`correct()` sets `versions.$.correction`, never touches `versions.$.content`); a correction
is never silently overwritten by a later regeneration (regeneration always allocates a *new* version number via
an atomic `$inc`, appended, never replacing an existing one); evidence provenance survives a correction (the
model's own generated content, with its own evidence, stays on the version record even once corrected).

M7's `qa_turns` is append-only and explicitly has no correction concept (see its own module docstring in
`intelligence.py`) — out of scope for "correction," but in scope for feedback capture below.

## 2. What was actually new for M9

### Version comparison (requirement 7)

`intelligence.version_compare(doc, version_a, version_b)` returns both versions' full `version_detail`
payloads side by side, keyed `a`/`b`. It adds no new truth about a version — it is a two-line function that
calls `version_detail` twice and returns `None` if either version number doesn't exist, the same "not found"
convention `version_detail` already used for one version. This works identically across every `_TYPE_CONFIG`
type (including M8's composite `meeting_template:<name>` keys) with zero per-type logic, because
`version_detail` already was type-agnostic.

The router wiring is NOT generic — it is one thin `GET .../versions/compare` route per existing URL namespace
(`summary`, `notes`, `decisions`, `action-items`, `risks`, `open-questions`, `templates/{name}`), matching the
convention every prior milestone already used (each milestone's own `generate`/`get`/`correct`/`regenerate`/
`versions`/`versions/{version}` routes are likewise one per namespace, not one generic `/artifacts/{type}`
route). A truly generic `/artifacts/{type}/versions/compare` route was considered and rejected: it would be the
only generic route in a router that otherwise deliberately keeps every artifact's URL and request/response
shape independently typed (see the router's own module docstring) — one new inconsistency to save seven
four-line functions wasn't a good trade.

**A real ordering hazard, caught and fixed before it shipped:** each `compare` route had to be registered
*before* its namespace's existing `GET .../versions/{version}` route. FastAPI/Starlette matches path templates
in registration order, and `{version}` has no string-level type constraint in the path pattern itself (the
`int` type hint is enforced by Pydantic validation *after* the route already matched) — so if `{version}` were
registered first, a request to `.../versions/compare` would match that route, fail to parse `"compare"` as an
int, and return a plain 422 instead of ever reaching the compare handler. Verified concretely, not just
reasoned about: `test_version_compare.py`'s very first test would have failed with a 422 instead of 200 had the
ordering been wrong, and was run against the actual registered route table, not a mock.

### Evaluation feedback capture (requirement 6)

A new, append-only `feedback` collection — same shape choice as M7's `qa_turns`, for the same reason: feedback
on one item is never a "correction" of another, and there is no "current" feedback to regenerate or replace.
`submit_feedback`/`list_feedback`/`delete_feedback` in `intelligence.py` are the entire storage layer; the
router's `FeedbackIn` model accepts either `artifact_type` + `version` (identifying a point in a versioned
artifact's history, the same identity `correct()` targets by) or `artifact_type: "ask"` + `turn_id` (identifying
one `qa_turns` document instead, since Ask This Meeting has no version concept). Exactly one of the two is
required by the router depending on `artifact_type`; `_KNOWN_ARTIFACT_TYPES` is derived from
`intelligence.ARTIFACT_TYPES | {"ask"} | {composite template keys}` rather than hand-listed, so it can't drift
out of sync with the real set of generatable types.

Four categories, exactly as specified: `incorrect`, `incomplete`, `unsupported`, `useful`. Each entry carries an
optional `quote` (what, specifically, is being flagged) and `note` (free text). Nothing here validates that the
quoted text or the referenced version/turn actually exists on the named artifact — feedback is deliberately
lightweight record-keeping, not a second evidence-grounding system; over-engineering referential integrity into
a feedback box was judged not worth it (YAGNI: nothing in the spec calls for it, and the four requirements that
matter — auditability, scoping, no training, no integrations — don't need it either).

### Requirement 9 (no auto-training) and requirement 10 (no unapproved integrations)

Verified by direct inspection, not merely asserted: there is no training/fine-tuning pipeline anywhere in this
codebase for feedback to reach (searched for it; none exists), and `submit_feedback`/`list_feedback`/
`delete_feedback` only ever read/write `db.feedback` — no outbound HTTP call, webhook, or third-party client is
constructed anywhere in the new code. Both requirements are satisfied by the absence of any mechanism that
could violate them, which is recorded explicitly in `intelligence.py`'s own module comment for this section so
a future reader doesn't have to re-derive it.

### Requirement 11 (auditability / deletion / permissions) — what was built, and DEF-01's history

Built: `delete_feedback` only deletes an entry matching both the caller's own `owner_id` and the named
`session_id` — the same ownership discipline every other write in this codebase already follows — and raises
`FeedbackNotFound` (never a different error) whether the id doesn't exist, belongs to a different session, or
belongs to a different owner, so a delete attempt never leaks which case it was. `list_feedback` is scoped to
exactly one session, same cross-tenant-leakage guard `qa_history` already documents for itself.

**Historical gap (as originally found, NOT the current state — see "Resolved" below):** while investigating
this requirement, inspection of `app/account_deletion.py`'s `STAGES` list and
`app/routers/sessions.py::delete_session` found that neither deletion path cleaned up the `artifacts` or
`qa_turns` collections — a tombstoned account's cascade (`STAGES`) deleted `transcript_events`, `sessions`,
`usage_minutes`, `usage_sessions`, `usage_ledger`, `addons`, `subscriptions`, `settings`, `billing_details`,
`email_tokens`, and `usage_locks`, but never `artifacts` or `qa_turns`; a single-session delete removed
`transcript_events` and the `sessions` document but likewise left any `artifacts`/`qa_turns` rows for that
session orphaned. This predated M9 entirely — true since M1 introduced `artifacts` and M7 introduced
`qa_turns`, for every milestone's data, not something M9 introduced. `feedback` (new in M9) had the identical
characteristic and was deliberately left that way at the time this section was first written, rather than
fixed unilaterally in only one of nine collections without its own review.

At the time this gap was found, it was left unfixed on purpose: `account_deletion.py` is a sensitive,
carefully designed resumable cascade (see its own docstring on tombstone-first deletion, staged idempotent
cleanup, and crash recovery), and `routers/sessions.py::delete_session` is a core, heavily-tested endpoint
used by every session in the product — widening either one's blast radius was judged to need its own explicit
authorization and its own focused test review, not a quiet addition folded into this feedback-capture
milestone.

**Resolved 2026-12-10 (DEF-01).** The owner separately and explicitly authorized exactly that follow-up, and
it has since been implemented and verified — this section is corrected here rather than left to describe a
gap that no longer exists. `app/account_deletion.py` gained an owner_id-scoped cascade stage for `artifacts`,
`qa_turns`, and `feedback`; `app/routers/sessions.py::delete_session` and `app/routers/admin.py::delete_session`
both gained the matching session_id-scoped per-session deletes. Verified by tests covering the full
account-deletion lifecycle, collision safety against the pre-existing, unrelated `user_id`-keyed
product-feedback mailbox that also lives in the `feedback` collection, sibling-session isolation (deleting one
session's data never touches another's), and the admin deletion path specifically. Full backend suite: 793
passed, 4 skipped. **Full fix description and the exact test names are in
`milestone_9_cross_milestone_checklist.md`'s "Gaps found" §1 — not repeated here to avoid the two documents
drifting out of sync again.** This fix does not itself accept M9; M9's acceptance remains a separate, still
outstanding decision (see §6).

## 3. Comprehensive cross-milestone evaluation: why a checklist, not a scored rubric

M1-M8's evaluation rubrics each score *live-model output quality* on a 1-5 scale per dimension (Grounding,
Completeness, Precision, Honesty, etc.) — that framework assumes a question like "is this generated content
good," which only makes sense for something an LLM produced. M9's own required test categories — correction
preservation, regeneration safety, version history, provenance integrity, tenant isolation, permission
enforcement, feedback capture, prompt injection, regression — are *system behavior* questions with a single
correct answer each (did the correction survive, or didn't it?), not graded, model-quality questions. Scoring
"tenant isolation: 4/5" would not mean anything. `milestone_9_cross_milestone_checklist.md` is built as a
checklist of deterministic test evidence instead, cross-referencing exactly which existing test (by file and
test name) proves each required category, and naming the few gaps that needed a new test.

## 4. Files changed

- `scriptliv_api/app/intelligence.py`: `version_compare`; `FEEDBACK_CATEGORIES`, `FeedbackNotFound`,
  `feedback_response`, `submit_feedback`, `list_feedback`, `delete_feedback`; `from bson import ObjectId` added
  to the top-level imports (previously only used by other modules).
- `scriptliv_api/app/routers/intelligence.py`: one `GET .../versions/compare` route per existing namespace
  (seven total), inserted before each namespace's `GET .../versions/{version}` route; `FeedbackIn`,
  `_KNOWN_ARTIFACT_TYPES`, and the three feedback endpoints (`POST`/`GET`/`DELETE /sessions/{id}/feedback...`).
- `scriptliv_api/app/db.py`: one additive index, `db.feedback.create_index([("session_id", 1), ("created_at", 1)])`.
- `scriptliv_api/tests/test_version_compare.py` (new, 9 tests), `scriptliv_api/tests/test_feedback.py` (new, 20 tests).
- `scriptliv_web/lib/types.ts`: `FeedbackCategory`, `FeedbackEntry`, `FeedbackInput`, `VersionCompareSide<T>`,
  `VersionCompareResult<T>`.
- `scriptliv_web/lib/api.ts`: `compare*Versions` for all seven versioned namespaces; `submitArtifactFeedback`,
  `listArtifactFeedback`, `deleteArtifactFeedback`.
- `scriptliv_web/components/feedback-control.tsx` (new, shared across all eight cards) and
  `scriptliv_web/components/version-compare.tsx` (new, shared across all seven versioned cards) — one
  component each, not duplicated per card.
- `scriptliv_web/components/{summary,notes,decisions,action-items,risks,open-questions,meeting-template,ask}-card.tsx`:
  each wired to the two shared components above (one `FeedbackControl` on its artifact/turn; `VersionCompare`
  additionally on every card except `ask-card.tsx`, which has no version history to compare).
- `scriptliv_web/tests/feedback-api.test.ts` (new, 7 tests: feedback submit/list/delete + version-compare API calls).
- `docs/phase2_intelligence/milestone_9_cross_milestone_checklist.md` (new).

## 5. Verification performed

- Backend full suite: **766 passed, 4 skipped** (was 737 before this milestone's 29 new tests: 9 + 20).
- Frontend: `tsc --noEmit` clean; full suite **118 passed** (was 111 before this milestone's 7 new tests).
- `git status` before and after: the pre-existing modified/untracked file set outside Phase 2 intelligence
  (Canary/Svarah, `relays_phase7c/`, `docs/validation/`, `scripts/`, etc.) is unchanged — nothing in that set
  was touched.
- M1-M8 prompt-version constants confirmed unchanged by direct read: `PROMPT_VERSION=3`,
  `NOTES_PROMPT_VERSION=1`, `DECISIONS_PROMPT_VERSION=2`, `ACTION_ITEMS_PROMPT_VERSION=1`,
  `RISKS_PROMPT_VERSION=1`, `OPEN_QUESTIONS_PROMPT_VERSION=1`, `MEETING_TEMPLATE_PROMPT_VERSION=1`,
  `ASK_PROMPT_VERSION=1`.
- No live Gemini/LLM call was made. No commit, push, or stage was performed.

## 6. What this milestone does NOT claim

- **Correction (2026-12-10): the two bullets below were accurate when first written and are now stale.**
  M4-M8's live evaluation and acceptance has since happened — corrected in place rather than left to mislead
  a future reader, per the same documentation-accuracy standard applied to the sibling checklist file.
- **Not live-evaluated, for M9 itself only.** Nothing in M9 is model-generated content, so there is no
  live-model evaluation run to authorize for M9 — this was never about M4-M8, and M4-M8's own live evaluation
  has since happened and is recorded in each one's own `milestone_N_final_human_evaluation.md`.
- **Correction (2026-12-11): this bullet is also now stale.** M9 itself has since been accepted — see the
  status banner above and `milestone_9_cross_milestone_checklist.md`'s Owner Decision. Historical note, no
  longer current: M9 was deferred on 2026-12-10, after M1-M8 (M1: 2026-12-08; M2, M4: 2026-12-09; M3, M5, M6,
  M7, M8: 2026-12-10) each already had a signed decision. **All nine milestones now have an explicit owner
  acceptance decision — Phase 2 is closed per the governing spec's own completion gate.**
- **The account-deletion/single-session-delete gap** (Section 2 above) **is fixed**, not merely documented —
  resolved 2026-12-10 under separate, explicit owner authorization. See
  `milestone_9_cross_milestone_checklist.md`'s "Gaps found" §1 for the full fix description and test evidence.
  This fix does not itself accept M9 — the deferral above still stands.
