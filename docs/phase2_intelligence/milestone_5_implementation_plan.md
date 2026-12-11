# ScriptLiv Phase 2, Milestone 5 — Risks and Blockers (Implementation Summary)

**Status: Implementation + deterministic tests + evaluation dataset/rubric complete. No live model call has
been made. Live evaluation requires separate explicit authorization, same as every other milestone.**

## 1. Scope

Spec (Phase 2 build scope, bullet 5): *"Risks/blockers: issue, impact, mitigation and source; distinguish
explicit statements from model inference."* Delivered as a new `risks_blockers` artifact type reusing the
existing generic artifact/version/correction architecture (`intelligence.py`'s `_TYPE_CONFIG`,
`start_generation`, `regenerate`, `correct`, `_generate_version`) — no shared dispatch function was modified,
only a new config entry added.

## 2. What was reused unchanged from Milestones 3/4

"Who is explicitly handling the mitigation" is the exact same honesty problem as a decision/action-item
owner, so the owner backstops are reused as-is: `_owner_is_explicitly_assigned`, `_assignment_evidence_is_
hedged`, `_evidence_supports_claim`, `_validate_claim`, `_extract_hedge_uncertainties`,
`_extract_explicit_unknowns`, `_dedup_uncertainties`. `impact`/`mitigation` reuse Milestone 3's
`_rationale_is_grounded` unchanged — it only cares that a free-text field adds real content beyond restating
its subject AND shares content with the cited evidence, which applies identically to "why this decision was
made" and "what this risk's impact/mitigation actually is." Risks use `issue`/`evidence_seqs` where decisions
use `text`/`evidence_seqs` and action items use `task`/`evidence_seqs`; the shared extractors (which only read
`.get("text")`) are reused via the same one-line view trick Milestone 4 established
(`{"text": i["issue"]}`), rather than being duplicated for a different field name. No `date` field exists
here — not part of this milestone's spec'd shape.

## 3. What is genuinely new

- **`kind`** (`risk`/`blocker`) is a plain model-classified enum, same trust level as Milestone 2's `kind`
  (fact/proposal/decision/unresolved): defaulted to a safe value (`"risk"`) on anything invalid. Unlike
  owner/impact/mitigation/status, it is not independently re-derived from evidence — "risk vs blocker" is a
  judgment call about whether something is actively stopping progress now, not a specific, independently-
  checkable fact like a name or a stated plan.
- **`impact`/`mitigation` grounding.** Both are free-text fields with the exact fabrication risk Milestone 3's
  `rationale` had before its own hardening round. Each gets its own independent `*_supported` flag and its
  own uncertainty-note template (`_extract_unsupported_impact_uncertainties`/`_extract_unsupported_mitigation_
  uncertainties`) — never conflated with each other or with the owner backstop, same "track every demotion
  reason separately" discipline the module already follows throughout.
- **`status`** (`open`/`resolved`) has its own marker set (`_RISK_RESOLVED_MARKERS`) and derivation function
  (`_risk_status_from_evidence`), separate from Milestone 4's `_status_from_evidence` — no "cancelled"
  equivalent here; a risk that stops applying is "resolved," not cancelled. Same "don't trust the model's own
  claim blindly" philosophy: a model-claimed status disagreeing with the evidence-derived one is demoted and
  flagged (`status_unsupported`).
- **Disagreement and speculation** are deliberately *not* given new code mechanisms. Both are handled the
  same way Milestone 2 already handles conflicting claims (prompt instructs keeping both as separate entries
  plus a matching uncertainty) and Milestones 1/3 already handle hedges (the existing hedge backstop, reused
  unchanged, scans the issue's own text). No new mechanism was needed for either — the existing primitives
  already cover these required behaviors once applied to this milestone's prompt and field shape.

## 4. Scoping decision: no separate severity/probability fields

The spec's requirement #4 ("never invent severity, probability, ownership, or mitigation") was read as a
*discipline* that applies to the free-text `impact`/`mitigation` fields, not as a mandate for dedicated
`severity`/`probability` schema fields — the milestone's own field list (issue, impact, mitigation, evidence,
status, confidence/uncertainty) does not name them separately, and confidence/uncertainty is already expressed
via the shared `uncertainties` mechanism + hedge detection, the same convention Milestones 1-4 use (none of
them has a numeric per-item confidence field either). Adding them would be scope beyond what was asked and
beyond what the existing honesty backstops can meaningfully ground (a word like "high" is too generic for the
crude substring-grounding approach this module deliberately uses throughout). Not fixed/added here; flagged as
a scoping decision, not an oversight.

## 5. Files changed

- `scriptliv_api/app/intelligence.py` — added `RISKS_PROMPT_VERSION`, `_RISKS_SYSTEM_PROMPT`, `RISKS_SCHEMA`,
  `_validate_risks`/`_validate_risk_item`, `_empty_risks_content`, `_risk_status_from_evidence`, and five
  dedicated uncertainty extractors (`_extract_ungrounded_owner_uncertainties`,
  `_extract_hedged_owner_uncertainties`, `_extract_unsupported_impact_uncertainties`,
  `_extract_unsupported_mitigation_uncertainties`, `_extract_risk_status_conflict_uncertainties`), wired into
  `_TYPE_CONFIG["risks_blockers"]` and `ARTIFACT_TYPES`.
- `scriptliv_api/app/routers/intelligence.py` — added the generate/get/correct/regenerate/versions/
  version-detail routes at `/v1/sessions/{id}/risks...`, identical shape to the decisions/action-items
  routers.
- `scriptliv_api/tests/test_risks.py` — new, 35 tests: the 8 required scenarios (explicit risk, explicit
  blocker, proposed mitigation, unresolved mitigation, contradictory opinions, speculative concerns, resolved
  risks, prompt injection) plus multiple-independent-items, plus the standard cross-cutting tests (auth,
  tenant isolation, version history, correction targeting, concurrent regenerate, empty transcript,
  fabricated-evidence rejection, malformed-payload 422s, prompt-text characterization).
- `scriptliv_web/lib/types.ts` — added `RiskItem`/`RisksContent`/`RiskItemInput`/`RisksContentInput`/
  `RisksArtifact`/`RisksVersionItem`.
- `scriptliv_web/lib/api.ts` — added `generateRisks`/`getRisks`/`correctRisks`/`regenerateRisks`/
  `risksVersions`/`risksVersionDetail`.
- `scriptliv_web/components/risks-card.tsx` — new, mirrors `action-items-card.tsx`'s structure (view/edit/
  history), with impact/mitigation text rows, a kind select, and a status select in edit mode, and kind/
  owner/status badges plus an "(unconfirmed)" suffix on impact/mitigation in view mode.
- `scriptliv_web/app/(app)/app/history/[id]/page.tsx` — wired `RisksCard` in alongside `ActionItemsCard`.
- `scriptliv_web/tests/risks-api.test.ts` — new, 7 tests mirroring `action-items-api.test.ts`.
- `scriptliv_api/run_phase2_eval.py` — added `"risks_blockers"` to `_DATASET_FILES` and `_FLAT_LIST_FIELD`
  (both pre-existing generic dicts; no dispatch logic duplicated).
- `docs/phase2_intelligence/milestone_5_eval_transcripts.json` — new, 11 frozen synthetic cases, round-tripped
  through the real `_validate_risks()` and confirmed to reproduce each reference exactly.
- `docs/phase2_intelligence/milestone_5_risks_evaluation_rubric.md` — new, four-dimension rubric adapted from
  Milestones 3/4's, with Honesty extended to cover impact/mitigation grounding, disagreement, and speculation.

## 6. Test results

- New: `test_risks.py` — 35 passed.
- Full backend regression (`scriptliv_api`, includes M1-M4): **647 passed, 4 skipped** (up from 612 passed
  before this milestone; same 4 skipped as before — no regression).
- Frontend: `npx tsc --noEmit` clean; full `npm run test` — **90 passed** across 10 files (up from 83 before
  this milestone, 7 new).
- Eval harness `--dry-run` against the new dataset: all 11 cases run cleanly through the real validator with
  no provider call (`eval-r01`-`eval-r10` tagged `dry-run`, `eval-r11` — the empty-transcript case —
  `completed` with zero calls, same convention as every prior milestone's empty-transcript case).

## 7. M1-M4 integrity check

`git diff --stat` on `scriptliv_api/app/intelligence.py` shows additions only, in one place: the new Risks and
Blockers section appended after the Action Items section, before `_build_user_content`. `ARTIFACT_TYPES` and
`_TYPE_CONFIG` gained one new entry each; no existing entry, prompt string, schema, or prompt-version constant
for `executive_summary`/`structured_notes`/`decision_register`/`action_items` was touched, and no shared
helper function's body was modified (only called). `routers/intelligence.py` gained a new route block only,
appended after the action-items routes. `run_phase2_eval.py` gained two new dict entries only. No file under
`docs/phase2_intelligence/` belonging to Milestones 1-4 (datasets, rubrics, final evaluation records,
implementation plans) was modified.

## 8. Boundaries honored

No live Gemini/LLM call was made at any point (the harness dry-run above calls the real validator directly,
never the provider). No staging, commit, or push was performed. `git status` was checked before starting and
after finishing — every pre-existing modified/untracked file outside this milestone's scope (Canary/Svarah
work, `relays_phase7c/`, `docs/validation/`, `scripts/`, etc.) is unchanged.

## 9. Next step

Live evaluation of this dataset against the real Gemini `risks_blockers` prompt requires its own separate
explicit authorization, exactly as Milestones 1-4 each required before their first live run.
