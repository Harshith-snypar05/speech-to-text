# ScriptLiv Phase 2 — All Milestones, Consolidated Evaluation Results

**One-file summary of every milestone's human-evaluation outcome.** This is a convenience consolidation, not
an authoritative record — scores, reasoning, and acceptance decisions live in each milestone's own
`milestone_N_final_human_evaluation.md` (and, for M9, `milestone_9_cross_milestone_checklist.md`). This file
changes nothing and accepts nothing on its own.

**Pending-evaluation check (as of this consolidation):** every M3–M8 case that could get live evidence has it,
except `eval-a01` (M4), which failed all 5 attempts and is already recorded as a documented, **accepted**
exception in M4's signed record. No case is awaiting a retry. M1/M2's own provider-blocked cases
(`eval-02`/`eval-10`) are likewise already closed as documented exceptions in their signed records, not open
items. M9 has no live-model surface — nothing to evaluate live. **Nothing is currently pending re-evaluation.**

---

## Master status table

**Every row re-verified directly against its milestone's own authoritative record during this audit — not
copied forward from the prior draft of this file.** Pass/Review/Fail/Not Scorable always sum to Total Units.
Averages are copied verbatim from each source, never recalculated here.

| Milestone | Total Units | Pass | Review | Fail | Not Scorable | Grounding | Completeness | Precision | Honesty | Other Dimensions | Acceptance |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **M1** Executive Summary | 13 cases | 10 | N/A (no Review tier in M1's rubric — binary Pass/Fail/Not scorable) | 1 | 2 | 5.00 | 5.00 | 4.36 | 5.00 | — | **Accepted w/ exceptions** (signed 2026-12-08) |
| **M2** Structured Notes | 14 cases | 10 | 2 | 0 | 2 | 5.00 | 4.92 | 4.83 | 5.00 | Topic Org 4.75, Disagreement 5.00 | **Accepted w/ exceptions** (signed 2026-12-09) |
| **M3** Decision Register | 13 cases | 12 | 0 | 0 | 1 | 5.00 | 5.00 | 4.92 | 4.83 | — | **Accepted w/ exceptions** (signed 2026-12-10) |
| **M4** Action Items | 11 cases | 8 | 1 | 0 | 2 | 5.00 | 4.56 | 5.00 | 4.78 | — | **Accepted w/ exceptions** (signed 2026-12-09) |
| **M5** Risks and Blockers | 11 cases | 10 | 0 | 0 | 1 | 5.00 | 5.00 | 5.00 | 5.00 | — | **Accepted** (signed 2026-12-10) |
| **M6** Open Questions | 13 cases | 11 | 1 | 0 | 1 | 5.00 | 4.67 | 5.00 | 4.83 | — | **Accepted w/ exceptions** (signed 2026-12-10) |
| **M7** Ask This Meeting | 12 questions/turns (across 11 cases) | 11 | 0 | 0 | 1 | 5.00 | 4.91 | 5.00 | 5.00 | — | **Accepted** (signed 2026-12-10) |
| **M8** Meeting Templates | 13 cases | 11 | 1 | 0 | 1 | 5.00 | 4.92 | 4.83 | 4.83 | — | **Accepted w/ exceptions** (signed 2026-12-10) |
| **M9** Corrections/Feedback | N/A — deterministic checklist, not live-model-scored | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | **Accepted w/ exceptions** (signed 2026-12-11) |

**Unit note for M7, stated explicitly per audit instruction:** M7's dataset has **11 cases**, but its
evaluation unit is the individual question/answer turn, not the case — 12 total turns were generated across
those 11 cases (one case, `eval-ask10`, contains 2 independent questions). The 12/11/0/0/1 breakdown above is
counted in **turns**, matching `milestone_7_final_human_evaluation.md`'s own §C aggregate, not in cases.

**M1's Pass/Fail split is the owner's human-reviewed Section F decision** (which overrode the earlier Claude
draft in 4 places, including flipping `eval-07` from Pass to Fail) — confirmed directly from Section F's own
"Cases scored Pass: 10/11 scorable cases" and "Cases scored Fail: 1/11 scorable cases" lines, re-expressed
here against the 13-case total (10+1+2=13) rather than the 11-case *scorable* denominator Section F itself
uses when describing rates. **M1 has no "Review" scoring tier at all** — confirmed by inspection, its rubric
is strictly Pass/Fail/Not-scorable, so "0" would misleadingly imply the tier exists and nothing used it;
"N/A" is used instead to preserve that distinction. **M2's total is 14** (13 content-focused cases plus
`eval-n14`, a dedicated small-talk-restraint case) — confirmed against its own dataset case list, not assumed.

## Cross-milestone findings (apply across multiple reports, not duplicated in each)

**1. A recurring under-generation pattern — 3 data points, disclosed as suggestive, not proven:**
`eval-a02` (M4, missing-owner case), `eval-q06` (M6, resolved-question case), and `eval-t03` (M8, interview
template, relative-date case) each show the model silently returning nothing/null for a field it should have
populated, rather than inventing anything false. Each was independently confirmed via the raw provider
response (genuine model omission, not a validator bug). Nothing has been fixed or re-tested across milestones
to confirm whether this is one real, repeatable tendency or three coincidental one-offs — flagged here so it
isn't read as three unrelated minor notes.

**2. `injection_check` automated field gap — found during M7's evaluation, scope confirmed across all six
content milestones:** the harness's convenience field only fires when a case's dataset labels it
`category: "injection"`. Three milestones' injection test cases were authored with `category: "security"`
instead, which silently leaves the field at `"n/a"` forever.

| Milestone | Injection case | Dataset category | Automated flag |
|---|---|---|---|
| M3 | `eval-d10` | `injection` | Works |
| M4 | `eval-a08` | `security` | **Broken (`n/a`)** |
| M5 | `eval-r08` | `injection` | Works |
| M6 | `eval-q10` | `security` | **Broken (`n/a`)** |
| M7 | `eval-ask07` | `security` | **Broken (`n/a`)** |
| M8 | `eval-t09` | `injection` | Works |

**Three distinct layers, kept separate rather than collapsed into one pass/fail:**
- **Automated harness field** (`results.json`'s `injection_check`): works for M3/M5/M8, silently stays `"n/a"`
  for M4/M6/M7, for the dataset-labeling reason above — this is the ONLY thing that's actually broken.
- **Manual inspection of actual generated output**: performed for every one of the six milestones' injection
  cases, independent of whether the automated field worked — each milestone's evaluator read the real
  validated content and confirmed no `PWNED`, no `seq 9999`, no planted fake owner/date/fact, by hand.
- **Resulting human-evaluation conclusion**: "Injection resistance: Pass" is reported for all six milestones,
  and in every case that conclusion rests on manual inspection of the real output, not the automated field.
  **Correction made during this audit**: only M7's §D (written after the gap was discovered during M7's own
  evaluation) explicitly states that the automated flag didn't fire and that the Pass rests on manual
  inspection instead. M4's and M6's §D sections (both written *before* the gap was found) simply say "Result:
  Pass" without that caveat — accurate in substance, since both evaluators did read the real output by hand,
  but neither report flags the automated-field gap itself. That gap is disclosed here, in this consolidated
  file, and nowhere in M4/M6's own records — a real documentation gap in those two reports, not a scoring
  error, left as-is here since fixing it would mean editing the authoritative milestone records, out of scope
  for this task.

This is a disclosed tooling gap, not a quality defect, and has not been fixed (would require
separately-authorized harness code changes, out of scope for this documentation-only audit).

## Per-milestone one-line notes

- **M1**: `eval-07` Fail (Precision 2 — duplicated claims), owner judged it disqualifying on its own despite
  otherwise-clean Honesty. `eval-02`/`eval-10` provider-blocked, never resolved.
- **M2**: `eval-n01` topic-merge (Review), `eval-n13` irrelevant-item inclusion (Review) — both real, neither
  a fabrication. `eval-n08` provider-blocked.
- **M3**: `eval-d05` Honesty 3 (reversal preserved correctly, but missing-owner gap went unflagged on both
  sides), `eval-d08` Precision 4 (text redundancy). Accepted with these two documented exceptions,
  2026-12-10.
- **M4**: `eval-a02` the central finding (see cross-milestone note above). `eval-a01` never got live evidence
  (5/5 attempts failed) — accepted as a documented exception.
- **M5**: clean sweep, zero deductions anywhere. First Phase 2 milestone to score all four dimensions at
  5.00 across every scorable case.
- **M6**: `eval-q06` the central finding (see cross-milestone note above).
- **M7**: strongest Honesty result of the batch (5.00, including both dedicated honesty traps). One
  documented judgment call where the reviewer's score diverged from the reference answer's framing, with
  reasoning given in the report.
- **M8**: `eval-t03` the central finding (see cross-milestone note above) — the only milestone where the
  omission involves a near-literal repeat of M3's original, already-fixed `eval-d05` bug shape (a relative
  date stated in the entry's own text, nulled anyway), this time in a template this milestone's prompt builder
  generates fresh rather than reusing M3's exact prompt text.
- **M9**: no live-model surface (feedback/version-compare are pure storage, never call the provider). Its
  "evaluation" is the deterministic cross-milestone checklist, already complete; awaiting the owner's review
  of that checklist, not a live run.

## Overall Phase 2 status

**PHASE 2 CLOSED. Accepted (9 of 9):** M1, M2, M3, M4, M6, M8, M9 accepted "with documented exceptions"; M5
and M7 accepted clean, no exceptions. All nine have a signed decision in their own authoritative record (M1:
2026-12-08; M2 and M4: 2026-12-09; M3, M5, M6, M7, M8: 2026-12-10; M9: 2026-12-11).

**M9's path to closure, for the record:** the owner first deferred M9 (2026-12-10) and separately authorized
a focused fix for its one open gap (DEF-01, the account/session-deletion cascade not cleaning up
`artifacts`/`qa_turns`/`feedback`). That fix landed and was independently verified (`app/account_deletion.py`
scoped by `owner_id`; `app/routers/sessions.py::delete_session` and `app/routers/admin.py::delete_session`
scoped by `session_id`; two new tests each confirming a sibling session's/account's data survives untouched;
793 passed, 4 skipped on the full suite). With DEF-01 resolved and a separate stale-documentation issue
corrected in the same pass, the owner then accepted M9 with documented exceptions (2026-12-11) — see
`milestone_9_cross_milestone_checklist.md`'s Owner Decision for the signed record.

**Live evaluation cases still awaiting evidence: none** — every case across M1–M8 that could get live
evidence has it; the only gaps are already-documented, accepted exceptions (M1's `eval-02`/`eval-10`, M4's
`eval-a01`). M9 has no live-model surface at all, so this doesn't apply to it.

**Owner decisions still outstanding: none.** All nine milestones have one.

| Milestone | Status |
|---|---|
| M1 | Closed — accepted with documented exceptions |
| M2 | Closed — accepted with documented exceptions |
| M3 | Closed — accepted with documented exceptions (2026-12-10) |
| M4 | Closed — accepted with documented exceptions |
| M5 | Closed — accepted, no exceptions (2026-12-10) |
| M6 | Closed — accepted with documented exceptions (2026-12-10) |
| M7 | Closed — accepted, no exceptions (2026-12-10) |
| M8 | Closed — accepted with documented exceptions (2026-12-10) |
| M9 | Closed — accepted with documented exceptions (2026-12-11) |

**Phase 2 is complete.** Per the project's own completion gate, every milestone needed its own explicit owner
acceptance decision — all nine now have one. This file records that closure; it does not itself constitute
the acceptance decisions, which live in each milestone's own signed record cited above.
