"""Punctuation precision/recall/F1. Separate from wer_score.py by design (user instruction: keep WER and
punctuation metrics separate, do not change the existing WER calculation or normalization) -- this file does not
import or modify anything in wer_score.py. It duplicates a small word-alignment DP rather than share one, which is
deliberate: wer_score.align() must stay exactly as reviewed and tested.

Method, stated explicitly (every choice below is a scope decision, not an invented rule):

  1. Scored marks: comma, period, question mark, exclamation mark (`SCORED_MARKS`). Semicolons, colons, quotes and
     apostrophes are out of scope for this first pass -- these four are the ones that affect sentence/clause
     boundaries and therefore transcript readability, which is the stated product question.
  2. Each word is paired with at most one trailing scored mark (`tokenize_with_punct`). Consecutive marks ("...",
     "?!") collapse to the first one found; this is a tokenizer simplification, not a claim about which mark is
     "correct" when several appear.
  3. Words are aligned the same way WER aligns them (case-insensitive, Levenshtein, same substitution cost as
     wer_score.align) so punctuation is compared at the same word positions WER would call a match.
  4. Punctuation is scored ONLY at word positions where hyp and ref already matched (`op == "match"`). Positions
     with a word substitution, deletion or insertion are excluded from punctuation scoring entirely. This is
     deliberate, not an oversight: a word error already shows up fully in WER; scoring punctuation at a position
     where the word itself is wrong would either double-penalize the same error under a different name, or let a
     correct-looking punctuation mark paper over a wrong word. Keeping them disjoint is what keeps "WER must never
     be hidden by a punctuation score" true by construction -- WER is computed with zero knowledge of this file,
     and this file only ever looks at positions WER already called correct.
  5. TP = ref and hyp agree on the same mark at a matched position (and that mark is not None). FN = ref wanted a
     mark (or a different mark) that hyp didn't produce. FP = hyp produced a mark (or a different mark) that ref
     didn't have. Both-None positions are true negatives and are not counted anywhere -- this is standard for a
     sparse positive class (most word boundaries have no punctuation) and avoids a trivially huge true-negative
     count dominating the metric.
  6. If a file (or corpus) has zero scored marks on both sides at matched positions (tp=fp=fn=0), precision/recall/
     F1 are reported as `None`, not 0.0 or 1.0. Reporting a number there would assert something was measured when
     nothing was. This is the one place this module refuses to guess rather than silently picking a convention.
     Separately: precision and recall can each be a well-defined 0.0 (not None) while F1 is still `None` -- this
     happens whenever P=R=0.0, because 2PR/(P+R) divides by zero at that point. That is correct, unavoidable
     arithmetic for the harmonic mean, not a second instance of the point-6 convention -- P and R are real
     measurements there; only their combination into one number is undefined.

Aggregation, same rule as wer_score.corpus_wer: sum tp/fp/fn across files, then compute precision/recall/F1 once --
never average per-file F1 (a corpus of mixed-length clips must not let a single short clip's F1 swing the average).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

SCORED_MARKS = {",", ".", "?", "!"}
_TOKEN_RE = re.compile(r"[A-Za-z0-9']+|[,.?!]")


def tokenize_with_punct(text: str) -> list[tuple[str, str | None]]:
    """[(lowercased_word, trailing_scored_mark_or_None), ...], in order. See module docstring point 2."""
    toks = _TOKEN_RE.findall(text)
    pairs: list[tuple[str, str | None]] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in SCORED_MARKS:
            i += 1  # stray leading/orphan punctuation with no preceding word this pass -- dropped, not scored
            continue
        word = t.lower()
        punct = None
        if i + 1 < len(toks) and toks[i + 1] in SCORED_MARKS:
            punct = toks[i + 1]
            i += 2
            while i < len(toks) and toks[i] in SCORED_MARKS:  # collapse consecutive marks to the first
                i += 1
        else:
            i += 1
        pairs.append((word, punct))
    return pairs


def _align_word_positions(hyp_pairs, ref_pairs) -> list[tuple[str, int | None, int | None]]:
    """Same Levenshtein word alignment as wer_score.align, but returns the matched (ref_idx, hyp_idx) positions
    instead of just S/D/I counts -- that's the only thing this needs that wer_score.align doesn't provide, and is
    why this is a separate small DP rather than a shared one."""
    hyp_words = [w for w, _ in hyp_pairs]
    ref_words = [w for w, _ in ref_pairs]
    n, m = len(ref_words), len(hyp_words)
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
                dp[i][j] = 1 + min(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1])

    ops: list[tuple[str, int | None, int | None]] = []
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and ref_words[i - 1] == hyp_words[j - 1]:
            ops.append(("match", i - 1, j - 1)); i, j = i - 1, j - 1
        elif i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + 1:
            ops.append(("sub", i - 1, j - 1)); i, j = i - 1, j - 1
        elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
            ops.append(("del", i - 1, None)); i -= 1
        else:
            ops.append(("ins", None, j - 1)); j -= 1
    ops.reverse()
    return ops


@dataclass
class PunctResult:
    tp: int
    fp: int
    fn: int

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if (self.tp + self.fn) else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None or (p + r) == 0:
            return None
        return 2 * p * r / (p + r)


def punct_f1(hyp_text: str, ref_text: str) -> PunctResult:
    """Single hyp/ref pair. See module docstring for the full method."""
    hp, rp = tokenize_with_punct(hyp_text), tokenize_with_punct(ref_text)
    tp = fp = fn = 0
    for op, ri, hi in _align_word_positions(hp, rp):
        if op != "match":
            continue  # word-error positions excluded from punctuation scoring -- see docstring point 4
        rpunct, hpunct = rp[ri][1], hp[hi][1]
        if rpunct == hpunct:
            if rpunct is not None:
                tp += 1
            # both None: true negative, not counted (docstring point 5)
        else:
            if rpunct is not None:
                fn += 1
            if hpunct is not None:
                fp += 1
    return PunctResult(tp, fp, fn)


@dataclass
class CorpusPunctResult:
    per_file: list[tuple[str, PunctResult]] = field(default_factory=list)

    @property
    def aggregate(self) -> PunctResult:
        return PunctResult(
            sum(r.tp for _, r in self.per_file),
            sum(r.fp for _, r in self.per_file),
            sum(r.fn for _, r in self.per_file),
        )


def corpus_punct_f1(pairs: list[tuple[str, str, str]]) -> CorpusPunctResult:
    """pairs: list of (file_id, hypothesis_text, reference_text). Aggregates by summing tp/fp/fn, same rule as
    wer_score.corpus_wer -- never by averaging per-file F1."""
    r = CorpusPunctResult()
    for file_id, hyp, ref in pairs:
        r.per_file.append((file_id, punct_f1(hyp, ref)))
    return r


def _fmt(x: float | None) -> str:
    return f"{x:.4f}" if x is not None else "undefined (no scored marks)"


def report(result: CorpusPunctResult) -> str:
    agg = result.aggregate
    lines = [f"punctuation F1: {_fmt(agg.f1)}  (P={_fmt(agg.precision)} R={_fmt(agg.recall)} "
             f"TP={agg.tp} FP={agg.fp} FN={agg.fn}, {len(result.per_file)} file(s))"]
    for file_id, r in result.per_file:
        lines.append(f"  {file_id}: F1={_fmt(r.f1)}  P={_fmt(r.precision)} R={_fmt(r.recall)} TP={r.tp} FP={r.fp} FN={r.fn}")
    return "\n".join(lines)
