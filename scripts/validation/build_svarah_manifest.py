"""CLI entrypoint connecting svarah_parquet.py, svarah_manifest.py and result_manifest.py into one real build
pipeline -- Gap B from docs/validation/SVARAH_MANIFEST_EXECUTION_PLAN.md. Pure glue: every piece this calls
already exists and is independently tested; nothing here reimplements parquet reading, column mapping, or
manifest persistence.

Also closes Gap A from that plan: rows whose reference text is empty after marker-stripping are skipped and
counted (`skipped.empty_after_marker_strip` in the report), matching the historical Windows adapter's
`cmd_export` behavior -- not silently included as empty-reference rows.

Failure policy, stated explicitly:
  - A missing required column (row_to_entry() raising KeyError) is an unexpected schema break -- this aborts the
    whole run immediately. Not caught, not counted, not skipped.
  - A duplicate manifest id (ResultManifest.add() raising DuplicateEntryError) is likewise an abort -- see
    SVARAH_MANIFEST_EXECUTION_PLAN.md section 5 on why this should be structurally impossible in one run, and is
    therefore treated as a bug signal, not a condition to tolerate.
  - Empty-after-strip text and an unparseable recording-id filename are both *expected*, counted conditions, not
    failures -- the row is still valid WER/punctuation data in the recording-id case; in the empty-text case it
    is excluded from the manifest entirely (no row to score).

Run (once real Parquet access is separately authorized):
    asr_venv/bin/python3 build_svarah_manifest.py --input ~/data/svarah/data --output ~/data/svarah_manifest/manifest.json --report ~/data/svarah_manifest/build_report.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from result_manifest import ResultManifest
from svarah_manifest import row_to_entry
from svarah_parquet import read_rows


def build(input_dir: str | Path) -> tuple[ResultManifest, dict]:
    """Reads every row under input_dir, applies Gap A's empty-text exclusion, and returns (manifest, report).
    Raises KeyError on a schema break or DuplicateEntryError on a colliding id -- both propagate, by design."""
    manifest = ResultManifest()
    total_rows = 0
    skipped_empty = 0
    skipped_empty_examples: list[str] = []
    missing_recording_id = 0
    recording_ids: set[str] = set()
    l1_counts: dict[str, int] = {}

    for row, idx in read_rows(input_dir):
        total_rows += 1
        entry = row_to_entry(row, idx)  # KeyError on schema break -- not caught here, aborts the run

        if not entry.text.strip():
            skipped_empty += 1
            if len(skipped_empty_examples) < 5:
                skipped_empty_examples.append(entry.id)
            continue

        if entry.recording_id is None:
            missing_recording_id += 1
        else:
            recording_ids.add(entry.recording_id)
        l1_counts[entry.l1] = l1_counts.get(entry.l1, 0) + 1

        manifest.add(entry.to_dict())  # DuplicateEntryError on a colliding id -- not caught here, aborts the run

    report = {
        "total_rows_read": total_rows,
        "valid_entries": len(manifest),
        "skipped": {"empty_after_marker_strip": skipped_empty},
        "skipped_empty_examples": skipped_empty_examples,
        "missing_recording_id": missing_recording_id,
        "distinct_recording_ids": len(recording_ids),
        "distinct_l1": len(l1_counts),
        "l1_counts": l1_counts,
    }
    return manifest, report


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True, help="directory containing .parquet files")
    ap.add_argument("--output", required=True, help="path to write the manifest JSON")
    ap.add_argument("--report", required=True, help="path to write the build report JSON")
    args = ap.parse_args()

    manifest, report = build(args.input)
    manifest.save(args.output)
    Path(args.report).write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
