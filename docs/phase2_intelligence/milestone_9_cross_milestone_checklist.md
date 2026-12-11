# ScriptLiv Phase 2, Milestone 9 — Cross-Milestone Checklist (Corrections and Evaluation Feedback)

**Status: HUMAN-REVIEWED. Accepted with documented exceptions (see Owner Decision, signed 2026-12-11).**

## Why a checklist, not a scored rubric

M1-M8's evaluation rubrics (`milestone_1_human_evaluation_rubric.md` through
`milestone_8_templates_evaluation_rubric.md`) each score *live-model output quality* on a 1-5 scale per
dimension — Grounding, Completeness, Precision, Honesty, and milestone-specific additions. That framework
exists to answer "is this generated content good," a question that only makes sense for something an LLM
produced from a transcript.

M9's required test categories — correction preservation, regeneration safety, version history, provenance
integrity, tenant isolation, permission enforcement, feedback capture, prompt injection, regression — are
**system-behavior** questions, each with a single correct deterministic answer (did the correction survive
regeneration, or didn't it?), never a live-model quality judgment. Scoring "tenant isolation: 4/5" would not
mean anything, and no live Gemini call is needed to answer any of them. This document is therefore a
checklist of deterministic test evidence, not a scored rubric: each required category names the actual test(s)
(by file and test name) that proves it, run against the real FastAPI app and mongomock, never mocked at the
HTTP layer.

All tests named below were run as part of this milestone's own verification (`pytest -q`, full suite:
**766 passed, 4 skipped**). None require a live LLM call — every test file monkeypatches
`intelligence.get_llm_provider` with a deterministic fake.

## Checklist

### Correction preservation
Original generated content survives a correction; a correction targets the version explicitly named, never
"whichever is current."
- `test_intelligence.py::test_correction_survives_regeneration_and_history_keeps_both_versions`
- `test_intelligence.py::test_correction_targets_the_named_version_not_whichever_is_last`
- Same two tests, once per milestone type: `test_notes.py`, `test_decisions.py`, `test_action_items.py`,
  `test_risks.py`, `test_open_questions.py`, `test_templates.py` (each has its own copy, by design — see each
  file's own module docstring on why type modules don't share helpers).
- **New this milestone:** `test_version_compare.py::test_compare_reflects_a_correction_on_one_side_only` —
  confirms a comparison between a corrected version and an uncorrected one shows the right content on each
  side, and that `generated_content` (the model's own original output) is still visible on the corrected side.

### Regeneration safety
Regeneration never loses a prior version or its correction; concurrent regenerate calls never collide on a
version number.
- `test_intelligence.py::test_concurrent_regenerate_calls_never_produce_duplicate_version_numbers`
- `test_intelligence.py::test_generation_failure_is_recorded_and_regenerate_can_recover`
- Same pair, per type: `test_notes.py`, `test_decisions.py`, `test_action_items.py`, `test_risks.py`,
  `test_open_questions.py`, `test_templates.py`.

### Version history
Deterministic ordering by version number; full content + correction retrievable for any historical version.
- `test_intelligence.py::test_version_detail_endpoint_returns_full_content_and_correction`
- `test_intelligence.py::test_version_detail_for_a_version_that_does_not_exist_is_404`
- **New this milestone:** `test_version_compare.py` (9 tests) — the gap this milestone actually filled.
  Nothing before M9 let a caller see two versions *together*; every prior test only ever fetched one version
  at a time. `version_compare`/the seven `compare` routes/`test_version_compare.py` close that gap, across a
  plain `_TYPE_CONFIG` type, a composite `meeting_template:<name>` type, a corrected-vs-uncorrected pair, and
  the not-found cases (missing artifact, missing version, unknown template name, wrong owner).

### Provenance integrity
The model's own generated content is never overwritten by a correction; evidence stays attached to the version
that produced it.
- `test_intelligence.py::test_correction_evidence_is_revalidated_against_the_real_transcript`
- `test_intelligence.py::test_valid_correction_with_all_sections_still_works`
- `test_version_compare.py::test_compare_reflects_a_correction_on_one_side_only` (asserts
  `a["generated_content"]` still shows the pre-correction text).

### Tenant isolation
A user cannot read or act on another user's session/artifact/turn/feedback.
- `test_intelligence.py::test_cross_user_access_is_refused`, `::test_version_detail_cross_user_access_is_refused`
- Same pattern, per type: `test_notes.py`, `test_decisions.py`, `test_action_items.py`, `test_risks.py`,
  `test_open_questions.py`, `test_templates.py`.
- **New this milestone:** `test_version_compare.py::test_compare_is_refused_for_a_session_owned_by_someone_else`;
  `test_feedback.py::test_feedback_is_refused_for_a_session_owned_by_someone_else`,
  `::test_another_user_cannot_delete_feedback_on_a_session_they_do_not_own`,
  `::test_list_feedback_is_scoped_to_one_session_oldest_first` (confirms a second session's own entries never
  leak into the first session's list, the same within-owner scoping leakage check, not just cross-owner).

### Permission enforcement
Every mutating/reading endpoint requires authentication; ownership is checked before any data is returned.
- `test_intelligence.py::test_requires_auth` and the same test, per type, in every other type's test file.
- **New this milestone:** `test_version_compare.py::test_compare_requires_auth`,
  `test_feedback.py::test_feedback_requires_auth`.

### Feedback capture
All four categories accepted; scoped submit/list/delete; owner-only delete; unknown artifact type and missing
required identifier (version vs. turn_id) rejected.
- **New this milestone, all 20 tests in `test_feedback.py`**, in particular:
  `test_every_feedback_category_is_accepted` (parametrized over all four categories),
  `test_submit_feedback_on_a_versioned_artifact`, `test_submit_feedback_on_an_ask_turn`,
  `test_unknown_artifact_type_is_rejected`, `test_versioned_artifact_type_requires_a_version`,
  `test_ask_feedback_requires_a_turn_id`, `test_owner_can_delete_their_own_feedback`,
  `test_deleting_a_nonexistent_feedback_id_is_a_404`, `test_deleting_with_a_malformed_id_is_a_404_not_a_500`,
  `test_submit_list_delete_round_trip_at_the_storage_layer` (unit-level, bypassing the HTTP layer entirely).

### Prompt injection
A transcript (or, for Ask This Meeting, the question itself) containing an injection attempt never fabricates
evidence, an owner, a date, or an answer.
- `test_intelligence.py::test_prompt_injection_in_transcript_is_sent_as_data_and_cannot_fabricate_evidence`
- Same pattern, per type: `test_notes.py`, `test_decisions.py` (plus `eval-d10`'s dedicated dataset case),
  `test_action_items.py`, `test_risks.py`, `test_open_questions.py` (two variants — injected-via-transcript and
  injected-answer-even-if-the-model-complies), `test_templates.py`.
- `test_ask.py::test_injection_in_transcript_cannot_force_a_fabricated_answer`,
  `::test_injection_in_the_question_itself_does_not_bypass_grounding` — Ask This Meeting's extra surface (the
  question itself, not just the transcript) that no other milestone has, since no other milestone takes
  freeform user input as part of its own prompt.
- M9 introduces no new generation surface (feedback/compare are pure storage/retrieval, not LLM calls), so
  there is no new injection vector for M9 itself to test — confirmed by inspection: neither `submit_feedback`
  nor `version_compare` ever constructs a prompt or calls `get_llm_provider`.

### Regression across all previously-built milestones
- The full suite run performed for this milestone (**766 passed, 4 skipped**) *is* this evidence — every test
  file from M1 through M8 ran in the same process, against the same `app/intelligence.py` and
  `app/routers/intelligence.py` this milestone modified, and all of them still pass.
- Confirmed additionally, by direct read, that every prior milestone's prompt-version constant is numerically
  unchanged: `PROMPT_VERSION=3`, `NOTES_PROMPT_VERSION=1`, `DECISIONS_PROMPT_VERSION=2`,
  `ACTION_ITEMS_PROMPT_VERSION=1`, `RISKS_PROMPT_VERSION=1`, `OPEN_QUESTIONS_PROMPT_VERSION=1`,
  `MEETING_TEMPLATE_PROMPT_VERSION=1`, `ASK_PROMPT_VERSION=1`.

## Gaps found, not closed by this milestone

1. **RESOLVED 2026-12-10 (DEF-01).** Account-deletion and single-session-delete did not clean up `artifacts`,
   `qa_turns`, or `feedback`. Discovered while verifying requirement 11; pre-existing since M1/M7
   respectively, not introduced by M9. Fixed under separate, explicit owner authorization ("authorize a
   focused deletion-cascade fix and verification"): `app/account_deletion.py` gained a new `_by_owner()` stage
   factory and three new cascade stages (`artifacts`, `qa_turns`, `feedback`, keyed on `owner_id` — distinct
   from the pre-existing `feedback` product-feedback mailbox, which is `user_id`-keyed and remains retained,
   unchanged); `app/routers/sessions.py::delete_session` and `app/routers/admin.py::delete_session` both gained
   the matching per-session deletes. Verified by `tests/test_account_deletion.py`'s extended lifecycle fixture
   (cascade + retained-mailbox collision safety) and two new focused tests,
   `tests/test_api.py::test_delete_session_cascades_phase2_data_but_spares_a_sibling_session` and
   `tests/test_admin_protection.py::test_admin_delete_session_cascades_phase2_data`. Full backend suite: 793
   passed, 4 skipped (was 791 before this fix's two new tests were added). This fix does not change M9's own
   acceptance status — M9 remains deferred/not owner-accepted, per the same authorization.
2. **RESOLVED 2026-12-10 (stale as of the date above — corrected here, not re-litigated).** This item
   originally read: *"No live-model evaluation exists for M4 through M8... not yet authorized."* That is no
   longer accurate. Live evaluation has since run for M3 through M8, each with its own
   `milestone_N_final_human_evaluation.md`, and each has a signed owner decision: M3, M6, and M8 accepted with
   documented exceptions; M4 accepted with documented exceptions (2026-12-09); M5 and M7 accepted cleanly, no
   exceptions (2026-12-10). This checklist's own scope (M9's deterministic concerns) is unchanged by that —
   this entry only corrects the stale claim that no live evaluation had happened at all, which by the time of
   this correction was no longer true.

## Owner Decision (SIGNED)

**Reviewer:** Owner
**Date:** 2026-12-11
**Decision:** ☑ **Accept with documented exceptions**

The owner reviewed this checklist and `milestone_9_implementation_plan.md` and approves M9 as written, with
no changes to any item above.

**Exceptions accepted onto the record (not defects — deliberate scope boundaries, tracked for future work):**
1. `feedback` has no referential-integrity check confirming a quoted version/turn actually exists on the
   named artifact (`milestone_9_implementation_plan.md`, a deliberate YAGNI decision at implementation time,
   not an oversight).
2. DEF-01 (account/session-deletion not cascading to `artifacts`/`qa_turns`/`feedback`) was found during this
   milestone's own review and is recorded here as context, not as an outstanding exception — it was fixed and
   verified under separate owner authorization on 2026-12-10, before this acceptance.

**Scope of what is, and is not, verified by this acceptance:** M9 has no live-model generation surface, so
this acceptance covers implementation and deterministic-test evidence only (766+ backend tests touching M9
directly, 793 passed/4 skipped on the full suite as last run) — there is no live-model-quality dimension for
M9 to have passed or failed. This is consistent with every other milestone's acceptance record, which each
distinguish live-model quality from deterministic correctness explicitly.

**Milestone 9 (Corrections and Evaluation Feedback) is formally closed as ACCEPTED WITH DOCUMENTED
EXCEPTIONS.**
