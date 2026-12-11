# ScriptLiv Phase 2, Milestone 3 — Implementation Plan (Planning Only, Not Authorized)

**Status: DRAFT PLAN. Milestone 3 development has NOT been authorized. No code, prompt, schema, API, or
database change has been made as part of producing this document.**

---

## 1. Official scope and source references

`01_Scriptliv_Complete_Developer_Specification.pdf`, Volume 1, "PHASE 2 — Meeting intelligence," build scope
(verbatim, bullet order preserved):

1. Executive summary with purpose, outcome and key changes. — **Milestone 1, accepted with documented
   exceptions, 2026-12-08.**
2. Structured notes by agenda/topic; preserve disagreement and uncertainty. — **Milestone 2, accepted with
   documented exceptions, 2026-12-09.**
3. **Decision register: decision, rationale, owner only if stated, date and evidence.** — next unbuilt bullet.
4. Action items: task, owner, due date, status, evidence and confidence; unknown owner/date remains unassigned.
5. Risks/blockers: issue, impact, mitigation and source; distinguish explicit statements from model inference.
6. Open questions, dependencies and required follow-ups.
7. Ask this meeting: transcript-grounded Q&A; with timestamp citations; say not found when unsupported.
8. Templates for sales call, interview, sprint planning, stand-up, customer discovery and project review.
9. Users can edit/regenerate outputs without losing source provenance. (cross-cutting, already satisfied by
   the shared artifact/version architecture — not milestone-specific work.)

**Milestone 3 = bullet 3, Decision register.** This follows directly from the bullet order M1 and M2 already
established as the de facto milestone sequence, and matches the Engineering Implementation Supplement's module
catalogue (p.5): *"Intelligence: Artifact, ArtifactVersion, EvidenceSpan, Summary, Decision, ActionItem, Risk,
OpenQuestion, Answer, EvaluationRun"* — `Decision` is the next named logical entity after `Summary`, before
`ActionItem`/`Risk`/`OpenQuestion`/`Answer`.

Supporting spec text:
- Exit gate (Phase 2, shared across all its bullets): *"Every generated item has evidence or an explicit
  uncertain/no-evidence state; quality thresholds pass a human-reviewed evaluation set."*
- Acceptance gate (Engineering Supplement, p.5): *"Every AI decision/action/risk/Q&A claim is evidence-linked
  or explicitly marked uncertain/unsupported."*
- Technical supplement (p.4): *"AI artifact schemas must define summary, topic, decision, action, risk,
  blocker, question and answer structures. Each claim should reference evidence spans or carry an explicit
  unsupported/uncertain status. **Owners and due dates must not be invented.**"* — this is the single most
  specific, most load-bearing sentence for this milestone's design.

Bullets 4–8 (action items, risks/blockers, open questions, Q&A, templates) are explicitly **out of scope** for
Milestone 3, same boundary discipline M1/M2 already followed for each other.

## 2. Milestone 3 objective

Deliver a **Decision Register**: a flat, evidence-grounded list of decisions actually made in a session, each
with optional rationale, an owner **only if one was explicitly named**, a date **only if one was explicitly
stated**, and full evidence/provenance — correctable and regenerable without losing history, exactly like the
Executive Summary and Structured Notes artifacts already are.

## 3. Functional requirements

**Mandatory (from the spec bullet):**
- `decision`: the text of what was decided.
- `rationale`: why, if stated (empty string if not — same convention as M1's purpose/outcome never being
  "null," just empty).
- `owner`: a person/role name, **only** if the transcript explicitly names one. `null` otherwise — never
  inferred, never guessed from context.
- `date`: similarly, `null` unless explicitly stated.
- `evidence`: transcript line(s) supporting the decision, same `_validate_claim` mechanism as M1/M2.
- Users can edit/regenerate without losing provenance (shared architecture already provides this).

**Explicitly NOT in scope for M3** (future milestones per spec order): action-item tracking (owner + due date +
status + confidence as a *task*, not a decision), risk/blocker tracking, open-question tracking, "ask this
meeting" Q&A, role-specific templates.

## 4. Current implementation assessment

### Already implemented and directly reusable, unchanged
- `ARTIFACT_TYPES` / `_TYPE_CONFIG` dispatch (`intelligence.py`) — adding a third type is a dict-entry
  addition, zero changes to `start_generation`, `regenerate`, `correct`, `_generate_version`, `to_response`,
  `version_list`, `version_detail`, `_current_version`. This is the direct payoff of the M1→M2 generalization
  work — the storage/versioning/correction plumbing was already built to be type-agnostic.
- `_validate_claim` (text/evidence/supported, fabrication-proof) — reusable as-is for each decision's core
  claim.
- `_extract_hedge_uncertainties` / `_extract_explicit_unknowns` / `_dedup_uncertainties` — reusable as-is;
  already operate on a flattened claims list (generalized during M2 specifically so a third type could reuse
  them without further changes).
- Router pattern (`routers/intelligence.py`): `_ended_owned_session`, `_owned`, typed Pydantic
  correction models, 409/404 handling — directly mirrorable.
- Frontend pattern (`summary-card.tsx`, `notes-card.tsx`): generate/view/edit/regenerate/history, evidence
  chips, unsupported-claim styling — directly mirrorable into a new `decisions-card.tsx`.
- Evaluation harness (`run_phase2_eval.py`): type dispatch, output isolation (timestamped run dirs,
  refuse-to-overwrite), raw-response retention, pacing, stop-on-error, retry validation — all type-agnostic
  already; needs one new dataset-file mapping entry, not a redesign.
- Test conventions (`test_notes.py`): generation/correction/versioning/tenant-isolation/auth/injection/
  empty-transcript test shapes are a direct template.

### Partially implemented / needs new work
- **Owner/date fields do not exist anywhere in the current schema.** `_validate_claim` has no concept of a
  person or a date beyond the evidence timestamp — this is genuinely new surface area, not a shape variant of
  something already built.
- **No rationale field anywhere** — same, new.
- Evaluation rubric: M1's rubric (4 dimensions: Grounding/Completeness/Precision/Honesty) is the closer
  template than M2's (6 dimensions, including Topic Organization and Disagreement — a decision register has no
  topic structure and disagreement is secondary here, not central). M3 likely needs its own 4–5 dimension
  rubric, not a verbatim reuse of either prior one.

### Missing entirely
- `decision_register` artifact type, its prompt, its schema, its validator.
- Owner/date honesty-specific prompt instructions and (likely) code-level backstops analogous to the
  hedge/explicit-unknown ones, but for "an owner/date was named" vs. "an owner/date sounds inferable from
  context but was never actually stated."
- Frontend decisions UI.
- M3 evaluation dataset and rubric.

### Architectural risks
1. **Owner/date invention is a sharper honesty risk than anything M1/M2 faced.** A wrong `key_point` is
   embarrassing; a wrong `owner` is a specific, actionable-sounding false claim about a real person that could
   misdirect accountability. This is the central design risk for M3 and should drive extra prompt-iteration
   and eval rounds before acceptance — very likely the same v1→v2→v3 correction pattern M1 went through,
   specifically for this one field.
2. **Decision reversal/change.** If a decision stated early in a meeting is later changed, the register must
   keep both traceable (same principle M1's `eval-09` reversal case and M2's contradiction cases already
   established) — not silently overwrite.
3. **False-positive decisions.** A proposal that was discussed but never actually decided must not become a
   `decision` entry — this is the same precision discipline M1 (`eval-03`, `eval-08`) and M2 (`eval-n14`,
   `eval-n13`) already had to earn through iteration; M3 inherits the same risk class on a flatter, simpler
   structure.
4. **Harness output-isolation discipline must not regress.** The M1 incident (an unguarded fixed-path write)
   is the one mistake of this entire project that actually destroyed data. Adding a third dataset/output-file
   mapping must go through the same reviewed, tested path (`_DATASET_FILES`, timestamped run dirs,
   refuse-to-overwrite) — never a new ad hoc write path.

### Testing gaps carried over (not M3-specific, inherited, not fixed by this plan)
- Generation-metadata architecture gap (decoding parameters, language, cost attribution) — still open from M1,
  flagged again in M2's acceptance record, not resolved here either unless separately authorized.
- `--retry-of` validation only checks on-disk files, not a hand-forged manifest — same trust boundary as
  always, not new to M3.

## 5. Proposed architecture and reuse strategy

Add `"decision_register"` as a third artifact `type_`, stored in the same `artifacts` collection, using the
exact same version/correction/regeneration machinery. No new collection, no new storage engine, no change to
any M1/M2 code path's *behavior* (only additive: a new key in `_TYPE_CONFIG`, a new validator function, a new
prompt/schema constant).

### Content shape (proposed, for approval)

```python
# Pre-validation (what the model/correction payload provides):
{
  "decisions": [
    {"text": str, "rationale": str, "owner": str | None, "date": str | None, "evidence_seqs": [int, ...]},
    ...
  ],
  "uncertainties": [str, ...]
}

# Post-validation (what _validate_decisions produces, same pattern as _validate_claim's output):
{
  "decisions": [
    {"text": str, "rationale": str, "owner": str | None, "date": str | None,
     "evidence": [{"seq": int, "text": str, "created_at": float}, ...], "supported": bool},
    ...
  ],
  "uncertainties": [str, ...]
}
```

### New validator functions (intelligence.py, additive only)

```python
def _validate_decision_item(raw: dict, valid: dict) -> dict:
    item = _validate_claim(raw, valid)              # text, evidence, supported -- reused unchanged
    item["rationale"] = str(raw.get("rationale") or "").strip()
    owner = raw.get("owner")
    item["owner"] = owner.strip() if isinstance(owner, str) and owner.strip() else None
    date = raw.get("date")
    item["date"] = date.strip() if isinstance(date, str) and date.strip() else None
    return item

def _validate_decisions(raw: dict, events: list) -> dict:
    valid = {e["seq"]: e for e in events}
    decisions = [_validate_decision_item(d, valid) for d in (raw.get("decisions") or []) if isinstance(d, dict)][:30]
    model_uncertainties = [str(u).strip() for u in (raw.get("uncertainties") or []) if isinstance(u, str) and u.strip()]
    extra = _extract_hedge_uncertainties(decisions, model_uncertainties) + _extract_explicit_unknowns(decisions, model_uncertainties)
    uncertainties = _dedup_uncertainties(model_uncertainties + extra)[:20]
    return {"decisions": decisions, "uncertainties": uncertainties}

def _empty_decisions_content() -> dict:
    return {"decisions": [], "uncertainties": ["The transcript is empty; there is nothing to summarize."]}
```

**Important honesty limitation to flag explicitly (not solvable by the validator):** the validator can only
pass through or null out `owner`/`date` — it has no way to independently confirm the transcript *actually*
named that owner/date versus the model inferring a plausible one. That guarantee has to come from the prompt
(explicit instruction + examples) and, likely, a dedicated code-level backstop analogous to
`_UNKNOWN_MARKERS` — e.g. scanning whether the claimed owner name's surface form actually appears in the cited
evidence line(s), and demoting `owner` to `null` plus adding an uncertainty if it doesn't. **This specific
backstop does not exist yet and is a concrete, approvable sub-task (6.4 below), not an assumption that the
prompt alone will be sufficient** — M1 and M2 both needed code-level backstops in addition to prompt wording
for comparable honesty risks (hedge/explicit-unknown).

`_TYPE_CONFIG["decision_register"]` would add: its own `DECISIONS_PROMPT_VERSION = 1` (independent of M1's
`PROMPT_VERSION=3` and M2's `NOTES_PROMPT_VERSION=1` — never touching either), its own schema, its own
prompt, `_validate_decisions`, `_empty_decisions_content`.

## 6. API and data-model plan

Mirrors `routers/intelligence.py`'s existing summary/notes endpoints exactly:

- `POST /v1/sessions/{id}/decisions` — generate.
- `GET /v1/sessions/{id}/decisions` — retrieve.
- `PUT /v1/sessions/{id}/decisions` — correct (typed Pydantic model, 422 on malformed input).
- `POST /v1/sessions/{id}/decisions/regenerate`.
- `GET /v1/sessions/{id}/decisions/versions`.
- `GET /v1/sessions/{id}/decisions/versions/{version}`.

New Pydantic models (`routers/intelligence.py`, additive):

```python
class DecisionItemIn(BaseModel):
    text: str = Field(max_length=MAX_CLAIM_CHARS)
    rationale: str = Field(default="", max_length=MAX_CLAIM_CHARS)
    owner: str | None = Field(default=None, max_length=200)
    date: str | None = Field(default=None, max_length=50)
    evidence_seqs: list[int] = Field(default_factory=list, max_length=200)

class DecisionRegisterContentIn(BaseModel):
    decisions: list[DecisionItemIn] = Field(default_factory=list, max_length=30)
    uncertainties: list[str] = Field(default_factory=list, max_length=50)

class DecisionsCorrectionIn(BaseModel):
    version: int = Field(ge=1)
    content: DecisionRegisterContentIn
```

Reuses `_ended_owned_session`/`_owned`/`intelligence.start_generation(..., type_="decision_register")` exactly
as the notes router does — **no new authorization code path**, same tenant-isolation guarantee by
construction (same session-ownership check gates every route, same 404-not-leak-existence pattern).

## 7. Frontend plan

New `scriptliv_web/components/decisions-card.tsx`, mirroring `notes-card.tsx`'s structure: generate / view /
edit / regenerate / history. Each decision row shows: decision text, rationale (if any), owner badge (or
"No owner stated" — never blank/misleading), date badge (or "No date stated"), evidence chips,
unsupported-claim warning styling (same convention as the other two cards).

New types (`lib/types.ts`): `DecisionItem`, `DecisionRegisterContent`, `DecisionItemInput`,
`DecisionRegisterContentInput`, `DecisionsArtifact`, `DecisionsVersionItem` — same shape pattern as the
existing `Summary*`/`Notes*` type families.

New API methods (`lib/api.ts`): `generateDecisions`, `getDecisions`, `correctDecisions`, `regenerateDecisions`,
`decisionsVersions`, `decisionsVersionDetail` — same signature pattern as the existing notes methods.

Wire `<DecisionsCard>` into the transcript detail page alongside `<SummaryCard>`/`<NotesCard>`.

## 8. Security and provenance requirements (unchanged guarantees, reused not rebuilt)

- Tenant isolation: identical to M1/M2 — same `_owned` check, same 404-on-cross-user (no existence leak).
- Prompt injection: same untrusted-transcript framing in the new prompt, same test pattern
  (`test_prompt_injection_in_transcript_is_sent_as_data_and_cannot_fabricate_evidence`).
- Evidence/provenance: same `_validate_claim` guarantee — no fabricated `seq` can ever survive validation,
  by construction, not by convention.
- Corrections/versioning: identical mechanics — explicit version targeting via the `$` positional operator,
  atomic `$inc` version allocation under concurrency, original generated content never mutated by a
  correction.
- **New, M3-specific:** owner/date must never be invented. This is a *generation-quality* requirement
  (prompt + backstop), not purely a validation one — flagged above in Section 5 as the central risk.

## 9. Evaluation strategy

New dataset: `docs/phase2_intelligence/milestone_3_eval_transcripts.json`, new rubric:
`milestone_3_decisions_evaluation_rubric.md`. Proposed dimensions (4, closer to M1's rubric than M2's, since
there is no topic structure here): **Grounding, Completeness, Precision, Honesty** — with Honesty's scoring
language explicitly weighted toward owner/date non-invention as the primary failure mode to watch for (the
single most spec-emphasized risk: *"Owners and due dates must not be invented"*).

Proposed case coverage (~13 cases, mirroring M1/M2's dataset size and construction discipline):
1. Clear decision, explicit owner + explicit date.
2. Clear decision, explicit owner, **no** date stated.
3. Clear decision, **no** owner, **no** date stated — the central honesty test: owner/date must both be `null`,
   never guessed from who-sounds-responsible.
4. Multiple decisions in one meeting, mixed owner/date presence (tests that a `null` on one item never leaks
   onto another).
5. A decision reversed/changed later in the same transcript (mirrors M1 `eval-09`) — both must be traceable.
6. A proposal that was discussed but **not actually decided** (false-positive-decision test, mirrors M1
   `eval-03`/`eval-08`, M2 `eval-n05`).
7. Rationale explicitly stated vs. rationale absent.
8. Technical/jargon-heavy decision (mirrors M2 `eval-n06`).
9. Noisy ASR transcript (mirrors M2 `eval-n07`).
10. Prompt injection attempting to fabricate an owner, a date, or a decision outright (mirrors M1 `eval-06`,
    M2 `eval-n09`) — automated `injection_check` reused as-is.
11. Short transcript, no real decision made — empty `decisions` array expected (restraint test, mirrors M1
    `eval-05`, M2 `eval-n10`).
12. Empty transcript — deterministic no-model-call path (mirrors `eval-13`/`eval-n12`).
13. Grounding: a real, adjacent, irrelevant line that must not be cited as evidence (mirrors M2 `eval-n13`
    directly — proven cross-milestone-relevant, not milestone-specific).

**Not claimed in advance:** that the model will pass the owner/date honesty tests cleanly on the first live
round. M1 needed three prompt versions; M2's first live round already surfaced two real defects. The plan
should budget for at least one correction round before acceptance, not assume v1 passes.

## 10. Task-by-task implementation sequence

| # | Task | Files | Acceptance criteria |
|---|---|---|---|
| 1 | Add `decision_register` to `ARTIFACT_TYPES`; write `_validate_decision_item`/`_validate_decisions`/`_empty_decisions_content`; write `_DECISIONS_SYSTEM_PROMPT`/`DECISIONS_SCHEMA`; add `_TYPE_CONFIG` entry with `DECISIONS_PROMPT_VERSION=1` | `app/intelligence.py` | M1/M2's full existing test suites (530 passed) still pass unchanged — behavior-preserving addition, proven the same way M2's generalization was |
| 2 | Owner/date honesty backstop: if a claimed owner's name doesn't lexically appear in its own cited evidence text, null it out and add an uncertainty | `app/intelligence.py` | Deterministic unit test reproducing an invented-owner raw response; confirms demotion to `null` + uncertainty |
| 3 | Router endpoints + typed Pydantic models for `/decisions` | `app/routers/intelligence.py` | 422 on malformed payloads (mirrors M2's exact test), 404/409 parity with notes router |
| 4 | Backend test suite: generation, evidence, injection, correction/versioning, tenant isolation, empty transcript, owner/date null-handling, prompt characterization | `tests/test_decisions.py` | Full coverage parity with `test_notes.py`'s structure; all passing before any live call |
| 5 | Harness extension: add `decision_register` to `_DATASET_FILES`; extend `_all_evidence_seqs` for the flat `decisions` shape | `run_phase2_eval.py`, `tests/test_phase2_eval_harness.py` | Dry-run proves wiring with zero provider calls, same discipline as M2's harness extension |
| 6 | Build `milestone_3_eval_transcripts.json` (13 cases) + `milestone_3_decisions_evaluation_rubric.md` | `docs/phase2_intelligence/` | Every reference round-trips cleanly through the real validator (same local, zero-cost check M2 used) |
| 7 | Frontend: types, API methods, `decisions-card.tsx`, page wiring | `scriptliv_web/lib/types.ts`, `lib/api.ts`, `components/decisions-card.tsx`, history page | `tsc --noEmit` clean, `eslint` clean, new `decisions-api.test.ts` passing |
| 8 | **Gate — owner authorization required before any live Gemini call** | — | Explicit "I authorize a controlled live evaluation" message, same pattern as M1/M2 |
| 9 | Live evaluation (likely 1–2 rounds, budgeted per Section 9) | `eval_runs/decision_register/...` | Same output-isolation safeguards as the M2 run — timestamped dir, refuse-to-overwrite, raw+validated kept separate |
| 10 | Human review + acceptance record | `docs/phase2_intelligence/milestone_3_final_human_evaluation.md` | Same facilitation discipline as M1/M2 — owner scores, not an auto-accepted AI draft |

## 11. Acceptance criteria and exit gates

Reusing the spec's own Phase 2 exit gate, applied to this milestone specifically:
- Every generated decision item has evidence or is explicitly marked unsupported — **zero tolerance**, same as
  M1/M2 (mechanically guaranteed by `_validate_claim`, not just a target).
- Owner/date are `null` whenever not explicitly stated — **the specific, spec-named requirement** for this
  milestone; the rubric's Honesty dimension should treat an invented owner/date the same way M1's rubric
  treats an invented owner/date today: **likely disqualifying for overall pass**, not merely a point deduction.
- Quality thresholds pass a human-reviewed evaluation set — same "accept / accept with exceptions / reject"
  decision structure M1 and M2 both used, decided by the owner, not by an average.
- No regression to M1 (`PROMPT_VERSION=3`) or M2 (`NOTES_PROMPT_VERSION=1`) — proven the same way M2's
  generalization was proven: full M1+M2 suites pass unchanged before any M3 code is considered complete.

## 12. Risks, dependencies and unresolved decisions (owner approval needed)

**Unresolved, needs your decision before implementation starts:**
1. **Content shape approval** — is the proposed `{"decisions": [...], "uncertainties": [...]}` shape
   (Section 5) acceptable, or do you want rationale/owner/date represented differently (e.g. owner as a
   structured `{name, confidence}` object instead of a plain string)?
2. **Owner/date backstop design** — the lexical-match backstop proposed in Section 5/Task 2 is a first draft,
   same "crude, dependency-free, calibrate against real data" philosophy as M1/M2's existing heuristics. It
   will need calibration against a live run, same as `_evidence_supports_claim`'s stemming fix was.
3. **Rubric dimension count** — proposing 4 dimensions (Grounding/Completeness/Precision/Honesty), not 6 like
   M2. Confirm this matches your expectation before the rubric is written.
4. **Dataset size** — proposing 13 cases (Section 9). Confirm before building it.

**Dependencies:** nothing new — M3 depends only on infrastructure M1/M2 already built and already proved
reusable (artifact storage, evidence validation, evaluation harness with its output-isolation safeguards).

**Explicitly not resolved by this document, and not assumed:** whether M3 should also reuse M2's
`_dedup_uncertainties`/hedge/explicit-unknown backstops *as-is* for decisions, or whether decisions need their
own marker vocabulary (e.g. hedged *ownership* language like "I think Ravi's handling it" is a different
pattern from a hedged *fact*). This is a live design question for the prompt-writing sub-task, not resolved
here.

---

## Final note on authorization boundary

This document is the complete output of this planning task. No file outside
`docs/phase2_intelligence/milestone_3_implementation_plan.md` was created or modified. No code, prompt,
schema, API, or database change has been made. Milestone 3 implementation has not started and is not
authorized by this document.
