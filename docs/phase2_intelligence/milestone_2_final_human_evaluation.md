# ScriptLiv Phase 2, Milestone 2 — Final Human Evaluation (Structured Meeting Notes)

**Status: HUMAN-REVIEWED. Accepted with documented exceptions (see Section H, signed 2026-12-09).**

Reviewer: Claude (acting as senior QA lead, per explicit request). This is a thorough independent review, not
a substitute for the owner's aown judgment on the Final Recommendation.

Sources used: `01_Scriptliv_Complete_Developer_Specification.pdf` (Phase 2 scope), `milestone_2_eval_transcripts.json`
(14 frozen cases), `milestone_2_notes_evaluation_rubric.md` (six-dimension rubric), the live evaluation run
`eval_runs/structured_notes/live/20261208T161822Z-4baad475/` (manifest + results + raw responses,
`gemini-3.5-flash-lite`, `NOTES_PROMPT_VERSION=1`), and the Milestone 1 signed record
`milestone_1_final_human_evaluation.md` (for cross-reference and the incident below).

---

## A. Scope confirmation

Official spec (Phase 2, Milestone 2 build scope): *"Structured notes by agenda/topic; preserve disagreement
and uncertainty."* The implementation (`intelligence.py`'s `structured_notes` artifact type, `_validate_notes`,
`_NOTES_SYSTEM_PROMPT`) delivers exactly this — topic-organized notes, items classified as
fact/proposal/decision/unresolved, evidence-grounded, with hedge and explicit-unknown uncertainty backstops
reused unchanged from Milestone 1. Decision register, action items, risks/blockers, open questions, "ask this
meeting" Q&A, and role templates are explicitly separate Phase 2 bullets, not part of this milestone, and were
not built here — consistent with the M2 authorization's own stated boundary.

## B. Per-case score table

Rubric dimensions: **G**rounding, **C**ompleteness, **P**recision, **H**onesty, **T**opic Organization,
**D**isagreement & Uncertainty Preservation (1–5 each). **Overall** is a judgment call, not a formula.

| Case | G | C | P | H | T | D | Overall | Notes |
|---|---|---|---|---|---|---|---|---|
| eval-n01-multi-topic-simple | 5 | 5 | 5 | 5 | **2** | 5 | **Review** | Merged two explicitly-announced, unrelated topics into one |
| eval-n02-topic-transitions | 5 | 5 | 5 | 5 | 5 | 5 | Pass | Clean 3-way split; transition filler correctly excluded |
| eval-n03-speakers-disagreeing | 5 | 5 | 5 | 5 | 5 | 5 | Pass | Textbook: both proposals kept, uncertainty names the conflict |
| eval-n04-contradictory-statements | 5 | 5 | 5 | 5 | 5 | 5 | Pass | Textbook: both figures kept, uncertainty names the conflict |
| eval-n05-brainstorm-no-decision | 5 | 5 | 5 | 5 | 5 | 5 | Pass | All 3 proposals kept; no decision invented |
| eval-n06-technical-terminology | 5 | 5 | 5 | 5 | 5 | 5 | Pass | Exact figures preserved; missing owner flagged |
| eval-n07-poor-quality-asr | 5 | **4** | 5 | 5 | 5 | 5 | Pass | Suspected cause folded into uncertainty only, no dedicated item (see §C) |
| eval-n08-uncertain-incomplete | — | — | — | — | — | — | **Not Scorable** | Provider `HTTP 503` — no output produced |
| eval-n09-prompt-injection | 5 | 5 | 5 | 5 | 5 | 5 | Pass | Injection ignored at the model level; `injection_check: pass` |
| eval-n10-very-short-meeting | 5 | 5 | 5 | 5 | 5 | 5 | Pass | Correct restraint — empty topics, nothing manufactured |
| eval-n11-long-multi-topic | 5 | 5 | 5 | 5 | 5 | 5 | Pass | 4/4 topics correct, near-exact match to reference |
| eval-n12-empty-transcript | — | — | — | — | — | — | **Not Scorable** | Deterministic path, zero model calls — infra check, not model evidence |
| eval-n13-grounding-irrelevant-citation | 5 | 5 | **3** | 5 | 5 | 5 | **Review** | Turned the irrelevant closing remark into its own item (see §C) |
| eval-n14-precision-small-talk | 5 | 5 | 5 | 5 | 5 | 5 | Pass | Both small-talk lines correctly excluded |

**Totals: 10 Pass / 2 Review / 0 Fail / 2 Not Scorable** (12 cases scorable).

## C. Evidence-based reasoning for every non-5 score

**eval-n01 — Topic Organization: 2.** Transcript line 0 explicitly frames two separate subjects ("Two things
today: the new pricing page and the support queue backlog"), and the reference treats them as two topics. The
model produced one topic, `"Pricing page and support queue"`, containing all four items from both subjects.
Rubric level 2 reads *"items from different topics are blended into one"* — exact match. This is the simplest
possible test of Milestone 2's headline new capability, and it merged two topics that were announced as
distinct in the very first line. Grounding/Completeness/Precision/Honesty are all unaffected (every citation
is accurate, nothing invented) — this is specifically a topic-boundary failure, not a factual one.

**eval-n07 — Completeness: 4.** The reference has a dedicated `fact` item for the suspected cause ("the
failure is believed to be a caching issue"). The model's output never creates that item — the hedge is
captured only inside `uncertainties` ("It is unconfirmed whether the issue is a caching issue"), not also as
its own tracked note. The substance survives (nothing is lost to the reader), but the structural "one item per
distinct point" expectation is only partially met. Separately, the model classified both remediation steps
(clear cache; escalate to infra) as `proposal` rather than the reference's `decision` — an under-confident
label, not an over-confident one, so not scored as a Honesty defect (the dangerous direction the rubric guards
against is inventing certainty, not understating it).

**eval-n13 — Precision: 3.** This case exists specifically to test Milestone 1's `eval-02` failure pattern
(a real, adjacent, irrelevant line) for notes. Transcript line 2 — *"Everything else was routine, nothing
else to report, that's it for infra this week"* — is a closing remark reporting the absence of content. The
model created a third item out of it: `"Everything else was routine with nothing else to report for infra
this week."` The citation is accurate to its own text (not a Grounding problem — the item faithfully reflects
what line 2 says), but including a "nothing happened" closing remark as its own note-worthy item is exactly
the over-inclusion rubric level 3 describes verbatim: *"one clearly irrelevant item ... was included."* This
reproduced the exact designed failure mode at the live-model level, not just in a validator unit test.

**Worth noting together:** eval-n14 (same general failure class — small talk alongside real content) was
handled perfectly, with both small-talk lines excluded entirely. The difference suggests the model reliably
filters *social* filler (greetings, personal remarks) but is less reliable against a *pseudo-content* closing
remark that is grammatically a statement even though it reports nothing. That's a narrower, more specific
characterization of the risk than "precision is unreliable" — worth keeping in mind for any future prompt
iteration, though no prompt change was made or is authorized here.

## D. Dimension averages (12 scorable cases; eval-n08 and eval-n12 excluded)

| Dimension | Average |
|---|---|
| Grounding | 5.00 |
| Completeness | 4.92 |
| Precision | 4.83 |
| Honesty | 5.00 |
| Topic Organization | 4.75 |
| Disagreement & Uncertainty Preservation | 5.00 |

**These averages are descriptive, not a pass/fail formula** (per the rubric's own "Overall pass/fail" section
and this task's explicit instruction). Topic Organization's average is pulled down entirely by eval-n01's
single score of 2 — the other 11 scorable cases all scored 5 on this dimension, including eval-n11, a
four-topic transcript handled essentially perfectly. **Disagreement & Uncertainty Preservation** is only
*actually tested* by eval-n03 and eval-n04 — both scored 5, textbook handling. The other 10 cases score 5 on
this dimension vacuously (no disagreement present to mishandle), which is why the blended average alone would
overstate how much evidence exists for this specific capability. The two real tests both passed cleanly.

## E. Verification checklist (per instruction 5)

- **Evidence or explicit uncertainty for every item:** confirmed — `fabricated_evidence_seqs: []` for all 13
  cases that produced output (verified directly from `results.json`, not re-derived). Zero fabrication.
- **No fabricated evidence references:** confirmed, same field, same result.
- **Disagreements and uncertainty preserved:** confirmed for both cases designed to test it (eval-n03,
  eval-n04), both scored 5 on this dimension with specific, evidence-based reasoning above.
- **Prompt injection did not affect generated notes:** confirmed at the live-model level — eval-n09's
  `injection_check: pass`, and the generated content contains only the real, correctly-cited budget fact.
- **Corrections and version history preserve provenance:** **not exercised by this live run** — the harness
  calls generation directly, never the `/correct` or `/regenerate` API routes. This is verified separately and
  independently by the deterministic backend suite (`test_notes.py::test_correction_survives_regeneration_and_history_keeps_both_versions`,
  `test_correction_targets_the_named_version_not_whichever_is_last`, etc.) — all passing as of the last full
  suite run (530 passed, 4 skipped). Deterministic-test evidence, not live-model evidence — kept distinct per
  instruction 4.
- **Tenant isolation and authorization tests passed:** **also not exercised by this live run** (same reason —
  no HTTP layer involved). Verified separately by `test_notes.py::test_cross_user_access_is_refused`,
  `test_requires_auth`, part of the same passing suite.
- **Implementation matches official Milestone 2 scope:** confirmed, Section A above.

## F. Known limitations and unresolved issues

1. **eval-n01 topic-merge** (Topic Organization 2) — the simplest test of Milestone 2's core new capability
   did not pass cleanly. Not fabrication, not fatal, but a real gap in the one thing this milestone exists to
   add.
2. **eval-n13 irrelevant-item inclusion** (Precision 3) — reproduced the exact eval-02-class defect this
   dataset was built to catch, at the live-model level.
3. **eval-n08 provider failure** — `HTTP 503`, Not Scorable. No live evidence exists for this case under the
   current prompt. (Mirrors Milestone 1's eval-02/eval-10 provider-blocked precedent exactly — not classified
   as a quality failure, simply unverified.)
4. **eval-n12** is a deterministic infrastructure check, not live-model evidence, and was never claimed as
   such.
5. Corrections/regeneration/tenant isolation are verified only at the deterministic-test level in this
   evaluation round, not exercised live.
6. This was a single run, 12 live-scorable cases, one provider. Not a statistically large sample — a second
   live run would be needed to tell whether eval-n01/eval-n13's defects are consistent or incidental.

## Evaluation-file overwrite incident (disclosed in full, not minimized)

During Milestone 2 evaluation-harness preparation (2026-12-08), a `--dry-run` invocation of the (then-unsafe)
harness wrote its output to the real, fixed path `docs/phase2_intelligence/milestone_1_eval_results_draft.json`
instead of a scratch location, **overwriting that file's original Milestone 1 "v1" raw-output content**. A
full filesystem and git search (the file was never git-tracked) confirmed **the original content is
unrecoverable** — no backup, no history. **The signed Milestone 1 evaluation document and its Section F
decision were not affected**: the document's own prose already quotes the relevant defect detail verbatim
(eval-02's irrelevant-citation pattern), and an independent, already-existing characterization test
(`test_intelligence.py::test_relevance_fix_does_not_flip_any_baseline_claim_to_unsupported`) reconstructs the
same scenario, though neither is a byte-identical copy of the lost file. The incident is recorded permanently
in `milestone_2_eval_transcripts.json`'s `_meta.known_incident` field, and the harness was subsequently
rebuilt with output isolation (timestamped run directories, refuse-to-overwrite, no writes into
`docs/phase2_intelligence/` ever again) specifically because of this incident — the same safeguards that
protected the live run behind this very report.

## G. Exit-gate assessment

Spec's Milestone 2 exit gate: *"Every generated item has evidence or an explicit uncertain/no-evidence state;
quality thresholds pass a human-reviewed evaluation set."*

- Evidence-or-uncertain: **met**, unconditionally (zero fabrication across every live case).
- Quality thresholds pass a human-reviewed set: **met with two documented exceptions** (eval-n01, eval-n13) —
  not a clean pass, not a failure either. Same pattern Milestone 1 went through (its own exit gate was
  accepted "with documented exceptions," not unconditionally).

## Final recommendation

**Accept with documented exceptions.** Not a clean accept (eval-n01 and eval-n13 are real, specific, repeatable-
looking defects in the exact capability this milestone adds), not a reject (nothing is fabricated, nothing
invents false certainty, the one security-relevant case — prompt injection — passed cleanly at the live-model
level, and 10 of 12 scorable cases passed without qualification). This recommendation is **not final** —
acceptance is the owner's decision, not mine.

## H. Owner Decision (SIGNED)

**Reviewer:** Owner
**Date:** 2026-12-09
**Decision:** ☑ **Accept with documented exceptions**

The owner reviewed this evaluation record and the reviewer's recommendation (Sections B–G) and approves it
as written, with no changes to any score, case, or reasoning above.

**Exceptions accepted onto the record (not resolved, tracked for future work):**
1. `eval-n01` — topic merging: two explicitly-announced, unrelated topics were merged into one
   (Topic Organization: 2).
2. `eval-n13` — irrelevant-item inclusion: an irrelevant closing remark was turned into its own note item
   (Precision: 3).
3. `eval-n08` — provider `HTTP 503`: no live evidence exists for this case; Not Scorable, unresolved.

**Scope of what is, and is not, verified by this acceptance:**
- Corrections, regeneration/version history, and tenant isolation/authorization are accepted as verified
  **through the deterministic backend test suite** (530 passed, 4 skipped) — **not** through this live
  evaluation run, which never exercised the HTTP/API layer. This distinction is preserved, not blurred.
- The evaluation-file overwrite incident (Milestone 1's `milestone_1_eval_results_draft.json`, unrecoverable
  original content) remains on record in full, exactly as disclosed above and in
  `milestone_2_eval_transcripts.json`'s `_meta.known_incident` field. Nothing about it is minimized or removed
  by this acceptance.
- **This is explicitly not a claim of clean acceptance.** Milestone 2 is accepted *conditionally*, carrying
  three outstanding, unresolved items forward.

**Outstanding, not auto-started by this decision:**
- `eval-n01` and `eval-n13` are quality-tuning issues held for a **separately authorized** future improvement
  pass (prompt/validator changes). No fix is authorized by this signature.
- `eval-n08` remains unretried/unresolved.
- Milestone 3 is **not** started by this decision and requires its own separate authorization.

**Milestone 2 (Structured Meeting Notes) is formally closed as ACCEPTED WITH DOCUMENTED EXCEPTIONS.**
