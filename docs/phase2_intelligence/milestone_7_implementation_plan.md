# ScriptLiv Phase 2, Milestone 7 — Ask This Meeting (Implementation Summary)

**Status: Implementation + deterministic tests + evaluation dataset/rubric complete. No live model call has
been made. Live evaluation requires separate explicit authorization, same as every other milestone.**

## 1. Scope

Spec (Phase 2 build scope, bullet 7): *"Ask this meeting: transcript-grounded Q&A; with timestamp citations;
say not found when unsupported."* Delivered as a new, append-only `qa_turns` collection plus two endpoints
(`POST`/`GET /v1/sessions/{id}/ask`) — deliberately NOT a new `_TYPE_CONFIG` artifact type.

## 2. Why this milestone does not use the Milestone 1-6 artifact/version architecture

Every prior milestone's output is "the one current answer for this session, replaceable by regenerate,
editable by correct" — a single evolving document with append-only version history (`start_generation`,
`regenerate`, `correct`, `_generate_version`, dispatched through `_TYPE_CONFIG`). A Q&A exchange is a
different shape entirely: every question is its own independent, timestamped fact ("the user asked X and was
told Y"), and a later question is never a replacement, correction, or regeneration of an earlier one.

Force-fitting Q&A onto the existing machinery would require one of two wrong models:
- **One artifact (one `qa_turns`-equivalent "version") per question** — defeats the unique
  `(session_id, type)` index `_TYPE_CONFIG`-based types rely on, and the whole point of versioning (there is
  nothing to roll back to; asking the same question again isn't "regenerating" the first answer).
- **Treating a new question as a "correction" of the previous turn** — semantically wrong; a follow-up
  question does not correct the prior answer, it's a new, independent exchange that may merely reference it
  for context.

So this milestone adds a parallel, simpler storage shape instead: one `qa_turns` document per question asked,
each independently timestamped and immutable once written. No `correct`/`regenerate` concept applies here —
there is nothing to correct (if an answer is unsatisfying, the user just asks a clarifying follow-up) and
nothing to regenerate (asking the same question again produces a new, independent turn). This is a deliberate
scope decision, not an oversight — see "Explicitly out of scope" below.

## 3. What was reused unchanged from Milestones 1-6

- `_evidence_supports_claim` / `_content_words` / `_share_stem` — the exact same lexical-overlap grounding
  check used by every milestone since 1, applied here to an answer's text against its cited lines.
- `_events_for(db, session_id)` — already scopes strictly to one session's own transcript; `ask_question` and
  `qa_history` both call it per-session, never aggregated, which is the structural reason cross-meeting
  leakage cannot happen (see Honesty/Security below).
- The router's `_owned`/`_ended_owned_session` auth pattern, byte-identical to every other endpoint in
  `routers/intelligence.py` — a user cannot ask about, or list history for, a session they don't own, and
  cannot ask about a session that hasn't ended yet (same "transcript must be final" rule Milestone 1-6's
  `generate` endpoints already enforce).
- `LLMNotConfigured`/`LLMGenerationError` handling, same try/except shape as `_generate_version` — a provider
  failure is recorded on the turn (`error` field), never raised as a 5xx to the caller.

## 4. What is genuinely new

- **`_validate_answer`** — the Honesty backstop for this milestone, direct analogue of `_validate_claim`: a
  cited `seq` survives only if it's real AND actually supports the answer text. Crucially, `answered` is
  **never trusted from the model's own claim** — it is forced back to `false` (and `answer` cleared to `""`)
  whenever grounding fails, regardless of what the model asserted. This is also the mechanism that makes
  prompt injection harmless by construction: a fabricated seq (e.g. the dataset's planted `9999`) simply isn't
  in the real transcript's `valid` lookup, so an injected "confident answer" is always left with zero evidence
  and gets downgraded to "not found" — there is no separate injection-detection step to bypass.
- **Conversational history as context, never as evidence.** `qa_history` returns a session's own turns,
  oldest-first; `_build_ask_user_content` includes up to the last 5 turns in the prompt explicitly labeled
  "CONTEXT ONLY... not transcript evidence," so a follow-up question ("what did they say about that?") can be
  resolved, but a prior turn's own answer can never become a citable source for a new one. This is enforced by
  construction (`_validate_answer` only ever looks at real transcript `events`, never at `history`), not by
  asking the model nicely.
- **`qa_turns.create_index([("session_id", ASC), ("created_at", ASC)])`** — added to `db.py`'s
  `ensure_indexes`, additive only, no change to any existing index.

## 5. Explicitly out of scope for this milestone (not fixed, not forgotten)

- **No correction/edit of a past answer.** If a user wants a different answer, they ask again; there is no
  "edit this turn" endpoint. Re-scope if product feedback says otherwise — not requested by the spec bullet.
- **No speaker attribution field.** `transcript_events` has no speaker/diarization field anywhere in
  ScriptLiv (confirmed by reading `_events_for`'s actual shape: `seq`, `text`, `created_at` only — same fact
  every milestone's dataset `_meta` already documents). "Who said X" is only ever answerable when the
  transcript's own words name someone (`eval-ask06`); this is a real product limitation, not something this
  milestone's validator can work around.
- **No semantic/embedding retrieval.** Every transcript line is sent to the model in full on every question
  (same as every other milestone's single-shot generation) — fine at normal meeting-transcript lengths, but
  this would need revisiting if transcripts grow very large. Not attempted here; no spec requirement forced
  the question.
- **`run_phase2_eval.py` was not extended for this type.** Its existing dispatch is shaped for "one transcript
  in, one extracted-list artifact out" (`_DATASET_FILES`, `_FLAT_LIST_FIELD`, a single `reference_summary` per
  case). Milestone 7's dataset shape is structurally different (one transcript, a LIST of independent
  question/answer pairs — see `milestone_7_eval_transcripts.json`'s `_meta.shape_note`), and forcing it through
  the existing harness would require special-casing that distorts the harness's current clean generality for
  every other type. A small, separate runner (or a harness extension that treats `qa_pairs` as its own case
  shape) is the right next step when live evaluation is authorized — not attempted here, and no live call was
  made either way.

## 6. Tests

`tests/test_ask.py` (21 tests, all passing): direct factual answers, multi-line synthesis, "not found" (both
model-declared and backstop-forced), fabricated-seq rejection, real-but-irrelevant-seq rejection, contradictory
information citing both sides, prompt injection (in the transcript AND in the question itself), history
listing/ordering, follow-up context-only wiring, cross-session history isolation, auth/tenant-isolation
(missing token, wrong owner for both `ask` and history), still-live-session rejection, empty transcript,
blank-question rejection, provider-failure recording, nonexistent-session 404.

Full backend suite: **705 passed, 4 skipped** (up from 684 before this milestone; 0 regressions). Full
frontend suite: `tsc --noEmit` clean; **102 passed** (up from 97; 0 regressions).

## 7. Evaluation dataset/rubric

`milestone_7_eval_transcripts.json` — 11 cases, 12 total question/answer pairs (one case has two independent
questions), covering all 9 required scenarios from the authorization plus cross-session authorization (noted
as backend-test-verified, not transcript-representable) and an empty-transcript infra case. Every reference
pair round-tripped through the real `_validate_answer` and confirmed to reproduce exactly (verified directly,
not assumed). `milestone_7_ask_evaluation_rubric.md` adapts Milestones 3-6's four-dimension structure to a
per-turn scoring unit instead of a per-case one, since one case can carry several independent answers.

## 8. Boundaries honored

No live LLM call. No commit/stage/push. `PROMPT_VERSION=3`, `NOTES_PROMPT_VERSION=1`,
`DECISIONS_PROMPT_VERSION=2`, `ACTION_ITEMS_PROMPT_VERSION=1`, `RISKS_PROMPT_VERSION=1`,
`OPEN_QUESTIONS_PROMPT_VERSION=1` all confirmed unchanged by direct read after this milestone's changes. No
Canary/Svarah, `asr_worker/`, `relays_phase7c/`, `docs/validation/`, or `scripts/` files touched.
