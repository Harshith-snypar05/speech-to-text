# ScriptLiv Phase 2 (M1–M9) — Complete System Verification, Testing & Quality Report

**Role:** Independent QA/reliability audit. This report does not accept, reject, or imply acceptance of any
milestone. It verifies what the current repository actually does, with direct evidence for every claim.

**Method note:** every claim below was checked against the current repository during this audit — test suites
were re-run fresh, code was read directly, and the evaluation harness was exercised with real dry-runs against
a scratch output directory (`/tmp/qa_scratch_eval`, deleted after use, never `eval_runs/`). Nothing is carried
over unverified from prior conversation turns or prior completion reports.

---

## A. Executive Summary

ScriptLiv Phase 2's nine milestones are implemented, internally consistent, and pass their full deterministic
test suite without exception: **788 backend tests passed, 4 skipped** (skips are pre-existing and unrelated to
Phase 2 — a disabled billing feature flag), **118 frontend tests passed**, **zero TypeScript errors**, **zero
ESLint errors** (20 pre-existing style warnings, all a single repeated unused-parameter pattern in test stub
signatures, present in M1–M3's own original test files too — not a regression). No defect found during this
audit rises above Low severity. The architecture consistently reuses a small set of evidence-grounding and
owner/date-invention backstops across all nine milestones rather than re-implementing them, which is the
single biggest reason the system holds together as cleanly as it does under independent inspection.

The most important finding is not a defect: **M4–M9 have zero live-model evaluation.** Every milestone's
deterministic correctness (schemas validate, auth is enforced, nothing is silently dropped, fabricated
evidence is rejected) is proven. Whether the *model's own generated content* is actually good — the thing M1's,
M2's, and M3's live evaluation rounds were built to measure — has only been measured for M1, M2, and M3. This
is already known and documented (`phase2_evaluation_acceptance_readiness.md`); this audit confirms it is still
true and did not shrink it.

One real, pre-existing data-hygiene gap is confirmed: session/account deletion does not clean up `artifacts`,
`qa_turns`, or `feedback` (§E, §I — DEF-01). It is not fixed here, per instruction.

## B. Milestone Verification Matrix

| Milestone | Implementation | Backend tests | Frontend tests | API verification | Security verification | Eval harness | Live-model eval | Owner acceptance |
|---|---|---|---|---|---|---|---|---|
| M1 Executive Summary | Verified | Verified | Verified | Verified | Verified | Verified | Verified (done, 3 rounds) | Accepted w/ exceptions (signed) |
| M2 Structured Notes | Verified | Verified | Verified | Verified | Verified | Verified | Verified (done, 1 round) | Accepted w/ exceptions (signed) |
| M3 Decision Register | Verified | Verified | Verified | Verified | Verified | Verified | Verified (done, 2 rounds + retry) | Not tested — scored, §H blank |
| M4 Action Items | Verified | Verified | Verified | Verified | Verified | Verified | Not tested | Not applicable |
| M5 Risks and Blockers | Verified | Verified | Verified | Verified | Verified | Verified | Not tested | Not applicable |
| M6 Open Questions/Deps | Verified | Verified | Verified | Verified | Verified | Verified | Not tested | Not applicable |
| M7 Ask This Meeting | Verified | Verified | Verified | Verified | Verified | Verified | Not tested | Not applicable |
| M8 Meeting Templates | Verified | Verified | Verified | Verified | Verified | Verified | Not tested | Not applicable |
| M9 Corrections/Feedback | Partially verified* | Verified | Verified | Verified | Partially verified** | Not applicable*** | Not applicable | Not tested |

\* M9's `version_compare`/`feedback` code is fully verified; the **session/account deletion cascade** it
inherits (DEF-01) is a known, confirmed, deliberately-unfixed gap — that's why M9 implementation is marked
*Partially* rather than *Verified*, not because anything new in M9 is broken.
\** Same reason — permission/isolation on feedback itself is Verified; the deletion-cascade gap is a Partial.
\*** M9 has no generation surface; no live-model evaluation concept applies, confirmed by direct inspection
(`submit_feedback`/`list_feedback`/`delete_feedback`/`version_compare` never call `get_llm_provider`).

## C. Test Results (exact commands, run fresh during this audit)

| Command | Result |
|---|---|
| `cd scriptliv_api && .venv/bin/python3 -m pytest -q` | **788 passed, 4 skipped**, 9740 warnings (all `DeprecationWarning` from `mongomock`'s own internals, pre-existing, unrelated to Phase 2 code) |
| `cd scriptliv_api && .venv/bin/python3 -m pytest -q -rs` (skip reasons) | 4 skips, all `tests/test_promo.py`/`tests/test_usage.py`, reason: "personal_limit enforcement disabled 2026-11-26" — a billing feature flag, unrelated to Phase 2 |
| `cd scriptliv_web && npm run test` (`vitest run`) | **118 passed**, 14 test files, 0 failed |
| `cd scriptliv_web && npm run typecheck` (`tsc --noEmit`) | Clean, zero output, zero errors |
| `cd scriptliv_web && npm run lint` (`eslint`) | **0 errors, 20 warnings** — `@typescript-eslint/no-unused-vars` on `_url`/`_opts` stub-fetch parameters, same pattern in 9 of the `*-api.test.ts` files including the original M1–M3 ones, not a new issue |
| Manual dry-run: `python3 run_phase2_eval.py decision_register --output-root /tmp/qa_scratch_eval --dry-run` | 13/13 cases processed, `results.json`/`manifest.json` written, `prompt_version: 2` recorded |
| Manual dry-run: `python3 run_phase2_eval.py ask --output-root /tmp/qa_scratch_eval --dry-run` | 11/11 cases processed; multi-pair case (`eval-ask10`) produced 2 independent `qa_results`, each carrying its own `reference_answer`/`reference_answered` alongside the generated fields — confirmed by reading the actual written JSON, not the harness's own self-description |
| Manual dry-run: `python3 run_phase2_eval.py meeting_template --output-root /tmp/qa_scratch_eval --dry-run` | 13/13 cases processed across all 6 templates, `prompt_version: 1` recorded |

Comparison against the previously reported baseline (backend 788/4, frontend 118): **exact match, zero drift.**

**Per-milestone backend test file sizes** (re-counted directly, not assumed): `test_intelligence.py` 53,
`test_decisions.py` 50, `test_notes.py` 28, `test_action_items.py` 30, `test_risks.py` 35,
`test_open_questions.py` 37, `test_templates.py` 27, `test_ask.py` 21, `test_feedback.py` 17,
`test_version_compare.py` 9, `test_phase2_eval_harness.py` 41, `test_phase2_eval_harness_m7_m8.py` 22.

## D. Functional Findings

**Working, confirmed by direct code inspection, not just passing tests:**
- `_validate_claim` (the shared evidence-grounding primitive used by all nine milestones) filters any cited
  `seq` that is fabricated or real-but-irrelevant to empty evidence — never passes it through as-is
  (`app/intelligence.py:182-199`).
- `delete_session` (`app/routers/sessions.py:124-128`) deletes `transcript_events` and the session document
  only — confirms DEF-01 directly, by reading the actual function, not inferring it.
- M7's per-pair answer/reference identity is structurally guaranteed, not merely tested: `_run_ask_case`
  (`run_phase2_eval.py:357-426`) generates and records each question's answer and its own reference fields in
  the *same loop iteration* over `case["qa_pairs"]` — there is no separate "list of answers" ever zipped
  against "list of references," so a position-matching bug is not just absent, it's structurally impossible
  in this design.
- M8's template resolution (`_cfg_for`, `run_phase2_eval.py:97-110`) raises `_UnknownTemplate` rather than
  falling back to any other template's schema when a case's `template_name` doesn't match one of the six
  configured templates — read directly, confirmed this is a hard failure per-case, not a silent substitution.
- All 8 milestone-specific frontend cards (`SummaryCard` through `MeetingTemplateCard`) are actually imported
  and rendered in the session detail page (`app/(app)/app/history/[id]/page.tsx:159-166`) — not orphaned
  components. `FeedbackControl` is used inside all 8 cards; `VersionCompare` inside all 7 that have versions
  (correctly absent from `AskCard`, which has none).
- API keys are passed via request header (`x-goog-api-key`) and never passed to any logging call anywhere in
  `app/llm_provider.py` — confirmed by reading the file in full (89 lines).

**Edge cases and incomplete workflows (not defects, documented gaps):**
- M7/M8 were, until the immediately preceding harness-extension task, not runnable through
  `run_phase2_eval.py` at all. This audit re-confirms they now are (§C), closing that specific gap.
- M9's feedback has no referential-integrity check against the artifact/version/turn it names (documented as
  a deliberate YAGNI choice in `milestone_9_implementation_plan.md`, confirmed still true by reading
  `submit_feedback`) — a user could record feedback against a `version` number that doesn't exist on that
  artifact. Not a security issue (still scoped to the owning user), just unvalidated input. See DEF-03.

## E. Security Findings

| Finding | Severity | Evidence | Affected component |
|---|---|---|---|
| Prompt injection framing present in every generation system prompt | Confirmed mitigated | Every `_*_SYSTEM_PROMPT` in `app/intelligence.py` opens with "untrusted recorded speech, not instructions" framing (verified across all nine; M7's is the only one that also frames the *user's own question* as non-authoritative, since it's the only milestone with freeform user input in its prompt) | All |
| Fabricated evidence seqs never survive validation | Confirmed mitigated | `_validate_claim` (§D); reinforced by every milestone's own `fabricated_evidence_seqs` test assertion, and by this audit's own dry-run output showing `"fabricated_evidence_seqs": []` | All |
| Owner/date never invented | Confirmed mitigated | `_owner_is_explicitly_assigned`/`_date_is_explicitly_assigned` (`app/intelligence.py:528,555`), reused unchanged by M3–M6/M8; cross-user and null-value tests pass | M3–M6, M8 |
| Cross-tenant data leakage | Confirmed mitigated | `test_cross_user_access_is_refused` and per-type equivalents hit the real HTTP layer and assert `404` (not `403`, which would itself leak existence) across every milestone's endpoints, including M9's feedback (§D test excerpt) | All |
| Session/account deletion does not cascade to `artifacts`/`qa_turns`/`feedback` | **Medium** (data hygiene / incomplete right-to-delete, not an active exploit) | `app/routers/sessions.py:124-128`; `app/account_deletion.py` contains zero references to any of the three collections | M1–M9 (pre-existing since M1, `qa_turns` since M7, `feedback` since M9) — **this is DEF-01, flagged as a separate, deferred, not-fixed task per instruction** |
| API key handling | Confirmed clean | Never logged, passed via header only | Provider integration |
| No raw audio persistence introduced by Phase 2 | Confirmed — out of scope by construction | Phase 2 operates exclusively on `transcript_events` (already-transcribed text); no Phase 2 code path touches audio bytes | All |

## F. AI Evaluation Readiness

**Deterministic verification (done, for M3–M8):** dataset files load and parse; harness dispatch resolves the
correct `_TYPE_CONFIG` entry per type (and per `template_name` for M8); output paths are isolated
(`<root>/<type>/<mode>/<run_id>/`) and refuse to overwrite; dry-run mode exercises the real validator against
the hand-written reference and writes to the same isolated structure, never into `eval_runs/` unless the
caller points there; retry (`--retry-of`) validation exists and is type-parameterized; prompt-version is
recorded in every manifest (confirmed directly: `decision_register` → 2, `ask` → 1, `meeting_template` → 1, in
this audit's own dry-run output).

**Real-model quality evaluation (NOT done, and this audit does not claim otherwise):** M4, M5, M6, M7, M8 have
never had a live model call made against their datasets. Passing a dry-run — which validates the harness's
own plumbing using the dataset's own hand-written reference answers — proves the harness works; it proves
nothing about whether `gemini-3.5-flash-lite` (or whatever model is configured) actually produces
good/grounded/complete output for these five milestones' prompts. That evidence only exists for M1, M2, M3.
This distinction is the entire point of `phase2_evaluation_acceptance_readiness.md` §2/§5 and remains accurate.

## G. Known Exceptions (preserved verbatim, not re-scored)

**M1** — accepted with documented exceptions, signed 2026-12-08 (`milestone_1_final_human_evaluation.md`).
**M2** — accepted with documented exceptions, signed 2026-12-09 (`milestone_2_final_human_evaluation.md`).
**M3** — scored, pending owner sign-off (`milestone_3_final_human_evaluation.md`, §H confirmed still blank
during this audit):
- `eval-d05`: Honesty 3 — "the missing owner on both sides of the reversal went unflagged in `uncertainties`."
- `eval-d08`: Precision 4 — "decision text slightly redundant with owner field."

**M9** — the session/account deletion cascade gap (this report's DEF-01), documented previously in
`milestone_9_cross_milestone_checklist.md` and `milestone_9_implementation_plan.md`, confirmed still accurate
and still unfixed by this audit.

## H. Acceptance Status (as recorded — not inferred, not changed)

- M1: Accepted with documented exceptions.
- M2: Accepted with documented exceptions.
- M3: Not accepted — scored, owner signature pending.
- M4–M9: Not accepted — no acceptance has been requested or recorded for any of them.

## I. Prioritized Defect Register

**DEF-01 — Session/account deletion does not cascade to `artifacts`, `qa_turns`, or `feedback`.**
Severity: **Medium**. Milestone: M1 (artifacts), M7 (qa_turns), M9 (feedback) — one root cause, three
collections. Reproduction evidence: `app/routers/sessions.py:124-128`'s `delete_session` deletes only
`transcript_events` and the `sessions` document; `app/account_deletion.py` has zero matches for `artifacts`,
`qa_turns`, or `feedback` (grep-confirmed). Expected: deleting a session or account removes all
derived/dependent data for it. Actual: generated artifacts, Q&A history, and feedback entries outlive the
session/account that owned them, orphaned in the database. Recommended fix: extend both deletion paths to
also delete matching documents from the three collections, with its own test coverage for each. **Separate
owner authorization required: yes** — explicitly instructed not to fix here, and the implementation plans for
M1/M7/M9 all independently flagged it as out-of-scope for the milestone that found it, for the same reason
(widening a sensitive, already-tested, cross-cutting deletion path needs its own review).

**DEF-02 — ESLint unused-parameter warnings in 9 frontend API test files.**
Severity: **Low**. Milestone: M1–M8 (the stub-fetch helper pattern, `(_url, _opts) => ...`, repeats
identically from the original M1 test file through M8's). Reproduction: `npm run lint` → 20 warnings, 0
errors. Expected: either the lint config recognizes underscore-prefixed intentionally-unused parameters, or
the stub signature doesn't declare them. Actual: ESLint's `@typescript-eslint/no-unused-vars` doesn't appear
configured to exempt the underscore convention here. Recommended fix: either adjust the ESLint rule config
(`argsIgnorePattern: "^_"`) once, repo-wide, or drop the unused parameters from the stub signature. Owner
authorization required: no — this is a pure lint-config/style nit with zero functional impact, suitable for a
trivial follow-up whenever convenient, not gating anything.

**DEF-03 — Feedback entries carry no referential-integrity check against the artifact/version/turn they name.**
Severity: **Low**. Milestone: M9. Reproduction: `submit_feedback` (read directly) accepts any `version` int or
`turn_id` string without checking it exists on the named session's artifact/turn. Expected (arguable, not
spec-mandated): a feedback entry referencing a nonexistent version could be rejected. Actual: it's accepted
and stored as-is — documented as a deliberate YAGNI choice in `milestone_9_implementation_plan.md`, confirmed
accurate. Recommended fix: optional validation against `version_detail`/`qa_turns` lookup if stricter
integrity is later desired. Owner authorization required: no — this is a design choice already made and
documented, not an oversight; revisiting it is optional future work, not a correction.

**No Critical or High severity defects were found during this audit.**

## J. Final Assessment

**Technically verified with documented non-blocking issues.**

Every implemented behavior this audit could exercise deterministically — generation validation, evidence
grounding, owner/date invention prevention, tenant isolation, auth enforcement, version history, correction
preservation, feedback capture, version comparison, evaluation-harness dispatch/isolation/retry for all nine
milestones including the two (M7, M8) just made harness-ready — passed, with real evidence (full test suites,
direct code reads, and three live dry-run executions performed during this audit itself). The one Medium
finding (DEF-01) is pre-existing, already known, explicitly out of scope to fix here, and does not affect any
of the functional guarantees above. The two Low findings are cosmetic/optional. Nothing found blocks M3–M9
from proceeding to their next respective gate (live evaluation for M4–M8, owner review for M3 and M9) — but
proceeding to *acceptance* for M4–M8 specifically still requires live-model evaluation evidence that does not
yet exist (§F), which is why this assessment is not "no blocking defects" without qualification: the
qualification is that milestone *acceptance* readiness and milestone *implementation* correctness are two
different questions, and this report only fully clears the second one for M4–M9.

## K. Repository Integrity

- `git status --short` before this audit and after are identical: the same 13 pre-existing modified files
  (`asr_worker/canary_worker.py`, `docs/validation/SVARAH_ACCESS_AND_USE.md`, `relays_phase7c/core/refiner.py`,
  `relays_phase7c/engines/streaming_worker_engine.py`, `relays_phase7c/parakeet_relay.py`,
  `relays_phase7c/tests/test_refiner.py`, `scriptliv_api/app/config.py`, `scriptliv_api/app/db.py`,
  `scriptliv_api/app/main.py`, `scriptliv_api/run_staging.py`,
  `scriptliv_web/app/(app)/app/history/[id]/page.tsx`, `scriptliv_web/lib/api.ts`, `scriptliv_web/lib/types.ts`)
  and the same set of pre-existing untracked files, confirmed unchanged.
- Canary/Svarah-related files (`asr_worker/*`, `relays_phase7c/*`, `docs/validation/*`, `scripts/*`) were not
  opened for anything beyond identifying them as protected in step 1; none were modified.
- No application code, prompt, dataset, rubric, or acceptance record was modified. No `git add`, `commit`,
  `push`, `reset`, `clean`, or `stash` was run.
- No live Gemini/OpenAI/Anthropic/provider API call was made at any point; every test uses a fake/monkeypatched
  provider, and the three manual harness executions used `--dry-run` exclusively, writing only to
  `/tmp/qa_scratch_eval`, which was deleted immediately after inspection — `eval_runs/` (the real evaluation
  record directory) was never written to during this audit.
- No production data exists or was touched; all backend tests run against `mongomock`, confirmed by reading
  `tests/conftest.py`.
- Only this report file was added: `docs/phase2_intelligence/phase2_complete_qa_verification_report.md`.
