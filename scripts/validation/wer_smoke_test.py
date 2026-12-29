"""Smoke test for wer_score.py, NOT a dataset accuracy study.

Uses the three real Parakeet/Canary outputs captured during the 2026-12-07 authorized Mac validation run (see
docs/validation/VALIDATION_RUN_2026-12-07_mac.md), scored against the well-known public text of this part of JFK's
1961 inaugural address. This only proves the WER scoring code above computes correctly on real hypothesis text --
it is a single, famous, English-native, clean-studio-recording clip. It says nothing about Indian-English accented
accuracy, which is what the pending Svarah baseline is for (blocked -- see that same validation-run doc).

The reference text below is widely quoted from this historical speech, not a second-reviewer-verified transcript
produced for this study (PHASE0_WER_STUDY_PLAN.md section 4 requires exactly that for any real result). Treat the
numbers this prints as "the scorer works," not "Parakeet's WER is this."

Also reports punctuation precision/recall/F1 (see punct_score.py for the full method) for the same two variants,
side by side with WER -- kept as two separate metrics per the 2026-12-08 product decision: punctuation/readability
must be visible, but must never be computed in a way that could hide a word-recognition regression. WER here is
unmodified from the original smoke test; punctuation scoring is purely additive.

Run: python3 wer_smoke_test.py
"""
from punct_score import corpus_punct_f1
from punct_score import report as punct_report
from wer_score import corpus_wer, report

REFERENCE = {
    "u1": "And so, my fellow Americans",
    "u2": "ask not",
    "u3": "what your country can do for you, ask what you can do for your country",
}

# Verbatim from the 2026-12-07 run's captured output (relay.log.err / e2e_probe.py stdout).
PARAKEET_ONLY = {
    "u1": "And so, my fellow Americans.",
    "u2": "Ask not.",
    "u3": "What your country can do for you, ask what you can do for your country.",
}
CANARY_REFINED = {
    "u1": "And so my fellow Americans.",
    "u2": "Ask not",
    "u3": "What your country can do for you ask what you can do for your country",
}

if __name__ == "__main__":
    for label, hyps in (("Parakeet only", PARAKEET_ONLY), ("Parakeet + Canary refine", CANARY_REFINED)):
        pairs = [(fid, hyps[fid], REFERENCE[fid]) for fid in REFERENCE]
        print(f"=== {label} ===")
        print(report(corpus_wer(pairs)))
        print(punct_report(corpus_punct_f1(pairs)))
        print()
