"""Tests for svarah_parquet.py. Builds a tiny synthetic parquet file with fabricated rows -- not real Svarah
data, no network, no download. Requires pyarrow; run under asr_venv (the only venv on this Mac that currently
has it): asr_venv/bin/python3 -m unittest test_svarah_parquet -v (from this directory)."""
import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from svarah_parquet import build_manifest, read_rows

FABRICATED_ROWS = [
    {
        "audio_filepath": {"bytes": b"NOT_REAL_AUDIO_FIXTURE_BYTES", "path": "1111111111_f1_chunk_0.wav"},
        "duration": 4.5, "text": "fabricated sentence one", "gender": "male", "age-group": "18-30",
        "primary_language": "hindi", "native_place_state": "delhi", "native_place_district": "central delhi",
        "highest_qualification": "graduate", "job_category": "student", "occupation_domain": "education",
    },
    {
        "audio_filepath": {"bytes": b"NOT_REAL_AUDIO_FIXTURE_BYTES_2", "path": "2222222222_f3_chunk_1.wav"},
        "duration": 6.1, "text": "fabricated sentence two", "gender": "female", "age-group": "31-45",
        "primary_language": "tamil", "native_place_state": "tamil nadu", "native_place_district": "chennai",
        "highest_qualification": "post graduate", "job_category": "private", "occupation_domain": "it",
    },
]


def _write_fixture_parquet(path: Path):
    table = pa.Table.from_pylist(FABRICATED_ROWS)
    pq.write_table(table, path)


class TestReadRows(unittest.TestCase):
    def test_reads_all_rows_in_order(self):
        with tempfile.TemporaryDirectory() as d:
            _write_fixture_parquet(Path(d) / "part-0.parquet")
            got = list(read_rows(d))
            self.assertEqual([idx for _, idx in got], [0, 1])
            self.assertEqual(got[0][0]["text"], "fabricated sentence one")

    def test_missing_directory_raises(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                list(read_rows(d))  # empty dir, no .parquet files

    def test_multiple_files_counted_across_files(self):
        with tempfile.TemporaryDirectory() as d:
            _write_fixture_parquet(Path(d) / "part-0.parquet")
            _write_fixture_parquet(Path(d) / "part-1.parquet")
            got = list(read_rows(d))
            self.assertEqual([idx for _, idx in got], [0, 1, 2, 3])  # idx keeps counting across files


class TestBuildManifest(unittest.TestCase):
    def test_builds_entries_via_row_to_entry(self):
        with tempfile.TemporaryDirectory() as d:
            _write_fixture_parquet(Path(d) / "part-0.parquet")
            entries = build_manifest(d)
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0].recording_id, "1111111111")
            self.assertEqual(entries[1].recording_id, "2222222222")
            self.assertEqual(entries[0].l1, "hindi")

    def test_never_exposes_audio_bytes_on_the_entry(self):
        # the point of row_to_entry() excluding "bytes" -- confirm no manifest entry carries it
        with tempfile.TemporaryDirectory() as d:
            _write_fixture_parquet(Path(d) / "part-0.parquet")
            entries = build_manifest(d)
            for e in entries:
                self.assertNotIn("bytes", e.to_dict())
                self.assertNotIn("NOT_REAL_AUDIO_FIXTURE_BYTES", str(e.to_dict()))


if __name__ == "__main__":
    unittest.main()
