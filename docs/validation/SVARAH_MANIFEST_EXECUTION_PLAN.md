# Svarah manifest-generation execution plan — 2026-12-09

Prepared while paused after the successful Parquet download. **No Parquet file was opened, read, or enumerated
to write this plan** — everything below comes from static review of the four existing modules
(`svarah_manifest.py`, `svarah_parquet.py`, `corpus_eval.py`, `result_manifest.py`), the recovered Windows
adapter logic (git history `2acf930:benchmarks/dataset_audit/svarah_adapter.py`), and their existing synthetic
tests. No Hugging Face access, no download, no audio decode, no model run, no dependency install, no code change.

## 1. Exact command that will eventually generate the manifest

No runnable entrypoint exists yet for this (see Gap 1 below). Once written, the shape would be:

```text
asr_venv/bin/python3 scripts/validation/build_svarah_manifest.py \
    --input ~/data/svarah/data/ \
    --output ~/data/svarah_manifest/manifest.json \
    --report ~/data/svarah_manifest/build_report.json
```

`asr_venv` specifically — it's the only venv on this Mac with `pyarrow` (confirmed 2026-12-09, version 26.0.1);
the rest of `scripts/validation/` is deliberately stdlib-only, but `svarah_parquet.py` is the one exception.

## 2. Input / output

- **Input**: `~/data/svarah/data/` — the three `.parquet` files downloaded 2026-12-07, verified byte-exact
  (1,094,998,590 bytes total) against the previously documented size. `svarah_parquet.read_rows()` globs
  `**/*.parquet` under this path, so pointing at the parent `~/data/svarah` would also work, but `~/data/svarah/data/`
  is the precise directory containing only the three files, matching existing docs' convention.
- **Output**: outside the repo, e.g. `~/data/svarah_manifest/manifest.json` — same convention as the dataset
  itself (never inside `STT/`, never committed). A build report (counts, validation results — see section 6)
  should be written alongside it, also outside the repo.

## 3. Expected manifest schema

One JSON array, each element matching `SvarahManifestEntry.to_dict()` (`svarah_manifest.py` lines 33-51):

```text
id, row_idx, recording_id, l1, state, district, duration_s, text, audio_filename,
gender, age_group, qualification, job, domain
```

`id` format: `svarah_<l1>_<row_idx:05d>_<filename stem>` (`row_to_entry()` line 82). `recording_id` is the
filename's leading number, or `null` if the filename doesn't match the documented pattern (`extract_recording_id()`,
lines 54-59) — **not** a speaker id; see the module's own docstring on why that distinction matters for every
later grouping step. No `hyp_parakeet`/`hyp_refined`/`refine_latency_s` fields at this stage — those are added in
a separate, later evaluation step (`corpus_eval.py`'s entry shape), not part of manifest generation.

## 4. Recording-ID extraction logic

`extract_recording_id()` matches `^(\d+)_f\d+_chunk_\d+` against the filename taken from
`audio_filepath["path"]`. The historical Windows adapter's real-data test (`DATASET_COMPATIBILITY_REPORT.md`,
section 4: "60 ingested, 0 rejected... no warnings") already confirmed this pattern matches real Svarah filenames
when read via direct parquet access — this has **not** been independently re-verified against this exact
downloaded copy yet (that re-check is part of what the next authorized step should do, not this plan).

## 5. Duplicate handling — two different things, often conflated

- **Duplicate `recording_id` across rows is expected and correct**, not an error — one recording produces
  multiple `_chunk_N` clips. `corpus_eval.breakdown_by(..., "recording_id")` is designed around many rows sharing
  one `recording_id`.
- **Duplicate `id` (the manifest entry id) would be a real bug** — it would mean two different rows collided.
  `id` embeds `row_idx`, which `read_rows()` assigns as a simple incrementing counter across all three files in
  sorted filename order (`svarah_parquet.py` lines 36-44). This makes `id` collisions structurally impossible
  *within one build run*, since `row_idx` never repeats in a single pass. `ResultManifest.add()` already raises
  `DuplicateEntryError` on a repeated `id` (tested, `test_result_manifest.py`) and should be the mechanism used to
  catch this if it somehow still happens — cheap insurance, not because a collision is expected.

## 6. Missing transcript / metadata handling — a real gap, not yet implemented

- **Missing required columns** (`text`, `duration`, `primary_language`, `native_place_state`,
  `native_place_district`, `audio_filepath`): `row_to_entry()` raises `KeyError` naming the missing column(s)
  (lines 73-76) — loud failure, not silent skip. Correct for a genuine schema break.
- **Missing optional metadata** (`gender`, `age-group`, `highest_qualification`, `job_category`,
  `occupation_domain`): defaults to `""` via `.get(key, "")` — silent, by design, documented as acceptable since
  these aren't needed for WER/punctuation scoring, only for breakdowns.
- **Text that becomes empty after marker-stripping**: **not currently handled.** `strip_markers()` can return
  `""` for a row whose `text` was non-empty before stripping; `row_to_entry()` has no check for this and will
  silently produce an entry with `text=""`, which `wer_score`'s `align()` scores as an all-insertions row.
  Compare the historical adapter's `cmd_export`, which explicitly skips such rows and counts them under
  `skipped["empty_after_marker_strip"]` — a deliberate, counted exclusion. **This Mac implementation has no
  equivalent check.** Low real-world risk (the compatibility report found 0 markers in the real dataset, so this
  may never actually trigger), but it's a genuine gap between what's implemented and what the proven reference
  implementation does, and should be decided before the real run, not discovered after.

## 7. Expected row / recording counts

6,656 total rows (single `test` split), already confirmed twice independently this session: once via `/splits`
and `/rows` against the live API (`num_rows_total: 6656`), once via the byte-exact parquet download matching the
previously documented total size. Expected recording count: not independently known in advance — the paper
states ~117 speakers, but recording ids (session/file ids) are a different, finer-grained count than speakers
and were never enumerated against the real data on this machine. The eventual build report should state both
the actual row count (expect exactly 6656) and the distinct `recording_id` count (no prior expectation to check
against — this will be the first time it's actually counted here).

## 8. Validation checks and failure conditions (for the not-yet-written build script)

1. Row count == 6656 exactly. Mismatch → stop, don't silently proceed with a truncated/duplicated read.
2. Zero `KeyError`s from `row_to_entry()` across all rows. Any → stop; a required column is missing or renamed
   from what's documented.
3. Count of rows where `recording_id is None` (filename didn't match the expected pattern) — report the count
   and a few examples of the non-matching filenames; don't silently drop them from the manifest, since they're
   still valid WER/punctuation data even without a recording-grouping key.
4. Count of rows where `text` is empty after `strip_markers()` — per Gap (section 6), this isn't implemented
   yet. Until it is, a real run would silently include empty-reference rows rather than count and exclude them.
5. Zero duplicate manifest `id`s (via `ResultManifest.add()`, see section 5) — structurally shouldn't happen,
   checked anyway.
6. Distinct `l1` (language) count — report it, compare informally against the documented 19.

## 9. Readiness verdict

**Not ready to run as-is. One real gap (section 6, missing-text-after-strip handling) and one missing piece
(no runnable build script exists yet — sections 1-2, 8) should be addressed first.** Neither requires touching
Parquet or writing new core logic of any complexity:

- **Gap A (implementation)**: add an empty-after-strip check to `row_to_entry()` or to the as-yet-unwritten
  build script — a few lines, matching the historical adapter's `skipped["empty_after_marker_strip"]` pattern.
- **Gap B (missing orchestration)**: write the build script itself (`build_svarah_manifest.py`) that calls
  `svarah_parquet.build_manifest()`, runs the checks in section 8, and writes the manifest + report via
  `ResultManifest`. All the pieces it would call already exist and are tested; this script is glue, not new logic.
- **Not a gap, just unverified**: whether `audio_filepath["path"]` on the real downloaded files actually matches
  `extract_recording_id()`'s regex — structurally confirmed on Windows against real Svarah parquet, not yet
  re-confirmed against this specific local copy. The recommended first move in the next authorized step is a
  small-scale check of this specific fact (e.g. first 20 rows) before committing to a full 6,656-row build.

Existing synthetic tests (50 + 5 = 55 total across `scripts/validation/`) all pass and correctly exercise the
mapping logic, recording-id extraction, and corpus aggregation — none of that is in question. The gaps above are
about handling real-world edge cases the synthetic fixtures didn't need to cover, not about correctness of the
core logic.

**Stopping here, per instruction. No manifest generated, no Parquet file opened, nothing committed. Waiting for
owner authorization before any further step.**
