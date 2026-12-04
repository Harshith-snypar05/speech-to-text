# Phase 0 — WER baseline study plan

Status: PLAN ONLY. Approved by owner to plan and prepare. Nothing run, nothing purchased. Draft (first committed in `0adae4f`).
Baseline code: `reliability-refactor` @ `a46c582`. Date 2026-12-03.

**Separation rule (owner, Block A).** The WER study is a **separate offline evaluation**. It must not share production or staging inference resources (no use of the live relay, workers, GPU, Atlas or AWS account that serve customers), must not buy datasets, and must not incur external spend without a new approval. It runs on a throw-away local environment with its own copy of the models. Reproducing the systems under test depends on the open items in `PHASE0_ASR_REPRODUCIBILITY.md` (`stream_worker.py` was located on 2026-12-03 outside the repository and is untracked, its identity against the staging version is unverified, and it does not serve `multitalker`; whisper.cpp was unpinned in CI until the pin at `13e5801`; the Parakeet v2 checksum is recorded in the docs only, with its source unknown, and other model checkpoints are unpinned): until those are resolved, the EOU + Nemotron comparison arm cannot be reproduced from the repository alone and results for it would be unreproducible, and the V1 arms (Parakeet v2, and Parakeet v2 + Canary) are only partly reproducible (`PHASE0_ASR_REPRODUCIBILITY.md` §8).

## 1. What exists today
- A small preliminary sample derived from Svarah (Indian-accented English) clips plus the JFK sample, used in the performance benchmark to match finals against a solo reference run. That compared engine output to itself under load; it is **not** a WER against human reference text and must stay labelled "preliminary, small sample".
- The Svarah corpus is not in the repo (it was read from `C:\data\svarah`, outside the repo). **Licence (corrected 2026-12-04):** the existing dataset audit, `benchmarks/dataset_audit/DATASET_COMPATIBILITY_REPORT.md` (section 1, "Licence"; section 8, handling rules), records the licence as **CC BY 4.0** ("card confirmed after login") and says to cite AI4Bharat Svarah (Javed et al., Interspeech 2023) in any published result. That is a recorded licence, not a legal clearance. Not verified by me and not claimed here: whether the dataset card or the gated-access terms accepted at login add conditions or limits, whether the speaker consent behind the corpus covers a commercial product, and whether product use (as opposed to offline evaluation) is permitted. The earlier line "licence terms have not been checked" is replaced by this, but the open part stays open: the owner or legal reviewer should read the current card and the gated-access terms before any use beyond internal offline evaluation. This plan relies on Svarah only for internal offline evaluation, with attribution.

## 2. Question the study answers
How accurate is the **customer-facing** ASR path(s) on English speech representative of V1 users, by accent, noise and speaking conditions, as measured against exact human reference transcripts?

## 3. Systems under test
**Update 2026-12-04 (D-17).** The owner selected the V1 customer-facing architecture: Parakeet TDT v2 (primary) plus Canary Qwen 2.5B (refinement). This section is the plan as first drafted, with the arm list below revised to match D-17. Nothing is run or approved by this edit, and the plan's separation rule and approvals are unchanged. The pair has not been integrated or tested here: the runbook's 2026-11-17 test of the pair used a stand-in live engine, not real Parakeet, and no tracked document launches the combination (N-07, `PHASE0_ASR_REPRODUCIBILITY.md` §8). The existing benchmark numbers are for Parakeet **v3** and cannot stand in for v2. The runbook has Canary alone at 6.8% WER on 60 Svarah clips and Parakeet unscored on the same clips, so the gain from refinement is unmeasured.

Evaluation matrix, same audio, same scoring (ties to ADR-004 and D-17):
1. **Baseline arm: Parakeet TDT v2 alone** (whisper.cpp Parakeet, `parakeet_relay` default, no refiner). It isolates what the first pass does without refinement.
2. **Primary V1 customer-facing arm: Parakeet TDT v2 + Canary Qwen 2.5B refinement.** Scored as the final transcript a user would see after refinement. This is the arm the V1 accuracy and latency conclusions are drawn from. The difference between arms 2 and 1, on the same clips, is the measured effect of refinement.
3. *Optional historical/comparison arm:* EOU 120M streaming path, finals as shipped to users. Not the V1 target.
4. *Optional historical/comparison arm:* EOU 120M + Nemotron refinement (stored line after refinement). Not the V1 target; only the history of the earlier customer-path candidate (D-09, N-06). Arms 3 and 4 depend on the untracked `stream_worker.py` (§9), whose staging identity is unverified. Running any arm is a compute run and needs separate owner approval; none is approved.
Score the transcript a user would actually see, not only the raw model. Record engine, model file (including the v2 checksum), model revision of the refiner, commit, relay settings per run. Arms 1 and 2 are only comparable if both run on the same model v2 file; v3 results must not be mixed in.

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
| Existing licensed corpora already held by the owner (e.g. Svarah subset) | none | Svarah: CC BY 4.0 recorded in `benchmarks/dataset_audit/DATASET_COMPATIBILITY_REPORT.md`; additional card or gated-access conditions unverified (§1). Other corpora: check licence |
| Open corpora with human transcripts | none | check licence and accent coverage |
| Internal volunteer recordings, scripted + free speech, with written consent | staff time | transcription effort is the real cost |
| Paid transcription or dataset purchase | external cost | **requires approval** |

## 6. Method
1. Normalisation rules written down before scoring (case, punctuation, numbers, contractions, filler words). Same rules for every system.
2. Replay audio through the real client path: paced chunks into the relay over WebSocket, as the benchmark harness does (`benchmarks/two_process/orchestrate.py` has a reusable replayer). Single speaker at a time so load does not affect accuracy; a separate load test covers concurrency. Run every arm of the matrix in section 3 (baseline Parakeet v2, then the V1 pair Parakeet v2 + Canary) on the same fixed clip manifest and references, with the relay configured per arm (refiner off for the baseline, on for the pair). Which relay and worker launch configuration reproduces the pair is not yet documented (N-07), so this step cannot be executed until it is.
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
Target accent/region list; target noise conditions; who transcribes references; which corpora are already licensed (Svarah: CC BY 4.0 recorded in the dataset audit, other conditions unverified, §1); confirmation that the V1 matrix is baseline Parakeet v2 plus the primary arm Parakeet v2 + Canary (§3), and whether the optional EOU and EOU + Nemotron comparison arms are wanted at all; the streaming-path worker source (`stream_worker.py`) was **located on 2026-12-03 outside the repository, untracked**; whether it is the version staging ran is **unverified**, and it does not serve `multitalker`. Adding it to git needs separate approval; the owner selected the V1 ASR architecture on 2026-12-04 (D-17: Parakeet v2 plus Canary; ADR-004, N-06, N-07 keep the readiness gaps open). See `PHASE0_ASR_REPRODUCIBILITY.md` §7.
