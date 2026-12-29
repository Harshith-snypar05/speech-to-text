"""Unit tests for punct_score.py. See that module's docstring for the full, explicit method -- every assumption
exercised here (scored marks, word-error exclusion, undefined-when-empty) is documented there, not invented here.

Run: cd scripts/validation && python3 -m unittest test_punct_score -v
"""
import unittest

from punct_score import CorpusPunctResult, PunctResult, corpus_punct_f1, punct_f1, tokenize_with_punct


class TestTokenize(unittest.TestCase):
    def test_basic_pairing(self):
        self.assertEqual(tokenize_with_punct("Hello, world!"), [("hello", ","), ("world", "!")])

    def test_no_punctuation(self):
        self.assertEqual(tokenize_with_punct("hello world"), [("hello", None), ("world", None)])

    def test_consecutive_marks_collapse_to_first(self):
        self.assertEqual(tokenize_with_punct("really?!"), [("really", "?")])


class TestPunctF1(unittest.TestCase):
    def test_exact_match_all_true_positive(self):
        r = punct_f1("hello, world.", "hello, world.")
        self.assertEqual((r.tp, r.fp, r.fn), (2, 0, 0))
        self.assertEqual(r.f1, 1.0)

    def test_missing_mark_is_false_negative(self):
        # ref wants a comma, hyp has none -> FN, not scored as a word error
        r = punct_f1("hello world", "hello, world")
        self.assertEqual((r.tp, r.fp, r.fn), (0, 0, 1))
        self.assertEqual(r.recall, 0.0)
        self.assertIsNone(r.precision)  # hyp placed zero marks -- precision undefined, not 0 or 1 (docstring pt 6)

    def test_extra_mark_is_false_positive(self):
        # hyp adds a comma the reference doesn't have
        r = punct_f1("hello, world", "hello world")
        self.assertEqual((r.tp, r.fp, r.fn), (0, 1, 0))
        self.assertEqual(r.precision, 0.0)
        self.assertIsNone(r.recall)  # ref wants zero marks -- recall undefined (docstring pt 6)

    def test_word_error_position_excluded_from_punctuation_scoring(self):
        # "world" vs "earth" is a word substitution; the comma sitting at that same position must not be scored
        # either way -- it belongs to WER, not to this metric (docstring point 4)
        r = punct_f1("hello, earth.", "hello, world.")
        self.assertEqual((r.tp, r.fp, r.fn), (1, 0, 0))  # only the "hello,"->"hello," match position counted

    def test_no_scored_marks_anywhere_is_undefined_not_zero(self):
        r = punct_f1("hello world", "hello world")
        self.assertEqual((r.tp, r.fp, r.fn), (0, 0, 0))
        self.assertIsNone(r.precision)
        self.assertIsNone(r.recall)
        self.assertIsNone(r.f1)


class TestCorpusAggregation(unittest.TestCase):
    def test_end_to_end_tokenization_and_alignment(self):
        # real text through the full pipeline, not hand-built results -- confirms the wiring, not just the math
        pairs = [
            ("fileA", "hi, there.", "hi, there."),  # 2 TP, 0 FP, 0 FN
            ("fileB", "bye there", "bye, there."),  # 0 TP, 0 FP, 2 FN
        ]
        r = corpus_punct_f1(pairs)
        agg = r.aggregate
        self.assertEqual((agg.tp, agg.fp, agg.fn), (2, 0, 2))
        self.assertAlmostEqual(agg.precision, 1.0)
        self.assertAlmostEqual(agg.recall, 0.5)

    def test_sums_tp_fp_fn_not_per_file_f1(self):
        # direct PunctResult construction, chosen so both per-file F1 values are defined (P+R != 0 for each), so a
        # naive average is actually computable and can be shown to differ from the correct sum-based aggregate.
        r = CorpusPunctResult(per_file=[
            ("fileA", PunctResult(tp=100, fp=0, fn=0)),  # F1 = 1.0, large file
            ("fileB", PunctResult(tp=1, fp=1, fn=1)),    # F1 = 0.5, small file
        ])
        agg = r.aggregate
        self.assertEqual((agg.tp, agg.fp, agg.fn), (101, 1, 1))
        self.assertAlmostEqual(agg.f1, 101 / 102)  # precision=recall=101/102 -> f1=101/102
        naive_average_f1 = sum(x.f1 for _, x in r.per_file) / len(r.per_file)  # (1.0 + 0.5) / 2 = 0.75
        self.assertNotAlmostEqual(agg.f1, naive_average_f1)


if __name__ == "__main__":
    unittest.main()
