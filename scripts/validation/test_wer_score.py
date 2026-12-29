"""Permanent unit tests for wer_score.py. Promoted from the ad-hoc terminal checks run during the 2026-12-08
pipeline review (see docs/validation/VALIDATION_RUN_2026-12-07_mac.md) -- those checks exercised align()'s S/D/I
logic for the first time; this file makes them repeatable instead of one-off.

Run: python3 -m unittest scripts.validation.test_wer_score -v   (from repo root)
 or: cd scripts/validation && python3 -m unittest test_wer_score -v
"""
import unittest

from wer_score import align, corpus_wer, normalize


class TestAlign(unittest.TestCase):
    def test_substitution_and_deletion(self):
        # hand-computed: ref=9 words, hyp=8 words -> 2 substitutions (the->a, jumps->jump), 1 deletion (the)
        ref = "the quick brown fox jumps over the lazy dog"
        hyp = "a quick brown fox jump over lazy dog"
        a = align(normalize(hyp), normalize(ref))
        self.assertEqual((a.substitutions, a.deletions, a.insertions, a.ref_len), (2, 1, 0, 9))
        self.assertAlmostEqual(a.wer, 3 / 9)

    def test_pure_insertions(self):
        ref = "go to school"
        hyp = "please go to the school now"
        a = align(normalize(hyp), normalize(ref))
        self.assertEqual((a.substitutions, a.deletions, a.insertions), (0, 0, 3))
        self.assertEqual(a.ref_len, 3)

    def test_empty_reference(self):
        a = align(normalize("hello world"), normalize(""))
        self.assertEqual(a.ref_len, 0)
        self.assertEqual(a.wer, 1.0)  # errors with no reference words: defined as 1.0, not division by zero

    def test_identical_transcripts(self):
        a = align(normalize("hello world"), normalize("hello world"))
        self.assertEqual(a.errors, 0)
        self.assertEqual(a.wer, 0.0)

    def test_normalization_strips_punctuation(self):
        # the review's own finding: WER is blind to punctuation-only differences, by design
        a = align(normalize("hello, world!"), normalize("hello world"))
        self.assertEqual(a.errors, 0)


class TestCorpusAggregation(unittest.TestCase):
    def test_sums_edits_and_words_not_per_file_rates(self):
        pairs = [
            ("fileA", "one two three four five", "one two three four five"),  # 0 errors / 5 words
            ("fileB", "x y z extra extra extra", "x y z"),                    # 3 insertions / 3 words
        ]
        r = corpus_wer(pairs)
        naive_average = sum(a.wer for _, a in r.per_file) / len(r.per_file)
        self.assertAlmostEqual(r.wer, 3 / 8)       # correct: sum(errors)/sum(words)
        self.assertAlmostEqual(naive_average, 0.5)  # what it would be if (wrongly) averaged -- must differ
        self.assertNotAlmostEqual(r.wer, naive_average)


if __name__ == "__main__":
    unittest.main()
