"""Tests for build_svarah_manifest.py. Synthetic parquet fixtures only -- no real Svarah data, no download, no
network. Requires pyarrow: run under asr_venv, same as test_svarah_parquet.py."""
import json
import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from build_svarah_manifest import build
from result_manifest import DuplicateEntryError
from svarah_manifest import row_to_entry

GOOD_ROW = {
    "audio_filepath": {"bytes": b"FIXTURE_BYTES_NOT_REAL_AUDIO", "path": "1111111111_f1_chunk_0.wav"},
    "duration": 4.5, "text": "a normal reference sentence", "gender": "male", "age-group": "18-30",
    "primary_language": "hindi", "native_place_state": "delhi", "native_place_district": "central delhi",
    "highest_qualification": "graduate", "job_category": "student", "occupation_domain": "education",
}

MARKER_ONLY_ROW = dict(GOOD_ROW, audio_filepath={"bytes": b"FIXTURE_BYTES_2", "path": "2222222222_f2_chunk_0.wav"},
                        text="[noise]", primary_language="tamil")

UNPARSEABLE_FILENAME_ROW = dict(GOOD_ROW, audio_filepath={"bytes": b"FIXTURE_BYTES_3", "path": "weird_name.wav"},
                                 text="another normal sentence", primary_language="kannada")

SECOND_GOOD_ROW = dict(GOOD_ROW, audio_filepath={"bytes": b"FIXTURE_BYTES_4", "path": "1111111111_f1_chunk_1.wav"},
                        text="a second clip from the same recording")


def _write_parquet(path: Path, rows: list[dict]):
    pq.write_table(pa.Table.from_pylist(rows), path)


class TestGapA_EmptyTextHandling(unittest.TestCase):
    def test_marker_only_row_is_skipped_and_counted(self):
        with tempfile.TemporaryDirectory() as d:
            _write_parquet(Path(d) / "p.parquet", [GOOD_ROW, MARKER_ONLY_ROW])
            manifest, report = build(d)
            self.assertEqual(report["skipped"]["empty_after_marker_strip"], 1)
            self.assertEqual(report["total_rows_read"], 2)
            self.assertEqual(report["valid_entries"], 1)  # the marker-only row is excluded, not just flagged
            self.assertEqual(len(manifest), 1)

    def test_normal_text_row_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            _write_parquet(Path(d) / "p.parquet", [GOOD_ROW])
            manifest, report = build(d)
            self.assertEqual(report["skipped"]["empty_after_marker_strip"], 0)
            self.assertEqual(len(manifest), 1)

    def test_skipped_row_does_not_appear_in_manifest_entries(self):
        with tempfile.TemporaryDirectory() as d:
            _write_parquet(Path(d) / "p.parquet", [GOOD_ROW, MARKER_ONLY_ROW])
            manifest, _ = build(d)
            texts = [e["text"] for e in manifest.entries()]
            self.assertNotIn("", texts)


class TestGapB_BuildPipeline(unittest.TestCase):
    def test_reports_distinct_recording_ids_and_l1_counts(self):
        with tempfile.TemporaryDirectory() as d:
            _write_parquet(Path(d) / "p.parquet", [GOOD_ROW, SECOND_GOOD_ROW, UNPARSEABLE_FILENAME_ROW])
            _, report = build(d)
            self.assertEqual(report["distinct_recording_ids"], 1)  # GOOD_ROW + SECOND_GOOD_ROW share one recording
            self.assertEqual(report["missing_recording_id"], 1)    # UNPARSEABLE_FILENAME_ROW
            self.assertEqual(report["distinct_l1"], 2)              # hindi, kannada

    def test_missing_required_column_aborts_the_run(self):
        bad_row = {k: v for k, v in GOOD_ROW.items() if k != "text"}
        with tempfile.TemporaryDirectory() as d:
            _write_parquet(Path(d) / "p.parquet", [bad_row])
            with self.assertRaises(KeyError):
                build(d)

    def test_output_is_deterministic_across_repeated_builds(self):
        with tempfile.TemporaryDirectory() as d:
            _write_parquet(Path(d) / "p.parquet", [GOOD_ROW, SECOND_GOOD_ROW, UNPARSEABLE_FILENAME_ROW])
            m1, r1 = build(d)
            m2, r2 = build(d)
            with tempfile.TemporaryDirectory() as out:
                p1, p2 = Path(out) / "m1.json", Path(out) / "m2.json"
                m1.save(p1)
                m2.save(p2)
                self.assertEqual(p1.read_text(), p2.read_text())
            self.assertEqual(r1, r2)

    def test_audio_bytes_never_appear_in_saved_manifest_file(self):
        with tempfile.TemporaryDirectory() as d:
            _write_parquet(Path(d) / "p.parquet", [GOOD_ROW, SECOND_GOOD_ROW])
            manifest, _ = build(d)
            with tempfile.TemporaryDirectory() as out:
                out_path = Path(out) / "manifest.json"
                manifest.save(out_path)
                raw = out_path.read_text()
                self.assertNotIn("FIXTURE_BYTES", raw)
                self.assertNotIn("bytes", json.loads(raw)[0].keys())


if __name__ == "__main__":
    unittest.main()
