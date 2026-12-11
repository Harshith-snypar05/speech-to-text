# ScriptLiv Phase 2, Milestone 8 — Meeting Templates (Implementation Summary)

**Status: Implementation + deterministic tests + evaluation dataset/rubric complete. No live model call has
been made. Live evaluation requires separate explicit authorization, same as every other milestone.**

## 1. Scope

Spec (Phase 2 build scope, bullet 8): *"Templates for sales call, interview, sprint planning, stand-up,
customer discovery and project review."* Delivered as six templates, each organizing the SAME transcript into
a different, template-specific structure, reusing the Milestone 1-6 artifact/version architecture unchanged.

## 2. Design decision: one composite artifact type, not six hand-written ones

Six nearly-identical versioned artifact types (six prompts, six validators, six schemas, hand-copied the way
each of M3-M6 wrote its own `_validate_*` function) would cut directly against requirement 7, "keep templates
configurable and maintainable" — any shared fix (e.g. a future owner-grounding change) would need to land six
times. Instead:

- Every template's fields are one of exactly two generic shapes, both already proven across M1-M6:
  **"claims"** (plain evidence-grounded text + evidence_seqs, validated via `_validate_claim`, reused
  unchanged) and **"commitments"** (claims that may also carry an owner/date, validated via the new
  `_validate_meeting_commitment_item`, which reuses M3's `_owner_is_explicitly_assigned`,
  `_date_is_explicitly_assigned`, and `_assignment_evidence_is_hedged` unchanged — the exact same "never
  invent who or when" discipline every other milestone's owner/date field already has).
- `_MEETING_TEMPLATES` is the one small table giving each of the six templates its distinguishing field list
  (name, kind, prompt label) — see `app/intelligence.py`. Adding or adjusting a template's structure is a
  one-line table edit, not new validator/prompt code.
- The prompt and JSON schema are both BUILT from that table (`_build_template_prompt`, `_build_template_schema`)
  rather than hand-written six times. `_validate_meeting_template(template_name, raw, events)` is the one
  shared validator for all six, bound per-template via `functools.partial` when wired into `_TYPE_CONFIG`.
- Registered under a **composite key**, `f"meeting_template:{template_name}"` — one real DB artifact `type`
  string per template (e.g. `"meeting_template:sales_call"`), not one shared `"meeting_template"` type with
  an extra discriminator field. This was the deciding choice over the alternative (a single type with
  `template_name` threaded through `start_generation`/`regenerate`/`correct`/`_generate_version`'s own
  signatures): the composite-key approach requires **zero changes** to any of those four shared functions —
  they already treat `type_` as an opaque string key into `_TYPE_CONFIG`, so versioning, correction, and the
  unique `(session_id, type)` index (one artifact per session **per template**, which is the actually-desired
  behavior — a session can have a sales_call template and an interview template side by side, each with its
  own independent version history) all keep working unchanged, for free.

## 3. What is genuinely new (not reused)

- `_validate_meeting_commitment_item` — same shape and convention as `_validate_decision_item` (M3), minus
  `rationale` (no template field here plays that role). ~15 lines of item-shape glue around the real,
  unchanged owner/date backstops — same pattern M4/M5/M6 each wrote for their own `_validate_*_item`.
- `_build_template_prompt`/`_build_template_schema` — the only place this milestone generates prompt text or
  a JSON schema programmatically rather than as a literal string constant, specifically to avoid six
  hand-duplicated near-identical bodies.
- `field_kinds` in the validated content — a per-field map (`"claims"` or `"commitments"`) included in every
  template's output so the frontend/a reviewer can tell, without consulting source code, which fields are
  allowed to carry an owner/date.

## 4. Requirements checklist

1. **Each template defines its own output structure** — met; six distinct field lists in `_MEETING_TEMPLATES`.
2. **Reuse the existing artifact architecture** — met; zero changes to `start_generation`/`regenerate`/
   `correct`/`_generate_version`.
3. **Never invent missing information** — met; every commitments field reuses M3's owner/date backstops
   unchanged; claims fields reuse `_validate_claim`'s evidence-or-unsupported discipline unchanged.
4. **Preserve evidence and uncertainty** — met; same hedge/explicit-unknown backstops reused via the
   established `view()` adapter pattern (M4/M5/M6 precedent) over a flattened cross-field claim list.
5. **Editable outputs** — met, free from `correct()`.
6. **Regeneration without losing history** — met, free from `regenerate()`.
7. **Configurable/maintainable** — met; see §2's table-driven design.
8. **Tenant isolation/authorization** — met; the router's `_known_template` check runs before any DB access,
   and every endpoint reuses `_owned`/`_ended_owned_session` unchanged, identical to every other milestone.
9. **No duplication of existing extraction primitives** — met; a template never re-implements decision/
   action-item/risk extraction — it only ever produces "claims" or "commitments" entries scoped to its own
   named fields, using the same two generic validators every template shares.

## 5. Router

New endpoints under `/v1/sessions/{session_id}/templates/{template_name}` (generate/get/correct/regenerate/
versions/version-detail), plus `/v1/sessions/{session_id}/templates` (lists the six valid names). An unknown
`template_name` is rejected with `400 unknown_template` before any session/ownership lookup — a bad template
name is a client error, not a 404 (which is reserved for "this exists but you can't see it" / "nothing
generated yet", same convention every other endpoint already uses). `TemplateItemIn`/`TemplateContentIn` are
one generic Pydantic shape across all six templates (`owner`/`date` simply stay null for a claims-kind field);
the validator, not the input model, is what actually decides which fields may keep a non-null owner/date.

## 6. Tests

`tests/test_templates.py`, 32 tests: the 7 required categories (correct structure across all six templates,
parametrized; completeness; grounding; missing information; unsupported assumptions/hedging; corrections and
regeneration; prompt injection) plus the standard cross-cutting set (unknown-template-name rejection, listing,
generate/regenerate conflicts and not-found, coexistence of different templates and with other artifact
types, cross-user access, auth, session-still-live gating, empty transcript, generation-failure recovery,
malformed payloads, prompt/config characterization). Full backend suite: 737 passed, 4 skipped (up from 705
before this milestone; zero regressions). `PROMPT_VERSION`/`NOTES_PROMPT_VERSION`/`DECISIONS_PROMPT_VERSION`/
`ACTION_ITEMS_PROMPT_VERSION`/`RISKS_PROMPT_VERSION`/`OPEN_QUESTIONS_PROMPT_VERSION`/`ASK_PROMPT_VERSION`
(3/1/2/1/1/1/1) confirmed unchanged.

## 7. Frontend

`MeetingTemplateCard` — a single component for all six templates (a `<select>` picks the template; switching
templates reloads that template's own independent artifact). Renders each field generically: a "commitments"
field shows owner/date chips per entry, a "claims" field does not, driven entirely by the content's own
`field_kinds` map rather than a hardcoded per-template render path. `lib/api.ts`/`lib/types.ts` add one generic
set of client methods/types parameterized by `templateName`, not six. `tests/templates-api.test.ts`, 9 tests.
Full frontend suite: 111 passed (up from 102; zero regressions); `tsc --noEmit` clean.

## 8. Evaluation dataset and rubric

`milestone_8_eval_transcripts.json`, 13 cases: at least one per template (6), plus dedicated cases for every
required test category (missing information, unsupported assumption/hedging, injection, empty transcript,
grounding/irrelevant-citation, false-positive restraint, completeness-with-multiple-entries). Every case
round-tripped through the real `_validate_meeting_template` and confirmed to reproduce its reference exactly
(text, evidence seqs, owner/date, and uncertainties all checked field-by-field — not just a byte-equality diff
against the pre-validation reference shape, which differs from the validated-output shape by construction).
`milestone_8_templates_evaluation_rubric.md` adapts the Milestone 3 four-dimension rubric, with Precision
extended to also cover an entry landing in the wrong field for its template (a failure mode with no equivalent
in M1-M7, since no prior milestone had more than one plausible "home" for a given entry).

## 9. Harness

`run_phase2_eval.py` was deliberately **not** extended for this milestone, same judgment call as Milestone 7.
The harness's dispatch assumes one `_TYPE_CONFIG` entry (one prompt/schema/validator) per invocation; this
milestone's dataset spans six different composite types in one file (`template_name` varies per case), which
doesn't fit that assumption without either splitting the dataset into six near-empty files or special-casing
the harness's type resolution per-case. Either distorts the harness for every other (single-type) milestone
for this one's benefit. Running live evaluation for this milestone, when authorized, should either go through
a small dedicated script that dispatches per-case on `template_name`, or six separate per-template dataset
files reusing the harness unmodified — a decision deferred to whoever authorizes that live run, not made here.

## 10. Explicitly out of scope

- No cross-template linking (e.g. a sales_call's `next_steps` entry does not reference a decision register
  entry even if they describe the same commitment) — each template's output is self-contained, matching the
  spec's own framing of templates as presentation/organization, not new cross-artifact relationships.
- No live model evaluation — requires separate explicit authorization.
