# Svarah: access conditions and intended use for ScriptLiv validation

Status: **authorized.** Owner confirmed in chat, 2026-12-09: personally reviewed and accepted the Hugging Face
gated access conditions on `ai4bharat/Svarah`. This resolves the earlier contradiction between this doc and
`benchmarks/dataset_audit/DATASET_COMPATIBILITY_REPORT.md` (that report's "access granted after login" was real;
this doc's "not yet authorized" was accurate as of 2026-12-04 and is now superseded).

Recorded 2026-12-04, superseded 2026-12-09.

## Established

- Dataset: AI4Bharat Svarah, Hugging Face `ai4bharat/Svarah` (local README ref `ebbf7777fe771490696a3f7b007097606fa8c924`),
  test split only, 6,656 clips, 9.61 h, 117 speakers, 19 native languages, 17 states in the local metadata. Read and
  spontaneous speech. Audio plus a text transcript for every clip (no empty references).
- License: CC BY 4.0. Required: attribution, and an indication of any modification.
  Suggested attribution: "Svarah: An Indic Accented English Speech Dataset, AI4Bharat, 2023. Licensed under CC BY 4.0."
  Citation: Javed et al., Interspeech 2023.
- Local copy: `C:\data\svarah` (3 parquet files, 1.1 GB, README). Only the metadata and text columns have been read so far
  (this session, for the inspection). No audio has been decoded, processed or uploaded.

## Resolved

- **Gated access.** Owner read and accepted the Hugging Face access conditions personally, 2026-12-09. Not re-read or
  re-verified by Claude on the owner's behalf -- this entry records the owner's own statement, not an independent check.

## Still open

- Whether those terms permit running the dataset through ScriptLiv's models specifically (as opposed to generic
  research use) was not separately itemized in the owner's confirmation. Flag if anything in the accepted terms'
  actual wording turns out to restrict this.
- Speaker consent coverage is not stated in the sources reviewed.

## Fit for the validation

- Good for: clean-speech Indian-English accent WER baseline, per native-language subgroup.
- Not covering: fan, traffic, keyboard or cafe noise; microphone or phone capture conditions; live-stream behaviour.
  Noise and device conditions need separately consented recordings and controlled mixing.
- Limits: no speaker-ID column (no speaker-disjoint split); some subgroups have only 138-300 clips, so per-accent
  confidence intervals will be wide; reference text needs a normalisation rule (numerals, case) agreed before scoring.

## Conditions before any use

1. ~~Owner reads and records the Hugging Face access conditions (or declines).~~ Done, 2026-12-09.
2. Owner authorizes use of the local copy; no clip leaves this machine, no clip is uploaded to any service.
3. Attribution and a note of any modification (resampling, trimming, text normalisation) accompany every reported result.
