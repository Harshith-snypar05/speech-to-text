  # Canary refinement: pipeline trace, root cause, and design — 2026-12-09

  Inspection and design only, per owner instruction. No source files modified, no audio processed, no model run,
  nothing committed. All code references below are current-state reads; line numbers as of this inspection.

  ## 1. Current pipeline trace (file/line references)

  **Live path (unaffected by refinement):**

  - `relays_phase7c/core/speaker_session.py:178-193` — Parakeet's live final is constructed and sent to the client
    immediately via `send(final_message(text))`. Refinement is dispatched only *after* this, never blocking it.

  **Refinement dispatch:**

  - `relays_phase7c/parakeet_relay.py:215-222` — `refiner` is a module-level global, built only if
    `STT_REFINE_ENGINE` is set. Constructed with every default: `Refiner(_refine_engine, log_path=...)` — no
    Canary-specific `max_pending`, `concurrency`, or `timeout` override exists anywhere in the codebase.
  - `relays_phase7c/core/speaker_session.py:194-196` (and the equivalent at `core/streaming_session.py:93,126` for
    the other session mode) — immediately after the live final is sent: `refiner.submit(snapshot, text,
    make_refined_handler(store_seq, text))`. Fire-and-forget; the caller does not await it.

  **Refiner internals (`relays_phase7c/core/refiner.py`):**

  - Line 67: `Refiner(engine, max_pending=6, concurrency=1, timeout=20.0, ...)` — these are the *defaults in force*
    for Canary today.
  - Line 72: `self._sem = asyncio.Semaphore(concurrency)` — concurrency=1 means exactly one refine job in flight
    at a time, strictly serial.
  - Lines 81-83: a 7th simultaneously-pending job is dropped outright (`stats["dropped"]`), never queued
    indefinitely.
  - Line 110: `asyncio.wait_for(self._recognize(pcm), self.timeout)` — **20.0 second hard timeout per job**, not
    the 60s this inspection's pilot used.
  - Lines 91-104 (`_recognize`): opens a fresh connection to the worker (`canary_worker.py` in this
    configuration), streams the utterance's own audio to it, awaits one `final` response. This re-sends the
    *original audio*, not Parakeet's text — Canary never receives Parakeet's output as input.
  - Lines 37-59 (`refine_text`, the **only** acceptance gate in the whole pipeline): converts both original and
    candidate to a word-only comparison form via `_words()` (line 32-34: regex `[a-z0-9']+`, lowercased, fillers
    removed, numbers normalized through `to_digits()`) — **this strips all punctuation before comparing**. Accepts
    if either the word sequences are identical post-normalization, or (for 4+ word utterances) word count is
    within 25% and `difflib` similarity is ≥0.8. **Nothing in this function inspects, scores, or cares about
    punctuation.**
  - Line 113-115: only if `refine_text()` returns non-`None` is `on_refined` (→ `apply` →
    `transcript_store.update_event`, `core/transcript_store.py:123-134`) ever called. `update_event` itself does
    one conditional SQL `UPDATE` plus a staleness check — no quality gate of its own.

  **Worker (`asr_worker/canary_worker.py`):**

  - Line 85: the entire prompt sent to the model is
    `f"Transcribe the following: {m.audio_locator_tag}"` — no original text, no punctuation instruction, no
    correction framing of any kind.
  - Line 36, 83: `GPU_LOCK = threading.Lock()`, held for the full duration of every `_transcribe_array()` call —
    **the worker process itself serializes all generation, independent of the relay's own semaphore.**
  - Line 38: `_FILLER` regex strips disfluencies (`uh`, `um`, `hmm`, ...) from Canary's own output after
    generation — the one piece of explicit post-processing that exists, and it has nothing to do with punctuation.

  **Naming note, supporting context, not itself a bug**: `core/refiner.py`'s docstring, comments, and even its log
  field name (`"nemotron": refined`, line 132) all say **Nemotron**, not Canary. The generic `Refiner`/
  `refine_text()` gate and its thresholds (`MIN_SIMILARITY=0.8`, `MAX_LEN_DRIFT=0.25`, `timeout=20.0`) were written
  against a different reference model and never re-tuned when Canary was wired in via `StreamingWorkerEngine`. This
  doesn't itself explain the punctuation collapse, but it's relevant: nothing about today's gate or timeout was
  ever validated against Canary's actual behavior before this pilot.

  ## 2. Why Canary removes punctuation — evidence, not hypothesis

  Two independent, code-level facts, both sufficient on their own, together conclusive:

  1. **Canary is never asked to preserve or produce punctuation.** The prompt (`canary_worker.py:85`) is a bare
    "Transcribe the following" with zero formatting instruction, and Canary never sees Parakeet's text — it's a
    from-scratch independent re-transcription of the audio, not a text-correction task in any NLP sense. Whatever
    punctuation convention the model defaults to without being told otherwise is whatever it defaults to; nothing
    in this prompt requests commas, periods, or question marks.
  2. **Even if Canary occasionally produced good punctuation, the pipeline has no mechanism to require or reward
    it.** `refine_text()`'s only comparison (`_words()`) strips all punctuation before judging acceptance — a
    punctuation-stripped candidate and a punctuation-preserved candidate with the same words pass the gate
    identically.

  Pilot evidence is consistent with, not contradictory to, this: on the 26-clip fair comparison, accepted
  Canary outputs dropped punctuation F1 from 0.6667 (Parakeet's own raw output) to 0.0714, exactly what "model never
  instructed to punctuate, gate never checks punctuation" predicts.

  **What this inspection does NOT claim**: nothing here asserts anything about Canary-Qwen-2.5B's training data or
  model-internal tendencies — that would be speculation without access to its training corpus. The code-level facts
  above are sufficient on their own to explain the observed behavior; no model-internals hypothesis is needed or
  offered.

  ## 3. Refinement policy design

  Recommended prompt-level change (not implemented this turn): give Canary the original Parakeet text and an
  explicit correction task, instead of a blind re-transcription. Concretely, something in the shape of:

  > "Here is a rough transcript of the following audio: '{parakeet_text}'. Listen and produce a corrected version:
  > fix only clear misrecognitions, keep every word that is already correct, preserve names/acronyms/technical
  > terms exactly as spoken, and add standard punctuation and sentence boundaries. Do not add information that
  > isn't in the audio."

  This directly targets every row in the owner's requirements table: it supplies the "don't damage recognized
  words" constraint explicitly (currently entirely absent), asks for punctuation/sentence-boundary restoration
  (currently entirely absent), and asks for entity preservation (currently entirely absent) — all in the one place
  that currently provides none of them, the prompt.

  ## 4. Punctuation: Canary, a separate step, or hybrid — recommendation

  - **(a) Canary handles it via the re-prompt above.** Cheapest — no new component, reuses the pilot's existing
    WER/punctuation harness to test it directly. Risk: one black-box call now doing two different jobs (word
    correction and formatting) at once makes failures hard to attribute if it goes wrong again.
  - **(b) Fully separate punctuation-restoration step**, applied uniformly after word-level correction regardless
    of which text wins. Decouples the two quality dimensions cleanly, matches the project's own existing split
    metrics (`wer_score.py` / `punct_score.py` were built as two separate measures for exactly this reason). Cost:
    a new component/model to host and maintain.
  - **(c) Hybrid**: keep (a) as the first experiment since it's nearly free to try with infrastructure that already
    exists, but treat it as provisional — if the re-prompted Canary still doesn't recover punctuation quality
    (measured against the existing punct_score.py bar), fall back to (b) rather than keep tuning the same prompt
    indefinitely.

  **Recommendation: (c).** Test the cheap fix first because the evidence (item 2) suggests it has a real chance of
  working — the current failure is "never asked," not "asked and failed." But commit in advance to a concrete
  fallback and a measurable bar (section 7) rather than open-ended prompt iteration if it doesn't pan out.

  ## 5. Queue/concurrency analysis — why "just raise concurrency" doesn't work here

  The user's instruction was explicit: don't raise concurrency without examining memory/model safety. Here's that
  examination, with the specific code finding that settles it:

  **`canary_worker.py:36,83` — `GPU_LOCK` is a single process-wide lock held for every generation call.** Even if
  `Refiner`'s `concurrency` were raised from 1 to 2, the *worker itself* would still serialize both calls on this
  lock — two requests would sit blocked waiting for the same mutex inside the worker process. Raising the relay's
  semaphore alone buys zero real throughput; it only adds connection/resource overhead for no benefit. This is the
  concrete, code-grounded reason not to do the naive fix.

  **What the pilot's own numbers show about the real severity**: the pilot used a 60-second drain window to be
  generous for a first test. Production's actual configured timeout is 20 seconds (`core/refiner.py:67`'s default,
  never overridden for Canary). Since several pilot clips needed *up to the full 60s* to complete, **production
  today would show a worse completion rate than the pilot's already-concerning 26/50 — this pilot's numbers are a
  best case, not a worst case, for the currently-deployed configuration.**

  **Options that respect the GPU_LOCK finding, in order of cost:**

  1. **Measure actual output-length distribution first, then size `MAX_NEW_TOKENS`.** `canary_worker.py:35`
    currently sets it to 256 with no measurement behind that number. Owner correction incorporated: do not lower
    it blindly — pull the real per-utterance token-count distribution from this pilot's own transcripts (or the
    rerun in step 4) and set the cap to comfortably cover the observed max, not a guess. A cap set below genuine
    long-utterance need would silently truncate correct output, trading one failure mode for another.
  2. **Tune the timeout** to the *actually measured* latency distribution (pilot: mean 0.87s, p95 1.68s per
    *single* utterance) with a margin for queueing depth, rather than the inherited 20s Nemotron-era default.
    Accepting some drops under heavy load may simply be correct, by design (`core/refiner.py`'s own stated rule:
    "never delayed behind the live path") — the goal isn't zero drops, it's a *known, acceptable* drop rate.
  3. **A second model instance** (separate process, separate `GPU_LOCK`, separate port) is the only way to get
    genuine concurrency, but it roughly doubles GPU memory use (pilot measured ~5.2 GB for one Canary instance) —
    needs a fresh headroom check before committing to it, not an assumption. Reserve this for if (1)+(2) still
    don't reach the completion-rate target in section 7.

  **Recommendation**: do (1) and (2) first — cheap, no new resources, directly informed by data this pilot already
  collected. Only consider (3) if a re-test after (1)+(2) still falls short, and only after confirming real memory
  headroom on the target hardware at that time.

  ## 6. Fallback / failure-handling policy

  Mostly already correct by design; one real gap, now named explicitly:

  | Condition | Current behavior | Assessment |
  | --- | --- | --- |
  | Timeout before any response | `failed`, live text kept | Correct, already safe |
  | Empty/invalid Canary output | rejected by `refine_text`, live text kept | Correct, already safe |
  | Too many words changed / low similarity | rejected, live text kept | Correct, already safe |
  | Dropped due to queue depth | never attempted, live text kept | Correct, already safe |
  | **Refinement that strips/degrades punctuation while words pass** | **accepted and shown** | **The gap this pilot found — no check exists** |

  Needed addition: a punctuation-awareness check in `refine_text()` (or an equivalent guard before `on_refined` is
  called). Owner correction incorporated: this should not be a crude "reject if fewer punctuation marks than the
  original" count. Compare sentence-boundary placement and punctuation position between the two candidates, and
  when Canary's candidate cannot demonstrate a better-justified result, prefer Parakeet's existing punctuation over
  Canary's rather than rejecting the whole candidate outright — i.e. the guard can select which punctuation to keep
  on an otherwise-accepted word correction, not just binary accept/reject the full candidate. This is a small,
  targeted, independently testable addition — see section 8.

  Open question for the owner, not answered here: what should the client see while a job is queued or has just been
  dropped? Today: nothing, silently, until/unless an accepted refine arrives. That may be the right UX (quiet
  degrade) or may warrant a subtle "refining…" affordance — a product decision, not an engineering one.

  ## 7. Proposed acceptance criteria

  | Dimension | Proposed bar | Basis |
  | --- | --- | --- |
  | Word accuracy | Refined WER must not be worse than Parakeet-only WER | Owner-confirmed bar; pilot already showed 0.1075→0.1004 is achievable |
  | Punctuation | Refined punctuation F1 ≥ Parakeet-only's own F1 (0.6667 on the pilot's fair subset) — refinement must never be worse than doing nothing | Direct response to this pilot's central finding |
  | Readability / sentence boundaries | No automated metric yet exists; small human-reviewed sample, as already agreed earlier in this project | Matches the owner's own prior stated plan |
  | Completion rate | ≥90% of finals reach an explicit accept-or-reject decision within the configured timeout, under realistic single-speaker load | Pilot's current ~52% (at a *more generous* timeout than production) is far below this |
  | Latency (when accepted) | p95 end-to-end refine latency ≤ ~5s after the live final, so the in-place swap doesn't feel janky | Pilot's own successful-case p95 was 1.68s — already comfortably inside this; latency is not today's bottleneck, completion rate is |
  | Entity/meaning safety | Zero tolerance for fabricated content; specific test coverage for acronyms, numbers, proper nouns | Pilot showed both a win (spoken digits → correct digit string) and a regression ("Yono SBI" → "YonoSBI") on entity-adjacent text in the same run |

  ## 8. Minimal implementation plan

  Staged, cheapest-first, each step independently measurable against section 7 before moving to the next. None of
  this is implemented in this turn.

  1. **Re-prompt Canary** (`canary_worker.py:85`) to include Parakeet's text and the correction/preservation/
    punctuation instruction from section 3. Smallest change with the largest expected effect, directly targets
    the root cause in section 2.
  2. **Add a punctuation-aware guard to `refine_text()`** (`core/refiner.py`) closing the gap in section 6 — compare
    sentence-boundary/punctuation placement between candidate and live text, and when Canary's candidate can't
    justify a better result, keep Parakeet's punctuation on the accepted word correction rather than rejecting
    the whole candidate outright. Independently unit-testable with synthetic original/refined string pairs — no
    audio, no model, safe to write and run without touching the "no further audio processing" boundary whenever
    this step is authorized.
  3. **Size `MAX_NEW_TOKENS` from a measured output-length distribution, and tune `Refiner`'s `timeout`** for
    Canary specifically (not the inherited Nemotron defaults) — measure first (from this pilot's existing
    transcripts or the step-4 rerun), then set the cap with margin above the observed max, never a blind
    reduction. Timeout informed by the latency distribution this pilot already measured.
  4. **Re-run the same 50-clip pilot** (no new audio, same selection file) to measure steps 1-3 against the
    section 7 bars before deciding anything further.
  5. Only if step 4 still misses the completion-rate target: evaluate a second model instance, with a fresh
    memory-headroom check first (section 5, option 3).

  **Tests needed, buildable now without touching audio or models**: unit tests for the updated `refine_text()` gate
  (step 2) using synthetic original/refined string pairs — covering punctuation-preserved-and-correct (accept),
  punctuation-stripped-but-words-match (now reject), words-correct-with-added-punctuation-only (accept), and
  meaning-changed (reject, already covered by the existing similarity gate). These don't require the prompt change
  (step 1) to be done first and could be written independently.

  ## Owner decisions — recorded 2026-12-09

  1. **Canary refinement strategy: approved.** Re-prompt first (section 3/8 step 1); a separate punctuation-
    restoration step is the fallback only if the re-prompt doesn't clear the bar below.
  2. **Acceptance criteria, confirmed**: word accuracy must not regress vs. Parakeet-only; punctuation F1 must be
    at least Parakeet-only's own baseline; completion rate ≥90% of finals reach an explicit outcome; p95 latency
    ≤5s after the live final.
  3. **Second Canary instance: not approved.** Off the table until cheaper tuning (steps 1-3) is shown
    insufficient *with memory evidence* — no default into added GPU cost.
  4. Three implementation refinements folded into the plan above: give Canary both the audio and Parakeet's
    transcript (already reflected in section 3's prompt); the punctuation guard selects/preserves punctuation
    rather than a crude mark-count reject (section 6); `MAX_NEW_TOKENS` is sized from a measured output-length
    distribution, never blindly lowered (section 5/8 step 3).

  **Authorization status**: implementation of plan steps 1-3 (source changes + synthetic/unit tests only — no
  model loading, no audio processing, no Svarah rerun, no downloads, no deployment, no commits/pushes) has been
  recommended but, per the owner's own closing line, not yet explicitly granted. Waiting for a direct authorization
  statement before writing any source change.
