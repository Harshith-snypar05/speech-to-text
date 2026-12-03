# Phase 0 — WER baseline study plan

Status: PLAN ONLY. Approved by owner to plan and prepare. Nothing run, nothing purchased. Draft (first committed in `0adae4f`).
Baseline code: `reliability-refactor` @ `a46c582`. Date 2026-12-03.

**Separation rule (owner, Block A).** The WER study is a **separate offline evaluation**. It must not share production or staging inference resources (no use of the live relay, workers, GPU, Atlas or AWS account that serve customers), must not buy datasets, and must not incur external spend without a new approval. It runs on a throw-away local environment with its own copy of the models. Reproducing the systems under test depends on the open items in `PHASE0_ASR_REPRODUCIBILITY.md` (`stream_worker.py` was located on 2026-12-03 outside the repository and is untracked, its identity against the staging version is unverified, and it does not serve `multitalker`; whisper.cpp is unpinned; model checksums are unrecorded): until those are resolved, the EOU + Nemotron arm cannot be reproduced from the repository alone and results for it would be unreproducible.

## 1. What exists today
- A small preliminary sample derived from Svarah (Indian-accented English) clips plus the JFK sample, used in the performance benchmark to match finals against a solo reference run. That compared engine output to itself under load; it is **not** a WER against human reference text and must stay labelled "preliminary, small sample".
- The Svarah corpus is not in the repo. Its licence terms for this use have not been checked by me.

## 2. Question the study answers
How accurate is the **customer-facing** ASR path(s) on English speech representative of V1 users, by accent, noise and speaking conditions, as measured against exact human reference transcripts?

## 3. Systems under test
Both paths, same audio, same scoring (ties to ADR-004):
1. Parakeet path (whisper.cpp Parakeet, `parakeet_relay` default).
2. EOU 120M streaming path, finals as shipped to users.
3. EOU + Nemotron refinement (stored line after refinement) if enabled for customers.
Score the transcript a user would actually see, not only the raw model. Record engine, model file, commit, relay settings per run.

## 4. Dataset requirements
- Exact human reference transcripts, verified by a second reviewer. No model-generated references.
- Audio rights: licence permits evaluation use; consent documented for any internally recorded audio. No customer audio (separate QA data from customer data, spec principle).
- Strata, each reported separately:
  - accent or region (at least the accents named in the launch audience; owner to supply the list)
  - noise (quiet room, office/cafe background, phone speaker, street)
  - speaking speed (slow, normal, fast)
  - domain vocabulary (names, numbers, technical terms in the V1 audience's meetings)
  - recording path (browser mic vs Android mic)
- Minimum size per stratum: to be set by the owner. I am not giving a number without a basis; the plan requires reporting the per-stratum duration and speaker count, and confidence intervals, so small cells are visible and not hidden.
- English only (D-02).

## 5. Collection options (no spend without approval)
| Option | Cost | Note |
|---|---|---|
| Existing licensed corpora already held by the owner (e.g. Svarah subset) | none | check licence |
| Open corpora with human transcripts | none | check licence and accent coverage |
| Internal volunteer recordings, scripted + free speech, with written consent | staff time | transcription effort is the real cost |
| Paid transcription or dataset purchase | external cost | **requires approval** |

## 6. Method
1. Normalisation rules written down before scoring (case, punctuation, numbers, contractions, filler words). Same rules for every system.
2. Replay audio through the real client path: paced chunks into the relay over WebSocket, as the benchmark harness does (`benchmarks/two_process/orchestrate.py` has a reusable replayer). Single speaker at a time so load does not affect accuracy; a separate load test covers concurrency.
3. WER = (S + D + I) / N per file, aggregated per stratum by summing edits and words, not by averaging per-file rates.
4. Report: dataset size (hours, speakers, utterances) per stratum; substitution/deletion/insertion split; examples; per-engine comparison; bootstrap confidence interval; known limitations.
5. Separate "missing final" counts (dropped speech) from WER; zero missing accepted finals is a correctness requirement (D-11).
6. Keep raw outputs and scoring scripts in the repo under a new folder; keep audio out of git.

## 7. Claims policy
- No product-wide accuracy claim from a stratum with insufficient data.
- Marketing language stays "English only"; no accuracy number is published until the study is reviewed and approved.

## 8. Not covered
Diarisation error and summary factuality: features are excluded from V1 (D-03), so no measurement now.

## 9. Open inputs needed from the owner
Target accent/region list; target noise conditions; who transcribes references; which corpora are already licensed; the streaming-path worker source (`stream_worker.py`) was **located on 2026-12-03 outside the repository, untracked**; whether it is the version staging ran is **unverified**, and it does not serve `multitalker`. Adding it to git needs separate approval; which ASR path the customer uses is undecided (ADR-004, N-06, N-07). See `PHASE0_ASR_REPRODUCIBILITY.md` §7.
