"""Tests for result_manifest.py. Uses a temp file; no Svarah data or model involved."""
import json
import tempfile
import unittest
from pathlib import Path

from result_manifest import DuplicateEntryError, ResultManifest


class TestResultManifest(unittest.TestCase):
    def test_load_missing_file_is_empty_not_an_error(self):
        m = ResultManifest.load("/tmp/this-file-should-not-exist-12345.json")
        self.assertEqual(len(m), 0)

    def test_add_and_has(self):
        m = ResultManifest()
        self.assertFalse(m.has("x"))
        m.add({"id": "x", "value": 1})
        self.assertTrue(m.has("x"))

    def test_duplicate_id_raises(self):
        m = ResultManifest()
        m.add({"id": "x", "value": 1})
        with self.assertRaises(DuplicateEntryError):
            m.add({"id": "x", "value": 2})

    def test_allow_overwrite_bypasses_duplicate_check(self):
        m = ResultManifest()
        m.add({"id": "x", "value": 1})
        m.add({"id": "x", "value": 2}, allow_overwrite=True)
        self.assertEqual(m.entries(), [{"id": "x", "value": 2}])

    def test_entries_sorted_by_id_regardless_of_insertion_order(self):
        m = ResultManifest()
        m.add({"id": "c", "v": 3})
        m.add({"id": "a", "v": 1})
        m.add({"id": "b", "v": 2})
        self.assertEqual([e["id"] for e in m.entries()], ["a", "b", "c"])

    def test_save_then_load_round_trips(self):
        m = ResultManifest()
        m.add({"id": "a", "v": 1})
        m.add({"id": "b", "v": 2})
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "results.json"
            m.save(path)
            reloaded = ResultManifest.load(path)
            self.assertEqual(len(reloaded), 2)
            self.assertTrue(reloaded.has("a"))
            self.assertEqual(reloaded.entries(), m.entries())

    def test_save_output_is_deterministic_regardless_of_insertion_order(self):
        m1, m2 = ResultManifest(), ResultManifest()
        for mm, order in ((m1, ["a", "b", "c"]), (m2, ["c", "a", "b"])):
            for eid in order:
                mm.add({"id": eid, "v": eid})
        with tempfile.TemporaryDirectory() as d:
            p1, p2 = Path(d) / "m1.json", Path(d) / "m2.json"
            m1.save(p1)
            m2.save(p2)
            self.assertEqual(p1.read_text(), p2.read_text())

    def test_resume_loop_pattern_skips_known_ids(self):
        m = ResultManifest()
        m.add({"id": "a", "v": 1})
        to_process = ["a", "b", "c"]
        skipped = [i for i in to_process if m.has(i)]
        processed = [i for i in to_process if not m.has(i)]
        self.assertEqual(skipped, ["a"])
        self.assertEqual(processed, ["b", "c"])


if __name__ == "__main__":
    unittest.main()
