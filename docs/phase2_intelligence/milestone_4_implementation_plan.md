# ScriptLiv Phase 2, Milestone 4 — Action Items (Implementation Summary)

**Status: Implementation + deterministic tests + evaluation dataset/rubric complete. No live model call has
been made. Live evaluation requires separate explicit authorization, same as every other milestone.**

## 1. Scope

Spec (Phase 2 build scope, bullet 4): *"Action items: task, owner, due date, status, evidence and confidence;
unknown owner/date remains unassigned."* Delivered as a new `action_items` artifact type reusing the existing
generic artifact/version/correction architecture (`intelligence.py`'s `_TYPE_CONFIG`, `start_generation`,
`regenerate`, `correct`, `_generate_version`) — no shared dispatch function was modified, only a new config
entry added.

## 2. What was reused unchanged from Milestone 3

The honesty backstops for *who* and *by when* are the exact same problem for a commitment as for a decision,
so they are reused as-is, not reimplemented: `_owner_is_explicitly_assigned`, `_date_is_explicitly_assigned`,
`_assignment_evidence_is_hedged`, `_evidence_supports_claim`, `_validate_claim`,
`_extract_hedge_uncertainties`, `_extract_explicit_unknowns`, `_extract_ungrounded_owner_date_uncertainties`,
`_extract_hedged_owner_date_uncertainties`, `_dedup_uncertainties`. Action items use `task`/`evidence_seqs`
where decisions use `text`/`evidence_seqs`; the shared extractors (which only read `.get("text")`) are reused
via a one-line view (`{"text": i["task"]}`) rather than being duplicated for a different field name.

## 3. What is genuinely new

- **`status`** (`open`/`done`/`cancelled`) has no Milestone 3 equivalent. It is derived from the item's own
  cited evidence text (`_status_from_evidence`), never trusted blindly from the model's own claim — a
  model-claimed status that disagrees with the evidence-derived one is demoted and flagged
  (`status_unsupported`), same "don't trust the model's own honesty bookkeeping unconditionally" philosophy
  as every other backstop in this module. `"open"` is the safe default when no resolution is stated.
- **Reassignment handling.** Milestone 3's reversal rule ("keep BOTH as separate entries") does not map
  cleanly onto one ongoing task — a reassigned task is still one task. Instead, when a task's cited evidence
  contains more than one assignment-marked name (which Milestone 3's ambiguity rule alone would null), an
  explicit reassignment phrase in that same evidence (`_REASSIGN_MARKERS`) resolves it to whichever marked
  name is most tightly bound to an assignment verb in the LATEST cited line (`_reassignment_owner`, using a
  new `_ownership_marker_offset` helper extracted from `_line_assigns_ownership` without changing that
  function's observable behavior — verified by rerunning the full Milestone 3 suite after the extraction).
  Without an explicit reassignment phrase, multiple marked names remain genuinely ambiguous and still null out
  per Milestone 3's existing rule.
- **Cancellation handling.** A cancelled commitment is kept in the list with `status: "cancelled"`, not
  removed — so a reader can see what was called off instead of it silently vanishing.

## 4. Known limitation carried over from Milestone 3 (not fixed here, by design)

`_OWNER_POSITIVE_MARKERS`/`_WILL_VERB_RE` are shared, unmodified constants tuned for decision-owning language
("will own/handle/lead/manage/drive", or a literal "will &lt;verb&gt;"). Natural commitment phrasing that
doesn't use one of these forms — e.g. "Dana **agreed to** review the PR" — is not recognized as an explicit
assignment by the shared heuristic. Widening the shared marker set would change Milestone 3's own grounding
behavior, which is out of bounds for this milestone (M1-M3 must stay byte-identical except for new dict
entries). The eval dataset's own commitment phrasing was written to use recognized forms ("X will &lt;verb&gt;"),
the same convention Milestone 3's own eval-d01 already used. This is a real, documented gap for a future
cross-milestone marker-set review, not a defect introduced by this milestone.

## 5. Files changed

- `scriptliv_api/app/intelligence.py` — added `ACTION_ITEMS_PROMPT_VERSION`, `_ACTION_ITEMS_SYSTEM_PROMPT`,
  `ACTION_ITEMS_SCHEMA`, `_validate_action_items`/`_validate_action_item`, `_empty_action_items_content`,
  `_status_from_evidence`, `_reassignment_owner`, `_extract_reassignment_uncertainties`,
  `_extract_status_conflict_uncertainties`, `_ownership_marker_offset` (extracted from
  `_line_assigns_ownership`, behavior-preserving), wired into `_TYPE_CONFIG["action_items"]` and
  `ARTIFACT_TYPES`.
- `scriptliv_api/app/routers/intelligence.py` — added the generate/get/correct/regenerate/versions/
  version-detail routes at `/v1/sessions/{id}/action-items...`, identical shape to the decisions router.
- `scriptliv_api/tests/test_action_items.py` — new, 33 tests: the 9 required scenarios (explicit owner+
  deadline, missing owner, missing deadline, tentative commitment, multiple speakers/assignments, reassigned
  task, cancelled task, prompt injection, unsupported commitment) plus the standard cross-cutting tests
  (auth, tenant isolation, version history, correction targeting, concurrent regenerate, empty transcript,
  fabricated-evidence rejection, malformed-payload 422s, prompt-text characterization).
- `scriptliv_web/lib/types.ts` — added `ActionItem`/`ActionItemsContent`/`ActionItemInput`/
  `ActionItemsContentInput`/`ActionItemsArtifact`/`ActionItemsVersionItem`.
- `scriptliv_web/lib/api.ts` — added `generateActionItems`/`getActionItems`/`correctActionItems`/
  `regenerateActionItems`/`actionItemsVersions`/`actionItemsVersionDetail`.
- `scriptliv_web/components/action-items-card.tsx` — new, mirrors `decisions-card.tsx`'s structure (view/edit/
  history), with an additional status select in edit mode and a status badge in view mode.
- `scriptliv_web/app/(app)/app/history/[id]/page.tsx` — wired `ActionItemsCard` in alongside `DecisionsCard`.
- `scriptliv_web/tests/action-items-api.test.ts` — new, 7 tests mirroring `decisions-api.test.ts`.
- `docs/phase2_intelligence/milestone_4_eval_transcripts.json` — new, 11 frozen synthetic cases, round-tripped
  through the real `_validate_action_items()` and confirmed to reproduce each reference exactly.
- `docs/phase2_intelligence/milestone_4_action_items_evaluation_rubric.md` — new, four-dimension rubric
  adapted from Milestone 3's, with Honesty extended to cover status/reassignment/cancellation.

## 6. Test results

- New: `test_action_items.py` — 33 passed.
- Full backend regression (`scriptliv_api`, includes M1/M2/M3): **612 passed, 4 skipped** (up from 582 passed
  before this milestone; same 4 skipped as before — no regression).
- Frontend: `npx tsc --noEmit` clean; full `npm run test` — **83 passed** across 9 files (up from 76 before
  this milestone, 7 new).

## 7. M1/M2/M3 integrity check

`git diff --stat` on `scriptliv_api/app/intelligence.py` shows additions only, in two places: (1) the new
Action Items section appended after the Decision Register section, before `_build_user_content`, and (2) the
`_ownership_marker_offset` extraction inside `_line_assigns_ownership` (behavior-preserving — M3's own 50
tests, including every owner/date hardening test, still pass unchanged after the extraction). `ARTIFACT_TYPES`
and `_TYPE_CONFIG` gained one new entry each; no existing entry, prompt string, schema, or prompt-version
constant for `executive_summary`/`structured_notes`/`decision_register` was touched. `routers/intelligence.py`
gained a new route block only, appended after the decisions routes. No file under `docs/phase2_intelligence/`
belonging to Milestones 1-3 (datasets, rubrics, final evaluation records, implementation plans) was modified.

## 8. Boundaries honored

No live Gemini/LLM call was made at any point. No staging, commit, or push was performed. `git status` was
checked before starting and after finishing — every pre-existing modified/untracked file outside this
milestone's scope (Canary/Svarah work, `relays_phase7c/`, `docs/validation/`, `scripts/`, etc.) is unchanged.

## 9. Next step

Live evaluation of this dataset against the real Gemini `action_items` prompt requires its own separate
explicit authorization, exactly as Milestones 1-3 each required before their first live run.
