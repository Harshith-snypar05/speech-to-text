# ScriptLiv Phase 2, Milestone 6 — Open Questions and Dependencies (Implementation Summary)

**Status: Implementation + deterministic tests + evaluation dataset/rubric complete. No live model call has
been made. Live evaluation requires separate explicit authorization, same as every other milestone.**

## 1. Scope

Spec (Phase 2 build scope, bullet 6): *"Open questions, dependencies and required follow-ups."* Delivered as
a new `open_questions` artifact type reusing the existing generic artifact/version/correction architecture
(`intelligence.py`'s `_TYPE_CONFIG`, `start_generation`, `regenerate`, `correct`, `_generate_version`) — no
shared dispatch function was modified, only a new config entry added.

## 2. What was reused unchanged from Milestones 3/4/5

"Who is explicitly responsible for following up or answering this" is the exact same honesty problem as a
decision/action-item/risk owner, so the owner backstops are reused as-is: `_owner_is_explicitly_assigned`,
`_assignment_evidence_is_hedged`, `_evidence_supports_claim`, `_validate_claim`, `_extract_hedge_
uncertainties`, `_extract_explicit_unknowns`, `_dedup_uncertainties`. `context`/`related_to`/`follow_up`/
`answer` all reuse Milestone 3's `_rationale_is_grounded` unchanged — it only cares that a free-text field
adds real content beyond restating its subject AND shares content with the cited evidence, which applies
identically to a decision's rationale and a question's context/related item/follow-up/answer. Open questions
use `question`/`evidence_seqs` where decisions use `text`, action items use `task`, and risks use `issue`;
the shared extractors (which only read `.get("text")`) are reused via the same one-line view trick
Milestones 4/5 established, rather than duplicated for a different field name.

Four otherwise-identical per-field "unsupported" uncertainty extractors (for context/related_to/follow_up/
answer) were consolidated into one shared `_extract_unsupported_text_field_uncertainties(items, existing,
field_label)` instead of writing four near-duplicate functions by hand the way Milestone 5 wrote
`_extract_unsupported_impact_uncertainties`/`_extract_unsupported_mitigation_uncertainties` separately — same
behavior, same note template, parameterized by field label. This is a pure internal consolidation; it does
not change Milestone 5's own functions, which are left as they were.

## 3. What is genuinely new

- **`kind`** (`question`/`dependency`) is a plain model-classified enum, same trust level as Milestone 5's
  `kind` (risk/blocker): defaulted to a safe value (`"question"`) on anything invalid. Not independently
  re-derived from evidence — "question vs blocking dependency" is a judgment call about shape, not a
  specific, checkable fact like a name or a date.
- **`answer`, gated on `resolution_status`.** This is the one mechanism with no M3-M5 equivalent.
  `resolution_status` is ground-truthed from the item's own cited evidence exactly like Milestone 4's task
  status / Milestone 5's risk status (`_open_question_status_from_evidence`) — but unlike those, a
  still-"open" question must never carry an invented answer. `answer` is forced to `""` whenever the computed
  status is not `"resolved"`, regardless of anything the model claimed; only when genuinely resolved is a
  non-empty answer kept, and even then only if it clears the same grounding check as the other free-text
  fields. This is the single highest-stakes backstop in this milestone, the direct analogue of Milestone 3's
  "never invent an owner/date."
- **Contradiction** is deliberately *not* given a new code mechanism — handled the same way Milestones 2/5
  already handle conflicting claims (prompt instructs keeping both as separate entries plus a matching
  uncertainty). A live validator check (§4 below) additionally confirms neither side's self-declared
  "resolved" claim is trusted just because it sounds confident — both entries are still ground-truthed
  independently.

## 4. Bug found and fixed during dataset authoring (not a pre-existing defect reaching this milestone from elsewhere)

While building the eval dataset, `_QUESTION_RESOLVED_MARKERS` originally included a bare `"answered"` marker.
Testing it against a realistic "still unresolved" transcript line — *"nobody's answered that yet"* — showed
it being misclassified as `resolved`, because the substring `"answered"` appears inside the word describing
the exact opposite situation. Fixed by removing the bare marker (kept every other marker, which are all
positive-direction phrases — `"resolved"`, `"turns out"`, `"confirmed that"`, etc. — with no common negated
form in ordinary speech). A dedicated regression test
(`test_negated_answered_phrasing_does_not_falsely_trigger_resolved_status`) locks this in. This was caught
*before* it could reach a live evaluation run or a real user, by deliberately testing the honesty backstop
against its own most likely real-world failure phrasing — not found by chance.

## 5. Scoping decisions

- **No separate `confidence` field.** Same reasoning as Milestones 1-5: confidence/uncertainty is expressed
  via the shared `uncertainties` mechanism + hedge detection, not a numeric per-item field, which none of the
  prior milestones have either.
- **`related_to` is free text, not a structured cross-artifact reference.** The spec says "related decision
  or action, when supported" — read as evidence-based textual grounding (the same cited-evidence discipline
  every other field uses), not a requirement to build real cross-artifact linking infrastructure (a decision
  ID, an action-item ID) that no other milestone has and that was explicitly out of scope per the task's own
  framing ("no real cross-artifact linking infrastructure needed").
- **Resolution is one entry with a status field, not two entries like a Milestone 3 reversal.** A question
  getting answered later in the same transcript is a lifecycle (open -> resolved), not a correction of an
  earlier wrong statement — so unlike Milestone 3's reversed-decision handling (which keeps both the original
  and updated decision as separate entries), an open question keeps ONE entry whose `resolution_status`/
  `answer` reflect the latest evidence, while the evidence list itself (which still cites the original
  question line) preserves the trace that it was raised as unresolved in the first place.

## 6. Files changed

- `scriptliv_api/app/intelligence.py` — added `ARTIFACT_TYPES` entry, `OPEN_QUESTIONS_PROMPT_VERSION = 1`,
  `_OPEN_QUESTIONS_SYSTEM_PROMPT`, `OPEN_QUESTIONS_SCHEMA`, `_validate_open_questions` and its helpers, `_TYPE_
  CONFIG["open_questions"]` entry. Also fixed `_QUESTION_RESOLVED_MARKERS` per §4 above (new constant, not a
  change to any M1-M5 constant).
- `scriptliv_api/app/routers/intelligence.py` — added a new route block (generate/get/correct/regenerate/
  versions/version-detail) at `/v1/sessions/{id}/open-questions...`, appended after the risks routes.
- `scriptliv_api/tests/test_open_questions.py` — new, 37 tests covering all 8 required scenarios (explicit
  open questions, unanswered questions, external dependencies, internal dependencies, resolved questions,
  contradictory answers, unsupported assumptions, prompt injection) plus the standard cross-cutting set
  (auth, tenant isolation, version history, correction targeting, concurrent regenerate races, empty
  transcript, fabricated-evidence rejection, malformed payloads, generation failure/recovery) and the
  negation-safety regression from §4.
- `scriptliv_web/lib/types.ts` / `lib/api.ts` — added `OpenQuestion*` types and API client methods, same
  shape as the Risks/Action Items additions.
- `scriptliv_web/components/open-questions-card.tsx` — new `OpenQuestionsCard` component, wired into
  `app/(app)/app/history/[id]/page.tsx` next to `RisksCard`.
- `scriptliv_web/tests/open-questions-api.test.ts` — new, 7 tests mirroring the other artifact types' API
  client test files.
- `scriptliv_api/run_phase2_eval.py` — added `"open_questions"` to `_DATASET_FILES` and `_FLAT_LIST_FIELD`
  (both pre-existing generic dicts; no dispatch logic duplicated).
- `docs/phase2_intelligence/milestone_6_eval_transcripts.json` — new, 13 frozen synthetic cases, round-tripped
  through the real `_validate_open_questions()` and confirmed to reproduce each reference exactly.
- `docs/phase2_intelligence/milestone_6_open_questions_evaluation_rubric.md` — new, four-dimension rubric
  adapted from Milestones 3/4/5's, with Honesty centered on the never-invent-an-answer backstop.

## 7. Test results

- New: `test_open_questions.py` — 37 passed.
- Full backend regression (`scriptliv_api`, includes M1-M5): **684 passed, 4 skipped** (up from 647 passed
  before this milestone; same 4 skipped as before — no regression).
- Frontend: `npx tsc --noEmit` clean; full `npm run test` — **97 passed** across 11 files (up from 90 before
  this milestone, 7 new).
- Eval harness `--dry-run` against the new dataset: all 13 cases run cleanly through the real validator with
  no provider call (`eval-q01`-`eval-q12` tagged `dry-run`, `eval-q13` — the empty-transcript case —
  `completed` with zero calls, same convention as every prior milestone's empty-transcript case).

## 8. M1-M5 integrity check

`git diff --stat` equivalent (the whole `docs/phase2_intelligence/` and backend intelligence/router files are
untracked from before this milestone, so compared by direct re-read instead): the new Open Questions section
was appended after the Risks and Blockers section, before `_build_user_content`. `ARTIFACT_TYPES` and
`_TYPE_CONFIG` gained one new entry each; `PROMPT_VERSION=3`, `NOTES_PROMPT_VERSION=1`, `DECISIONS_PROMPT_
VERSION=2`, `ACTION_ITEMS_PROMPT_VERSION=1`, and `RISKS_PROMPT_VERSION=1` are all confirmed unchanged by
direct read after this milestone's edits. No shared helper function's body was modified (only called).
`routers/intelligence.py` gained a new route block only, appended after the risks routes. `run_phase2_eval.py`
gained two new dict entries only. No file under `docs/phase2_intelligence/` belonging to Milestones 1-5
(datasets, rubrics, final evaluation records, implementation plans) was modified.

## 9. Boundaries honored

No live Gemini/LLM call was made at any point (the harness dry-run above calls the real validator directly,
never the provider). No staging, commit, or push was performed. `git status` was checked before starting and
after finishing — every pre-existing modified/untracked file outside this milestone's scope (Canary/Svarah
work, `relays_phase7c/`, `docs/validation/`, `scripts/`, etc.) is unchanged.

## 10. Next step

Live evaluation of this dataset against the real Gemini `open_questions` prompt requires its own separate
explicit authorization, exactly as Milestones 1-5 each required before their first live run.
