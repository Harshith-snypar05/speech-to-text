"""Detects Canary output that leaked prompt instructions, added meta-commentary, or is otherwise unusable --
checked before the existing word-similarity/punctuation gates in refine_text(). Zero model dependency: pure
string/regex matching over already-generated text, same testing posture as core/refine_config.py.

Background (2026-12-09, docs/validation/CANARY_REFINEMENT_DESIGN.md and the same-day pilot rerun): giving Canary
the live Parakeet text in its prompt (to turn blind re-transcription into correction) caused 52/72 completions to
echo a paraphrased copy of the instruction text back as part of the "transcription" -- e.g. "...Listen and
produce a corrected version, fix only misrecognitions, keep every word that is correct, preserve names,
acronyms and technical terms exactly as spoken...". The existing word-similarity gate already rejected all of
these correctly (confirmed: 0 leaked outputs were accepted), but detection there is incidental -- a long,
dissimilar candidate just happens to fail length/similarity. This module makes the real failure mode explicit
and independently testable, and triggers before that gate so a rejection reason is always named.

Conservative by design: only triggers on multi-word phrases distinctive to an instruction/refinement framing,
never on a single shared word a real utterance could plausibly contain. "names", "correct", "output" or
"transcript" said alone in ordinary speech must never trigger this -- only a specific multi-word phrase like
"preserve names" or "output only the corrected transcript" does. If this list needs tuning after seeing more
real output, extend it; do not loosen it to single-word matches.
"""
from __future__ import annotations

import re

# Multi-word phrases drawn from canary_worker.py's prompt text (both the current, shortened prompt and the
# 2026-12-09 prompt that produced the leaks) plus phrasing observed verbatim in that pilot's logs. Checked as a
# substring match on lowercased, whitespace-normalized text, so an embedded or partial echo (not just a full
# repeat) is still caught -- e.g. only "preserve names" leaking, with the rest of the instruction trimmed by the
# model, still matches.
LEAK_PHRASES = (
    # from _REFINE_PROMPT_V1_LEAKY (asr_worker/canary_worker.py), the prompt that caused the 2026-12-09 leaks
    "listen and produce",
    "produce a corrected version",
    "produce the corrected",
    "fix only misrecognitions",
    "fix only recognition errors",
    "keep every word that is",
    "preserve names",
    "preserve names, acronyms",
    "acronyms and technical terms",
    "exactly as spoken",
    "standard punctuation and sentence boundaries",
    "add standard punctuation",
    "do not add information",
    "isn't in the audio",
    "rough transcript of the following audio",
    "rough transcript:",
    "correction instructions",
    # from _REFINE_PROMPT (current, shortened) and build_prompt_two_turn -- verified 0 false-positive hits
    # against all 6,656 real Svarah reference transcripts (text-only check, 2026-12-09)
    "fix errors in",
    "keep correct words",
    "keep already-correct words",
    "correct recognition errors",
    "add punctuation",
    "output only the corrected transcript",
    "output only",
    "no other text",
    "nothing else",
    "no explanations",
    "no repeated instructions",
    "corrected version",
)

# Leading-position framings a generic instruction-following model might add even without leaking the literal
# instruction text -- checked only against the START of the candidate (not anywhere in it), so genuine speech
# that happens to discuss, say, a transcript later in the utterance is never penalized for that later content.
_PREAMBLE_PATTERNS = [
    re.compile(p, re.IGNORECASE) for p in (
        r"^\s*here\s+(is|are)\s+the\s+corrected",
        r"^\s*here'?s\s+the\s+corrected",
        r"^\s*the\s+corrected\s+(version|transcript)\s+is",
        r"^\s*corrected\s+transcript\s*:",
        r"^\s*transcription\s*:",
        r"^\s*transcript\s*:",
        r"^\s*sure[,.]",
        r"^\s*certainly[,.]",
        r"^\s*of\s+course[,.]",
    )
]

_MIN_ALPHA_CHARS = 2  # below this, there's no real word content to call "speech" at all


def detect_instruction_leakage(candidate: str) -> str | None:
    """Returns a short, specific reason string if `candidate` looks like leaked prompt instructions, an
    explanatory preamble, or malformed/empty output -- or None if it looks like plain spoken content with no
    detected issue. This function knows nothing about the live/original text or word-level similarity; the
    existing similarity and punctuation gates in refiner.refine_text still run independently and are not
    replaced by this check."""
    text = (candidate or "").strip()
    if not text:
        return "empty_output"
    if sum(1 for ch in text if ch.isalpha()) < _MIN_ALPHA_CHARS:
        return "malformed_output"

    lowered = " ".join(text.lower().split())
    for phrase in LEAK_PHRASES:
        if phrase in lowered:
            return f"leaked_phrase:{phrase}"

    for pattern in _PREAMBLE_PATTERNS:
        if pattern.search(text):
            return "preamble_detected"

    return None
