"""Standalone WER scorer. Stdlib only, no numpy/torch/NeMo -- runs anywhere Python 3 runs, independent of which
ASR engine or venv produced the hypothesis text. Method matches docs/phase0/PHASE0_WER_STUDY_PLAN.md section 6:

  - Normalize before scoring (case, punctuation) -- same rule applied to every system (`normalize`).
  - WER = (S + D + I) / N per file, then aggregated by SUMMING edits and words across files, not by averaging
    per-file rates (`corpus_wer`) -- a corpus of mixed-length clips must not let short clips dominate the average.
  - Substitution/deletion/insertion reported separately, not just a single edit-distance number (`align`).
  - A percentile bootstrap confidence interval over files, for when there are enough files for one to mean anything
    (`bootstrap_ci`) -- resampling 3 files, as in the smoke test below, produces a wide, not-meaningful interval;
    that is expected, not a bug.

No number-mapping is done ("12" vs "twelve" counts as a full word error) -- same behavior the dataset audit's
`wer.py` reference used, per DATASET_COMPATIBILITY_REPORT.md: normalize transcripts with numerals before scoring if
that matters for a given dataset.

This file computes WER for any hypothesis/reference text pairs. It does not know or care whether they came from
Svarah, a benchmark clip, or anywhere else -- the caller supplies the pairs. See wer_smoke_test.py in this same
directory for a worked example using this validation session's own JFK clip output (explicitly NOT a dataset
accuracy claim -- see that file's header).
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

_NORM_RE = re.compile(r"[^a-z0-9' ]+")


def normalize(text: str) -> list[str]:
    """Lowercase, strip punctuation except apostrophes (so "don't" stays one token), collapse whitespace, split."""
    t = text.lower()
    t = _NORM_RE.sub(" ", t)
    return [w for w in t.split() if w]


@dataclass
class Alignment:
    substitutions: int
    deletions: int
    insertions: int
    ref_len: int

    @property
    def errors(self) -> int:
        return self.substitutions + self.deletions + self.insertions

    @property
    def wer(self) -> float:
        return self.errors / self.ref_len if self.ref_len else (1.0 if self.errors else 0.0)


def align(hyp_words: list[str], ref_words: list[str]) -> Alignment:
    """Classic Levenshtein word alignment with backtrace, substitution cost 1 (not 2), so the S/D/I split is the
    standard ASR convention, not generic edit distance."""
    n, m = len(ref_words), len(hyp_words)
    # dp[i][j] = min edits to turn hyp[:j] into ref[:i]
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if ref_words[i - 1] == hyp_words[j - 1]:
                dp[i][j] = dp[i - 1][j - 1]
            else:
                dp[i][j] = 1 + min(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1])  # del, ins, sub

    subs = dels = ins = 0
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and ref_words[i - 1] == hyp_words[j - 1]:
            i, j = i - 1, j - 1
        elif i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + 1:
            subs += 1; i, j = i - 1, j - 1
        elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
            dels += 1; i -= 1
        else:
            ins += 1; j -= 1
    return Alignment(subs, dels, ins, n)


@dataclass
class CorpusResult:
    per_file: list[tuple[str, Alignment]] = field(default_factory=list)

    @property
    def total_errors(self) -> int:
        return sum(a.errors for _, a in self.per_file)

    @property
    def total_words(self) -> int:
        return sum(a.ref_len for _, a in self.per_file)

    @property
    def wer(self) -> float:
        tw = self.total_words
        return self.total_errors / tw if tw else 0.0

    @property
    def substitutions(self) -> int:
        return sum(a.substitutions for _, a in self.per_file)

    @property
    def deletions(self) -> int:
        return sum(a.deletions for _, a in self.per_file)

    @property
    def insertions(self) -> int:
        return sum(a.insertions for _, a in self.per_file)


def corpus_wer(pairs: list[tuple[str, str, str]]) -> CorpusResult:
    """pairs: list of (file_id, hypothesis_text, reference_text). Aggregates by summing edits/words, never by
    averaging each file's own WER (a corpus of mixed-length clips would let short clips dominate otherwise)."""
    r = CorpusResult()
    for file_id, hyp, ref in pairs:
        r.per_file.append((file_id, align(normalize(hyp), normalize(ref))))
    return r


def bootstrap_ci(result: CorpusResult, n_resamples: int = 1000, seed: int = 0) -> tuple[float, float]:
    """Percentile bootstrap CI (2.5/97.5) over files, resampling whole files with replacement. With very few files
    (as in the smoke test) this interval is wide and not a meaningful accuracy claim -- report file count alongside
    any CI, per the study plan ("small cells are visible and not hidden")."""
    rng = random.Random(seed)
    n = len(result.per_file)
    if n == 0:
        return (0.0, 0.0)
    samples = []
    for _ in range(n_resamples):
        picks = [result.per_file[rng.randrange(n)] for _ in range(n)]
        errors = sum(a.errors for _, a in picks)
        words = sum(a.ref_len for _, a in picks)
        samples.append(errors / words if words else 0.0)
    samples.sort()
    lo = samples[int(0.025 * n_resamples)]
    hi = samples[min(int(0.975 * n_resamples), n_resamples - 1)]
    return (lo, hi)


def report(result: CorpusResult) -> str:
    lines = [f"corpus WER: {result.wer:.4f}  (S={result.substitutions} D={result.deletions} I={result.insertions} N={result.total_words}, {len(result.per_file)} file(s))"]
    if len(result.per_file) >= 2:
        lo, hi = bootstrap_ci(result)
        lines.append(f"bootstrap 95% CI: [{lo:.4f}, {hi:.4f}]  (n={len(result.per_file)} files -- wide/not meaningful below ~20-30 files)")
    for file_id, a in result.per_file:
        lines.append(f"  {file_id}: WER={a.wer:.4f}  S={a.substitutions} D={a.deletions} I={a.insertions} N={a.ref_len}")
    return "\n".join(lines)
