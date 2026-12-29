"""Tests for corpus_eval.py. Synthetic entries only -- no model is run, no Svarah data is read. Entries are built
by hand to mimic what svarah_manifest.row_to_entry() + a (separately produced) hypothesis would look like."""
import unittest

from corpus_eval import breakdown_by, evaluate, latency_summary, report_full

ENTRIES = [
    {"id": "a", "text": "hello world", "recording_id": "r1", "l1": "tamil",
     "hyp_parakeet": "hello word", "hyp_refined": "hello world", "refine_latency_s": 0.4},
    {"id": "b", "text": "good morning sir", "recording_id": "r1", "l1": "tamil",
     "hyp_parakeet": "good morning sir", "hyp_refined": "good morning, sir", "refine_latency_s": 0.6},
    {"id": "c", "text": "thank you very much", "recording_id": "r2", "l1": "hindi",
     "hyp_parakeet": "thank you very much", "hyp_refined": "thank you very much", "refine_latency_s": None},
]


class TestEvaluate(unittest.TestCase):
    def test_parakeet_variant_has_one_word_error(self):
        wer_r, _ = evaluate(ENTRIES, "parakeet")
        self.assertEqual(wer_r.substitutions + wer_r.deletions + wer_r.insertions, 1)  # "word" vs "world" in entry a

    def test_refined_variant_has_zero_word_errors(self):
        wer_r, _ = evaluate(ENTRIES, "refined")
        self.assertEqual(wer_r.wer, 0.0)

    def test_unknown_variant_raises(self):
        with self.assertRaises(KeyError):
            evaluate(ENTRIES, "not-a-variant")


class TestBreakdownBy(unittest.TestCase):
    def test_groups_by_recording_id(self):
        groups = breakdown_by(ENTRIES, "refined", "recording_id")
        self.assertEqual(set(groups.keys()), {"r1", "r2"})

    def test_groups_by_l1(self):
        groups = breakdown_by(ENTRIES, "refined", "l1")
        self.assertEqual(set(groups.keys()), {"tamil", "hindi"})
        # r1/tamil group has 2 clips -> combined word count should be 5 (2+3)
        wer_r, _ = groups["tamil"]
        self.assertEqual(wer_r.total_words, 5)

    def test_missing_key_groups_as_unknown(self):
        entries = [{"id": "x", "text": "hi", "hyp_parakeet": "hi", "hyp_refined": "hi"}]
        groups = breakdown_by(entries, "refined", "recording_id")
        self.assertIn("(unknown)", groups)


class TestLatencySummary(unittest.TestCase):
    def test_skips_missing_values_not_zero(self):
        lat = latency_summary(ENTRIES)
        self.assertEqual(lat.n, 2)  # entry c has None, excluded, not counted as 0
        self.assertAlmostEqual(lat.mean_s, 0.5)

    def test_empty_entries_reports_no_data(self):
        lat = latency_summary([])
        self.assertEqual(lat.n, 0)
        self.assertIsNone(lat.mean_s)


class TestReportFull(unittest.TestCase):
    def test_report_runs_and_mentions_both_variants(self):
        text = report_full(ENTRIES)
        self.assertIn("Parakeet only", text)
        self.assertIn("Parakeet + Canary refine", text)
        self.assertIn("recording", text.lower())

    def test_report_on_empty_corpus_does_not_crash(self):
        text = report_full([])
        self.assertIn("0 clip(s)", text)


if __name__ == "__main__":
    unittest.main()
