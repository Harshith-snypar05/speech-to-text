"""Tests for svarah_manifest.py. All rows are synthetic fixtures shaped like the documented HF schema
(benchmarks/dataset_audit/DATASET_COMPATIBILITY_REPORT.md) -- no real Svarah row is read or downloaded here."""
import unittest

from svarah_manifest import (SvarahManifestEntry, extract_recording_id, row_to_entry, strip_markers,
                              unwrap_rows_response)

SAMPLE_ROW = {
    "audio_filepath": {"path": "9876543210_f12_chunk_3.wav"},
    "duration": 5.2,
    "text": "this is a sample reference sentence",
    "gender": "female",
    "age-group": "25-35",
    "primary_language": "tamil",
    "native_place_state": "tamil nadu",
    "native_place_district": "chennai",
    "highest_qualification": "graduate",
    "job_category": "private",
    "occupation_domain": "it",
}


class TestExtractRecordingId(unittest.TestCase):
    def test_matches_documented_filename_pattern(self):
        self.assertEqual(extract_recording_id("9876543210_f12_chunk_3.wav"), "9876543210")

    def test_non_matching_filename_returns_none(self):
        self.assertIsNone(extract_recording_id("weird_name.wav"))


class TestStripMarkers(unittest.TestCase):
    def test_removes_bracketed_markers(self):
        self.assertEqual(strip_markers("hello [noise] world {tag} <x>"), "hello  world  ")

    def test_plain_text_is_a_no_op(self):
        self.assertEqual(strip_markers("plain sentence"), "plain sentence")


class TestRowToEntry(unittest.TestCase):
    def test_maps_all_documented_columns(self):
        e = row_to_entry(SAMPLE_ROW, row_idx=42)
        self.assertIsInstance(e, SvarahManifestEntry)
        self.assertEqual(e.recording_id, "9876543210")
        self.assertEqual(e.l1, "tamil")
        self.assertEqual(e.state, "tamil nadu")
        self.assertEqual(e.district, "chennai")
        self.assertEqual(e.duration_s, 5.2)
        self.assertEqual(e.text, "this is a sample reference sentence")
        self.assertEqual(e.gender, "female")
        self.assertTrue(e.id.startswith("svarah_tamil_00042_"))

    def test_string_audio_filepath_also_supported(self):
        row = dict(SAMPLE_ROW, audio_filepath="1111111111_f1_chunk_0.wav")
        e = row_to_entry(row, row_idx=0)
        self.assertEqual(e.recording_id, "1111111111")

    def test_missing_required_column_raises_loudly(self):
        bad_row = {k: v for k, v in SAMPLE_ROW.items() if k != "text"}
        with self.assertRaises(KeyError) as ctx:
            row_to_entry(bad_row, row_idx=0)
        self.assertIn("text", str(ctx.exception))

    def test_entry_never_has_a_speaker_id_field(self):
        # the dataset has none (DATASET_COMPATIBILITY_REPORT.md section 2) -- make sure nothing invents one
        e = row_to_entry(SAMPLE_ROW, row_idx=0)
        self.assertNotIn("speaker_id", e.to_dict())


class TestUnwrapRowsResponse(unittest.TestCase):
    def test_unwraps_rows_page_shape(self):
        page = {"rows": [{"row_idx": 7, "row": SAMPLE_ROW}], "num_rows_total": 6656}
        unwrapped = unwrap_rows_response(page)
        self.assertEqual(unwrapped, [(SAMPLE_ROW, 7)])
        # and the unwrapped form feeds row_to_entry directly
        (row, idx), = unwrapped
        e = row_to_entry(row, idx)
        self.assertEqual(e.row_idx, 7)


if __name__ == "__main__":
    unittest.main()
