"""Svarah row -> normalized manifest entry. The only Svarah-specific module here; everything else in this
directory (hf_datasets_client.py, corpus_eval.py, result_manifest.py) is dataset-agnostic.

Column names and the manifest-id convention are taken directly from benchmarks/dataset_audit/
DATASET_COMPATIBILITY_REPORT.md and dataset_manifest_preview.json (both already audited against the real dataset
on the Windows machine, HF schema confirmed there) -- not re-derived or guessed here.

Accepts a flat column-name -> value dict per row (what a parquet row looks like as a Python dict, and what
unwrap_rows_response() produces from a raw /rows API response). This repo has not called the real datasets-server
/rows endpoint against Svarah (gated, access not confirmed) or read its parquet files, so the exact nesting of the
audio column in a live /rows response is unverified -- this module works from the documented flat schema and
notes that assumption explicitly in unwrap_rows_response()'s docstring.

Known, audited limitation carried through unchanged (DATASET_COMPATIBILITY_REPORT.md section 2): Svarah has no
speaker_id column. Filenames look like "<long number>_f<number>_chunk_<n>.wav"; the leading number is a
recording/session id, not a speaker id, and never spans two L1s -- it is the best available grouping key, and is
called `recording_id` everywhere in this file, never `speaker_id`. Any "per-speaker" breakdown built on this is
actually per-recording and is not speaker-disjoint; say so wherever it's reported.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

HF_SCHEMA_COLUMNS = (
    "audio_filepath", "duration", "text", "gender", "age-group", "primary_language",
    "native_place_state", "native_place_district", "highest_qualification", "job_category", "occupation_domain",
)
_RECORDING_ID_RE = re.compile(r"^(\d+)_f\d+_chunk_\d+")
_MARKER_RE = re.compile(r"\[[^\]]*\]|\{[^}]*\}|<[^>]*>")


@dataclass
class SvarahManifestEntry:
    id: str
    row_idx: int
    recording_id: str | None  # NOT a speaker id -- see module docstring
    l1: str
    state: str
    district: str
    duration_s: float
    text: str
    audio_filename: str
    gender: str = ""
    age_group: str = ""
    qualification: str = ""
    job: str = ""
    domain: str = ""

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def extract_recording_id(filename: str) -> str | None:
    """"<long number>_f<number>_chunk_<n>.wav" -> "<long number>". None if the filename doesn't match (so a
    caller can tell "no grouping key" apart from a real id, rather than silently grouping unrelated clips
    together under a guessed default)."""
    m = _RECORDING_ID_RE.match(filename)
    return m.group(1) if m else None


def strip_markers(text: str) -> str:
    """Per DATASET_COMPATIBILITY_REPORT.md: 0 Switchboard-style markers ([..] {..} <..>) found in the real
    dataset, so this is a documented no-op for Svarah specifically -- kept so the function exists and is tested,
    not because real Svarah text is expected to need it."""
    return _MARKER_RE.sub("", text)


def row_to_entry(row: dict, row_idx: int) -> SvarahManifestEntry:
    """row: flat column dict matching HF_SCHEMA_COLUMNS, e.g. one record from a parquet file's to_pylist(), or
    one unwrapped /rows entry (see unwrap_rows_response). Raises KeyError naming the missing column rather than
    silently defaulting, so a schema mismatch against the real dataset is loud, not swallowed."""
    missing = [c for c in ("text", "duration", "primary_language", "native_place_state",
                            "native_place_district", "audio_filepath") if c not in row]
    if missing:
        raise KeyError(f"row missing expected Svarah column(s): {missing}")

    audio = row["audio_filepath"]
    filename = audio if isinstance(audio, str) else (audio.get("path") or audio.get("filename") or "")
    recording_id = extract_recording_id(filename) if filename else None
    l1 = row["primary_language"]
    entry_id = f"svarah_{l1}_{row_idx:05d}_{filename.rsplit('.', 1)[0] if filename else row_idx}"

    return SvarahManifestEntry(
        id=entry_id,
        row_idx=row_idx,
        recording_id=recording_id,
        l1=l1,
        state=row["native_place_state"],
        district=row["native_place_district"],
        duration_s=float(row["duration"]),
        text=strip_markers(row["text"]),
        audio_filename=filename,
        gender=row.get("gender", ""),
        age_group=row.get("age-group", ""),
        qualification=row.get("highest_qualification", ""),
        job=row.get("job_category", ""),
        domain=row.get("occupation_domain", ""),
    )


def unwrap_rows_response(rows_page: dict) -> list[tuple[dict, int]]:
    """A raw datasets-server /rows page has shape {"rows": [{"row_idx": i, "row": {...columns...}}, ...]}.
    Returns [(flat_column_dict, row_idx), ...] ready for row_to_entry(). UNVERIFIED against a live Svarah
    response (gated, access not confirmed this session) -- if the real audio column nests differently than a
    plain path string or {"path": ...} dict, row_to_entry's audio handling above will need adjusting once a real
    response can actually be inspected."""
    return [(r["row"], r["row_idx"]) for r in rows_page.get("rows", [])]
