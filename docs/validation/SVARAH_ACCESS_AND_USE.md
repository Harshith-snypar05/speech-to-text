# Svarah: access conditions and intended use for ScriptLiv validation

Status: **not yet authorized for download or processing.** Recorded 2026-12-04.

## Established

- Dataset: AI4Bharat Svarah, Hugging Face `ai4bharat/Svarah` (local README ref `ebbf7777fe771490696a3f7b007097606fa8c924`),
  test split only, 6,656 clips, 9.61 h, 117 speakers, 19 native languages, 17 states in the local metadata. Read and
  spontaneous speech. Audio plus a text transcript for every clip (no empty references).
- License: CC BY 4.0. Required: attribution, and an indication of any modification.
  Suggested attribution: "Svarah: An Indic Accented English Speech Dataset, AI4Bharat, 2023. Licensed under CC BY 4.0."
  Citation: Javed et al., Interspeech 2023.
- Local copy: `C:\data\svarah` (3 parquet files, 1.1 GB, README). Only the metadata and text columns have been read so far
  (this session, for the inspection). No audio has been decoded, processed or uploaded.

## Unresolved (owner action)

- **Gated access.** The Hugging Face page requires accepting access conditions and sharing contact information, and an
  access token to load it. The wording of those conditions is visible only to a signed-in user and has **not been read or
  accepted by anyone on this project's behalf**. It is a condition separate from CC BY 4.0 and may add restrictions
  beyond it. The owner should read it on Hugging Face and record the result here before the dataset is used.
- It is not confirmed that the local copy was obtained under accepted terms, or that those terms permit running it through
  ScriptLiv's models.
- Speaker consent coverage is not stated in the sources reviewed.

## Fit for the validation

- Good for: clean-speech Indian-English accent WER baseline, per native-language subgroup.
- Not covering: fan, traffic, keyboard or cafe noise; microphone or phone capture conditions; live-stream behaviour.
  Noise and device conditions need separately consented recordings and controlled mixing.
- Limits: no speaker-ID column (no speaker-disjoint split); some subgroups have only 138-300 clips, so per-accent
  confidence intervals will be wide; reference text needs a normalisation rule (numerals, case) agreed before scoring.

## Conditions before any use

1. Owner reads and records the Hugging Face access conditions (or declines).
2. Owner authorizes use of the local copy; no clip leaves this machine, no clip is uploaded to any service.
3. Attribution and a note of any modification (resampling, trimming, text normalisation) accompany every reported result.
