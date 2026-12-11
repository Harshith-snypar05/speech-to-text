# ScriptLiv Phase 2 — Evaluation & Acceptance Readiness Report

**This is a read-only inventory, not an acceptance decision.** No milestone is accepted by this document. M1/M2
remain accepted with documented exceptions exactly as previously signed; M3 remains scored-but-pending; M4–M9
remain implementation-and-deterministic-test complete with no live evaluation and no owner review yet. Nothing
below changes any of that.

Every claim in this report was checked directly against the repository (constants read from source, test
counts re-run, harness dispatch tables read, file listings confirmed) during preparation, not reproduced from
memory of prior conversation turns.

---

## 1. Milestone status matrix

| Milestone | Implementation | Deterministic tests | Eval dataset | Rubric / checklist | Live evaluation | Owner acceptance |
|---|---|---|---|---|---|---|
| M1 Executive Summary | Done | Done | `milestone_1_eval_transcripts.json` | `human_evaluation_rubric.md` | Done (3 rounds, v1–v3) | **Accepted with documented exceptions** (`milestone_1_final_human_evaluation.md`, signed 2026-12-08) |
| M2 Structured Notes | Done | Done | `milestone_2_eval_transcripts.json` | `milestone_2_notes_evaluation_rubric.md` | Done (1 live run) | **Accepted with documented exceptions** (`milestone_2_final_human_evaluation.md`, signed 2026-12-09) |
| M3 Decision Register | Done | Done | `milestone_3_eval_transcripts.json` | `milestone_3_decisions_evaluation_rubric.md` | Done (2 live runs + 1 targeted retry) | **Scored, pending** (`milestone_3_final_human_evaluation.md` §H blank) |
| M4 Action Items | Done | Done (30 tests) | `milestone_4_eval_transcripts.json` | `milestone_4_action_items_evaluation_rubric.md` | **Not run** | **Not requested** |
| M5 Risks and Blockers | Done | Done (35 tests) | `milestone_5_eval_transcripts.json` | `milestone_5_risks_evaluation_rubric.md` | **Not run** | **Not requested** |
| M6 Open Questions/Dependencies | Done | Done (37 tests) | `milestone_6_eval_transcripts.json` | `milestone_6_open_questions_evaluation_rubric.md` | **Not run** | **Not requested** |
| M7 Ask This Meeting | Done | Done (21 tests) | `milestone_7_eval_transcripts.json` (list-of-Q&A-pairs shape, not list-extraction shape) | `milestone_7_ask_evaluation_rubric.md` | **Not run** — harness not extended (see §2) | **Not requested** |
| M8 Meeting Templates | Done | Done (27 tests) | `milestone_8_eval_transcripts.json` (13 cases, one per template minimum) | `milestone_8_templates_evaluation_rubric.md` | **Not run** — harness not extended (see §2) | **Not requested** |
| M9 Corrections/Feedback | Done | Done (17 + 9 = 26 tests) | N/A — deterministic, not transcript-graded | `milestone_9_cross_milestone_checklist.md` (deterministic checklist, not a 1–5 rubric, by design — see §4) | N/A — no generation surface | **Not requested** |

Backend regression: **766 passed, 4 skipped**. Frontend regression: **118 passed**. Both confirmed by a fresh
run during this audit, not carried over from a prior report.

## 2. Evaluation prerequisites — verified per milestone (M3–M8)

Checked directly against `run_phase2_eval.py` and `app/intelligence.py`:

| Check | M3 | M4 | M5 | M6 | M7 | M8 |
|---|---|---|---|---|---|---|
| Dataset exists and is complete | Yes | Yes | Yes | Yes | Yes (different shape) | Yes |
| Rubric exists | Yes | Yes | Yes | Yes | Yes | Yes |
| Prompt version recorded | `DECISIONS_PROMPT_VERSION=2` | `ACTION_ITEMS_PROMPT_VERSION=1` | `RISKS_PROMPT_VERSION=1` | `OPEN_QUESTIONS_PROMPT_VERSION=1` | `ASK_PROMPT_VERSION=1` | `MEETING_TEMPLATE_PROMPT_VERSION=1` |
| Harness (`run_phase2_eval.py`) supports the type | Yes — in `_DATASET_FILES` | Yes | Yes | Yes | **No** | **No** |
| Output paths isolated (`<root>/<type>/<mode>/<run_id>/`, refuse-to-overwrite) | Yes (generic, type-parameterized — applies to any type the harness dispatches, confirmed by reading `_run_dir`/`_prepare_run_dir`) | Yes | Yes | Yes | N/A — harness doesn't dispatch this type yet | N/A — harness doesn't dispatch this type yet |

**M3–M6 are harness-ready today** — `run_phase2_eval.py <type>` would work for any of them without further
code changes, exactly like the M3 live runs already on record.

**M7 and M8 are not harness-ready.** Both were a deliberate scope decision by the implementing agents (recorded
in `milestone_7_implementation_plan.md` and `milestone_8_implementation_plan.md`): the harness's `_DATASET_FILES`
+ `_FLAT_LIST_FIELD` dispatch assumes one reference artifact per transcript case. M7's dataset is a list of
independent (question, answer) pairs per transcript — a different shape. M8's dataset spans six distinct
template structures under one type key. Forcing either into the existing dispatch without redesigning it would
have distorted the harness for every other type. This is a real, named prerequisite gap, not an oversight.

## 3. M9 — deterministic checklist and test coverage (not a live-eval case)

M9 has no generation surface — `submit_feedback`, `list_feedback`, `delete_feedback`, and `version_compare` are
pure storage/retrieval, never call `get_llm_provider`, confirmed by direct inspection recorded in
`milestone_9_implementation_plan.md`. Its "evaluation" is therefore the deterministic checklist
(`milestone_9_cross_milestone_checklist.md`), not a transcript-scored rubric — that document itself explains why
a 1–5 quality score would not mean anything for tenant isolation or version-compare correctness.

Checklist coverage, verified by re-reading the document and cross-checking named tests exist:
- Correction preservation, regeneration safety, version history, provenance integrity, tenant isolation,
  permission enforcement, prompt injection: each maps to specific existing tests across `test_intelligence.py`
  and the per-type test files, plus new `test_version_compare.py` assertions for the version-comparison gap
  this milestone filled.
- Feedback capture: all 20 tests in `test_feedback.py` (counted directly: 17 top-level + parametrized cases),
  covering all 4 categories, both identity shapes (versioned artifact vs. `ask` turn), owner-only delete,
  cross-user refusal, malformed-ID handling.
- Regression across M1–M8: the full 766-test suite run itself, plus a direct re-read of all 8 prompt-version
  constants confirming none drifted.

No gap in this checklist's own coverage was found during this audit.

## 4. Missing items, known limitations, and documented exceptions

**Carried forward from already-accepted/scored milestones (unchanged, not re-opened):**
- M1: documented exceptions per its signed record (unchanged).
- M2: documented exceptions per its signed record (unchanged).
- M3: eval-d05 Honesty 3 (owner-gap under-reporting on a reversal), eval-d08 Precision 4 (text redundancy) —
  both already recorded in `milestone_3_final_human_evaluation.md`, still pending owner sign-off.

**New, specific to M4–M9's current state:**
1. **No live-model evaluation exists for M4–M8.** Implementation and deterministic tests are complete; actual
   generated-content quality (grounding/completeness/precision/honesty against real model output) has not been
   measured for any of these five milestones. This is the largest single gap before any of them can reach an
   owner-acceptance decision — M1–M3's own acceptance records show live evaluation is what that decision was
   actually based on, not test-suite results alone.
2. **M7 and M8 harness gap** (§2) — must be closed (a small, scoped harness extension, or a separate small
   script per the implementation-plan docs' own suggestion) before either can run a live evaluation at all.
3. **Account-deletion/session-delete cascade gap** (flagged explicitly in `milestone_9_cross_milestone_checklist.md`
   §"Gaps found" and `milestone_9_implementation_plan.md` §2): neither account deletion nor single-session
   delete currently cleans up `artifacts`, `qa_turns`, or `feedback`. Pre-existing since M1 (`artifacts`) and M7
   (`qa_turns`) respectively — `feedback` merely inherits the same gap, M9 did not introduce it. **Flagged here
   as a separately gated security/data-hygiene task, not fixed and not in scope for this report** — it touches
   two sensitive, already-tested, cross-cutting deletion paths and needs its own authorization and test review
   before any change is made.
4. No live-model evaluation or system-level checklist run has been performed for M9 beyond the deterministic
   suite already described — there is nothing further to run for M9 specifically (no generation surface), so
   this is not a gap, just a boundary worth stating plainly.

## 5. Recommended evaluation execution order (M3–M9)

Ordering rationale: finish what's already in flight, close harness gaps before they block anything, keep each
milestone's own gate independent so a delay on one never blocks another.

1. **M3 — owner sign-off.** Already scored, zero further evaluation work needed. The only remaining step for
   M3 is the owner reviewing `milestone_3_final_human_evaluation.md` and completing its §H. Cheapest, fastest
   item on this list and already blocking nothing else.
2. **M4 — live evaluation.** Harness-ready today. Next most mature implementation (immediately followed M3,
   most directly reuses M3's own validated owner/date machinery).
3. **M5 — live evaluation.** Harness-ready today. Reuses M3/M4's grounding machinery for impact/mitigation.
4. **M6 — live evaluation.** Harness-ready today. Central honesty test (never-invented-answer) is the newest
   backstop pattern among M4–M6, worth live-checking soon after implementation while the design is fresh.
5. **Close the M7/M8 harness gap.** A scoped decision (extend `run_phase2_eval.py`'s dispatch to handle a
   list-of-pairs dataset shape for M7, and a per-template-name dispatch for M8 — or two small standalone
   scripts, per each milestone's own implementation-plan suggestion) needs to happen before either can run live.
   This is implementation work, not evaluation work — flagging it here as the one prerequisite step that must
   happen *between* M6 and M7/M8 in this ordering, not evaluation itself.
6. **M7 — live evaluation**, once the gap above is closed.
7. **M8 — live evaluation**, once the gap above is closed. Six templates means six times the live-call volume
   of a single-type milestone for the same case count — worth sequencing last among the content milestones so
   any provider-availability issues (the transient `HTTP 503`s M3 hit twice) are triaged against a known-good
   harness rather than a newly-changed one.
8. **M9 — no live evaluation applicable.** Its deterministic checklist is already complete and already
   evidenced by the full test suite; the only thing M9 is waiting on is **owner review of the checklist itself**
   (does the owner agree deterministic coverage is sufficient, with the deletion-cascade gap called out as a
   separate task) — this can happen in parallel with any of the above, since it depends on nothing above.

Each step above produces evidence for its own milestone only — passing M4's live eval does not imply anything
about M5–M9, and a delay on M7/M8's harness gap does not block M4–M6 or M9 from proceeding independently.

## 6. Separate owner-acceptance gates

Per the governing spec's Final Phase 2 Completion Gate (item 9: "every milestone has an explicit owner
acceptance decision") and this project's established convention (M1/M2's own signed §F/§H sections), each of
the following is its **own** gate, decided independently, in no required order relative to each other except
where §5 above creates a real dependency (M7/M8 on the harness gap):

- **M1** — gate closed: accepted with documented exceptions, signed 2026-12-08.
- **M2** — gate closed: accepted with documented exceptions, signed 2026-12-09.
- **M3** — gate open: scored, awaiting owner signature on `milestone_3_final_human_evaluation.md` §H.
- **M4** — gate not yet reached: needs live evaluation (§5 step 2) before a scoring document can exist to sign.
- **M5** — gate not yet reached: needs live evaluation (§5 step 3).
- **M6** — gate not yet reached: needs live evaluation (§5 step 4).
- **M7** — gate not yet reached: needs harness gap closed, then live evaluation (§5 steps 5–6).
- **M8** — gate not yet reached: needs harness gap closed, then live evaluation (§5 steps 5, 7).
- **M9** — gate not yet reached: needs owner review of the deterministic checklist (no live evaluation
  applicable); the deletion-cascade gap is explicitly **a separate, not-yet-scheduled security/data-hygiene
  task**, independent of M9's own acceptance decision — M9's checklist already documents the gap as known and
  deliberately deferred, which is itself a defensible basis for accepting M9 *with that documented exception*,
  exactly as M1 and M2 were each accepted with their own documented exceptions. That is the owner's call, not
  asserted here.

**No milestone's acceptance is implied, inferred, or defaulted by this report.** Phase 2 as a whole is not
claimed complete anywhere above — per the completion gate's own item 9, that requires all nine individual
acceptance decisions, and only three exist today.

## 7. Confirmation: no implementation or working-tree changes were made

Verified at the time of writing this report:
- `git status --porcelain` shows the identical set of 13 pre-existing modified files (none touched: `asr_worker/canary_worker.py`,
  `docs/validation/SVARAH_ACCESS_AND_USE.md`, `relays_phase7c/core/refiner.py`,
  `relays_phase7c/engines/streaming_worker_engine.py`, `relays_phase7c/parakeet_relay.py`,
  `relays_phase7c/tests/test_refiner.py`, `scriptliv_api/app/config.py`, `scriptliv_api/app/db.py`,
  `scriptliv_api/app/main.py`, `scriptliv_api/run_staging.py`, `scriptliv_web/app/(app)/app/history/[id]/page.tsx`,
  `scriptliv_web/lib/api.ts`, `scriptliv_web/lib/types.ts`) — all protected/unrelated/Canary-Svarah-adjacent
  working-tree state is exactly as it was before this report was prepared.
- No file under `scriptliv_api/app/`, `scriptliv_api/tests/`, `scriptliv_web/components/`, `scriptliv_web/tests/`,
  or any `docs/phase2_intelligence/*rubric*.md` / `*eval_transcripts.json` was created, edited, or deleted
  during this audit — only this one new report file was added.
- `milestone_1_final_human_evaluation.md`, `milestone_2_final_human_evaluation.md`, and
  `milestone_3_final_human_evaluation.md` were read, not written, during this audit — their signed/pending
  status lines are unchanged.
- The backend/frontend test runs performed to verify counts (766 passed/4 skipped; 118 passed) are read-only
  verification runs against the existing code and a mocked database — they execute no live Gemini/LLM call and
  make no network request to any provider.
- No `git add`, `git commit`, `git push`, or deploy command was run.
