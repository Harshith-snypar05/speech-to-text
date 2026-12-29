# Svarah /rows schema verification — 2026-12-09

Owner-authorized, chat, 2026-12-09: exactly one read-only `/rows` request, `offset=0, length=10`, against
`ai4bharat/Svarah`, config `default`, split `test`. No pagination, no second request, no parquet resolution, no
audio download/decode, no model run.

## Request made

Via `scripts/validation/hf_datasets_client.py`'s existing `Client.list_rows()` (not `iter_rows()`, which would
paginate — avoided deliberately). One call:

```text
Client(token=<from HF_TOKEN, read from environment, never printed>).list_rows(
    "ai4bharat/Svarah", "default", "test", offset=0, length=10)
```

**Confirmed: exactly one HTTP request was made.** `rows_returned == 10`, no retry, no follow-up call.

## Actual response structure

Top-level keys: `features`, `num_rows_per_page`, `num_rows_total`, `partial`, `rows`.
`num_rows_total = 6656` — matches the already-documented row count exactly (`DATASET_COMPATIBILITY_REPORT.md`,
`ASR_VALIDATION_MANIFEST.md`). No discrepancy there.

Each of the 10 entries in `rows` has envelope keys: `row`, `row_idx`, `truncated_cells`. `truncated_cells` was
`[]` for row 0 (not individually re-checked for rows 1-9 in a way that was saved — see Scope limits below).

### Column names (identical across all 10 rows)

```text
age-group, audio_filepath, duration, gender, highest_qualification, job_category,
native_place_district, native_place_state, occupation_domain, primary_language, text
```

11 columns, present and identically named on every one of the 10 rows. **Exact match** with
`svarah_manifest.HF_SCHEMA_COLUMNS`.

### Per-column structure (row 0, text/metadata columns only — see Scope limits for rows 1-9)

| Column | Type | Example value |
| --- | --- | --- |
| `age-group` | str | `"18-30"` |
| `duration` | float | `8.7595` |
| `gender` | str | `"Female"` |
| `highest_qualification` | str | `"Post Graduate"` |
| `job_category` | str | `"Full Time"` |
| `native_place_district` | str | `"Hassan"` |
| `native_place_state` | str | `"Karnataka"` |
| `occupation_domain` | str | `"Technology and Services"` |
| `primary_language` | str | `"Kannada"` |
| `text` | str | `"Our district Hasana was the land of the great Hoysala dynasty who ruled over this region from 11th to 14th century CE."` |

No nulls among these on row 0. Plain text, no bracket/brace/angle markers — consistent with
`DATASET_COMPATIBILITY_REPORT.md`'s "0 markers found."

### `audio_filepath` — does not match documented/assumed structure

Actual type: **a list containing one dict**, not a plain string and not a `{"path": ..., "bytes": ...}` struct:

```text
[{"src": "<url, 557 chars, starts with https://datasets-server.huggingface.co/c...>", "type": "audio/wav"}]
```

Only the URL's first 40 characters were inspected (truncated deliberately); the rest of the URL, and whether
Svarah's original filename (`<recording_id>_f<n>_chunk_<m>.wav`) appears anywhere later in it, was **not**
checked — doing so would have required closer inspection beyond what this one authorized call captured, and
isn't needed to establish the structural mismatch below. No audio bytes were present anywhere in the response;
`src` is a reference URL on datasets-server's own asset-proxy, not raw audio, and it was not fetched.

**This is a real structural difference from what was assumed.** `DATASET_COMPATIBILITY_REPORT.md` documented the
*parquet* audio column as "struct: bytes + path" — that's still presumably true for direct parquet access, which
hasn't been touched. But the `/rows` API wraps it differently: a list of one dict with `src`/`type`, no `path`,
no `bytes`, no visible original filename.

### Speaker/accent/region metadata actually present

`gender`, `age-group`, `primary_language` (L1/accent proxy), `native_place_state`, `native_place_district`,
`highest_qualification`, `job_category`, `occupation_domain`. **No `speaker_id` field** — reconfirms, live and
independently, what `DATASET_COMPATIBILITY_REPORT.md` already found from the parquet side. Consistent, not a new
finding, but now confirmed from a second, independent access path.

## Compatibility assessment vs. `svarah_manifest.py`

| Assumption in `svarah_manifest.py` | Real `/rows` structure | Compatible? |
| --- | --- | --- |
| `HF_SCHEMA_COLUMNS` (11 names) | identical 11 names | **Yes**, exact match |
| `unwrap_rows_response()` expects `{"rows": [{"row_idx":.., "row":{...}}]}` | exactly that shape (plus an extra `truncated_cells` key per row, unused, harmless) | **Yes** |
| `row_to_entry()`: `audio_filepath` is a str, or a dict with `"path"`/`"filename"` | a **list** of one dict with `"src"`/`"type"` — no `path`, no `filename` key at all | **No — mismatch** |
| `extract_recording_id()` parses `<id>_f<n>_chunk_<m>.wav` out of the filename | no filename is exposed in this structure (only a proxy URL, not inspected past 40 chars) | **Cannot run — no input available from this endpoint** |
| All other columns (duration, text, gender, age-group, primary_language, state, district, qualification, job, domain) | identical names and types | **Yes** |

## Required mapping changes (reported only — not implemented)

1. `row_to_entry()`'s audio-filename extraction needs a new branch for `audio_filepath` being a `list[dict]` with
   `src`/`type` rather than a dict with `path`/`filename`. As currently written it will raise `AttributeError`
   (`list` has no `.get`) on a real `/rows` row, not silently misparse.
2. **Open question, not resolved here**: whether the original filename (and therefore `recording_id`) is
   recoverable from the `/rows` endpoint at all — the `src` URL wasn't inspected past its first 40 characters.
   If it isn't recoverable from `/rows`, recording-id-based grouping (the per-recording breakdown in
   `corpus_eval.py`, labeled as a speaker-id substitute) can only be built from **direct parquet access**, not
   `/rows` — matching how the Windows-side `svarah_adapter.py` already works, and consistent with
   `DATASET_COMPATIBILITY_REPORT.md`'s own retrieval path. This suggests `/rows` is useful for schema checks and
   small samples, but parquet is likely the right path for the real manifest build — a decision point, not yet
   made.
3. No changes needed to `HF_SCHEMA_COLUMNS`, `unwrap_rows_response()`, or any non-audio column handling.

## Scope limits of this verification

- Only row 0's column *values* were individually inspected and typed. Rows 1-9 were checked only for **column-key
  presence** (all 10 rows have the identical 11 keys) — their values, including whether any contain nulls, were
  not individually printed or saved.
- `truncated_cells` was read only for row 0 (`[]`); not individually confirmed empty for rows 1-9.
- The `audio_filepath[0]["src"]` URL was seen only as a 40-character prefix; its full content, and whether it
  encodes the original filename, is unknown.

## Confirmations

- **Exactly one `/rows` request was made** (`offset=0, length=10`), no pagination, no retry.
- **No audio was downloaded, decoded, or processed.** `audio_filepath` was inspected only as a Python
  type/structure (list containing one dict with two string keys); its `src` value was truncated before being
  looked at, and was never fetched.
- No parquet file was resolved or downloaded.
- No ASR model was run.
- The Hugging Face token was read from the environment, used once, and never printed, logged, or written to any
  file.
- Nothing was committed or pushed.

## Follow-up attempt, 2026-12-09: recording-id recoverability from `src` — blocked, not completed

Owner asked for a strictly local inspection of the already-retrieved 10 rows: read the full
`audio_filepath[0]["src"]` value for each row, parse it locally (no HTTP request), and check whether it encodes
the original filename or a stable recording identifier. Explicit boundary: no additional Hugging Face API calls.

**This could not be done.** The full `src` strings were never retained anywhere. The single authorized `/rows`
request's response existed only inside the one-off Python process that made it; that process printed a
40-character prefix of `src` (by deliberate design, to avoid dumping a long structure into the report) and then
exited without saving the full value to any file. The one file that *was* saved to disk
(`/tmp/svarah_rows_structure_only.json`) held only column names, never column values, and was deleted after this
document's first version was written. Nothing on this machine currently holds the complete `src` value for any
of the 10 rows — only the 40-character prefix already quoted above, which is too short to contain a full
recording-id-bearing filename or to show whether one is even present in the URL's path or query string.

Completing this analysis "strictly locally" as asked would require the data to still exist locally, and it
doesn't. The only way to get it is a new request — explicitly out of scope here, so none was made.

**Recording-id recoverability from `/rows`: still unresolved.** Not "no," not "yes" — undetermined, for a data-
retention reason, not an API-capability reason.

## Security correction, 2026-12-09: save-then-redact was the wrong order

Owner caught this: the design in this doc's previous revision ("save the full `src` string... with any
signed-token... parameter redacted before it's written") is backwards. Writing the raw URL to disk first and
redacting afterward means the unredacted, possibly signed-token-bearing value touches persistent storage at
least once, however briefly — a stray crash, an un-truncated shell history entry, a leftover temp file (exactly
the kind of leftover that caused the original blocker in this document) could leak it.

**Corrected design, for whenever this is authorized**: parse the `src` URL *in memory only*, immediately after
the single `/rows` response is received, inside the same process. Extract only the specific components actually
needed (path segments, and query parameter *names* -- not blanket value dumps) to answer "is a recording
identifier present." Discard the raw, full URL string without ever writing it to a file, printing it in full, or
letting it survive past that one process's exit. Only the sanitized, already-redacted components -- or a plain
yes/no answer with a short justifying fragment -- get persisted to this report. Raw-then-redact is not an
acceptable fallback if sanitize-in-memory is achievable, which it is here.

## Resolved, 2026-12-09: recording-id recoverability from `/rows` — no

Owner gave explicit authorization for exactly one more `/rows` request (same `offset=0, length=10`, same
idempotent read) with the corrected in-memory-only handling above. One request was made. For each row, `src` was
parsed with `urllib.parse.urlsplit`/`parse_qs` inside the same process; only sanitized path segments and query
*parameter names* were extracted into memory; the raw `src` string and all query *values* were discarded without
ever being printed or written to any file. What follows is everything that was kept.

**Path structure, identical across all 10 rows except the row index:**

```text
/cached-assets/ai4bharat/Svarah/--/<redacted:40 chars>/--/default/test/<row_idx>/audio_filepath/audio.wav
```

Host: `datasets-server.huggingface.co`. The `<redacted:40 chars>` segment matched this run's generic
long-opaque-token heuristic (24+ alphanumeric characters, not further characterized) and was never read for
content beyond its length; 40 characters is also exactly the length of a Git SHA-1, so it is plausibly a dataset
revision hash, not touched further either way since nothing about it was needed to answer the actual question.

**Query parameter names present (values never extracted):** `Expires`, `Key-Pair-Id`, `Signature` — the standard
three parameters of an AWS CloudFront signed URL. Confirms `src` is a time-limited signed asset-proxy link, not a
reference to the dataset's own storage layout.

**The decisive finding: the final path segment is the literal string `audio.wav` on every single one of the 10
rows.** Not a per-clip filename, not `<recording_id>_f<n>_chunk_<m>.wav`, not any value that varies between rows
except the row index three segments earlier (which is just `row_idx`, already known from the response envelope
-- it is not a new identifier). There is no original Svarah filename anywhere in this URL, redacted or
otherwise, for Claude to have found.

**Conclusion: no, a stable original filename or recording ID is not recoverable from the `/rows` endpoint.**
This endpoint serves a generic, uniformly-named, time-signed proxy to the audio bytes, keyed only by
dataset/config/split/row-index -- it carries none of Svarah's own file-naming scheme. This was genuinely
unknown before this request (the prior attempt was blocked by data retention, not resolved either way); it is
now a settled fact about this specific endpoint, not an assumption.

**Consequence for the open question in "Required mapping changes" above**: recording-id-based grouping (the
per-recording breakdown in `corpus_eval.py`) cannot be built from `/rows` under any schema fix -- there is no
missing mapping to add, because the identifier simply is not present in this endpoint's response. Direct parquet
access (matching the Windows-side `svarah_adapter.py`, and matching how `DATASET_COMPATIBILITY_REPORT.md`
originally obtained `recording_id` from parquet filenames) is the only retrieval path that can supply it. `/rows`
remains useful for schema/metadata verification and small samples; it is not sufficient for the real manifest
build.

## Stopping here, per instruction

Resolved this turn: recording-id recoverability from `/rows` -- no. Everything else in the status table from the
owner's last message is unchanged: 11-column schema confirmed, `audio_filepath` mapping mismatch confirmed, no
`speaker_id`, parquet now established as necessary (not just likely) for recording-id grouping, manifest
generation still not authorized. No audio, no parquet, no model run, no implementation file changed, nothing
committed or pushed this turn.
