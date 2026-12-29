"""Second-pass text refinement of finalized EOU utterances (staging).

The live path (EOU model -> partial/final messages) is never touched or awaited. After a final has been sent, the
utterance's audio (and, for engines that accept it -- see StreamingWorkerEngine.open_stream's original_text param --
the live text itself) is replayed through a *separate* streaming worker process; if its text is a sane improvement
the stored transcript line is replaced and a `refine` message is broadcast so clients swap the line in place.

Safety rules: the live final is always kept unless the refinement arrives in time and passes `accept()`; a bounded number
of jobs is queued and extra jobs are dropped (never delayed behind the live path); every failure leaves the EOU text.
This module's name and comments originally referred to a Nemotron ASR worker (audio in, text out, no text input) --
Canary-Qwen is now the configured engine and, unlike that original design, is given the live text as part of its
prompt (asr_worker/canary_worker.py) so it can correct rather than blindly re-transcribe.

2026-12-09 punctuation-preservation note (see docs/validation/CANARY_REFINEMENT_DESIGN.md sections 2 and 6): the
accept gate below used to compare only normalized words, so a candidate that stripped all punctuation passed
identically to one that preserved it -- confirmed by pilot measurement (punctuation F1 0.6667 -> 0.0714 on
accepted refinements). Two changes close that gap, deliberately not via a crude "reject if fewer marks" rule
(owner correction): on the identical-words path, `restore_punctuation` keeps the live text's punctuation at each
word position unless the candidate added a mark the live text didn't have (a plausible correction); on the
fuzzy-match path, where word positions aren't guaranteed to line up, a candidate that lost more than half the
live text's punctuation marks is rejected outright, since splicing isn't safe there. Both are heuristics, not a
semantic "which punctuation is actually correct" judgment -- there's no signal available from this pipeline
(e.g. a confidence score) to do better than "prefer the live text unless the candidate strictly added something."

2026-12-09 instruction-leakage note: that same pilot found Canary echoing a paraphrase of its own prompt
instructions back as "transcribed" text in 52/72 completions (docs/validation/CANARY_REFINEMENT_DESIGN.md). The
existing similarity gate already rejected every one of those (a long, instruction-shaped candidate is never
similar enough to the live text), but only incidentally. `refine_text` now calls
`refine_leakage.detect_instruction_leakage` first and rejects explicitly, with a named reason, before either the
identical-words or fuzzy-match path runs -- defense in depth, not a replacement for the similarity/punctuation
checks below, which still run unchanged for anything that passes this gate.
"""
import asyncio
import difflib
import json
import logging
import re
import time

from .refine_leakage import detect_instruction_leakage

from .config import SAMPLE_RATE
from .numbers import to_digits

logger = logging.getLogger(__name__)

MIN_UTTERANCE_SECONDS = 0.5
CHUNK_BYTES = SAMPLE_RATE * 2  # 1 s of PCM16 per websocket message
_WORD = re.compile(r"[a-z0-9']+")
_FILLERS = {"uh", "um", "uhm", "er", "erm", "ah", "hmm", "mm"}
MAX_LEN_DRIFT = 0.25      # refined may be at most 25% longer/shorter (in words) than the live text
MIN_SIMILARITY = 0.8      # word-level similarity of the two texts
MIN_WORDS_TO_CHANGE_WORDS = 4  # shorter utterances may only change case, punctuation, digits and fillers

_SCORED_PUNCT = {",", ".", "!", "?"}
_SURFACE_TOKEN = re.compile(r"[A-Za-z0-9']+[,.!?]?")


def _mark_of(token: str) -> str:
    return token[-1] if token and token[-1] in _SCORED_PUNCT else ""


def _word_of(token: str) -> str:
    return token[:-1] if _mark_of(token) else token


def _split_surface(text: str) -> list[str]:
    return _SURFACE_TOKEN.findall(text)


# 2026-12-09 terminal-punctuation safeguard (docs/validation/CANARY_REFINEMENT_DESIGN.md and the pilot that found
# Canary appending an unwarranted period to short/fragment utterances -- e.g. "Last" -> "Last.", "Visual" ->
# "Visual.", even isolated single words with zero sentence context; 4 of 6 occurrences across 45 pilot clips
# were exactly-one-word utterances, and every observed occurrence was specifically a PERIOD). At or below this
# many words, a *period* the candidate added at the FINAL position that the live text didn't already have
# there is not trusted -- a fragment's completeness can't be confirmed from text alone, so the conservative
# default is not inventing it. A question mark or exclamation point is NOT suppressed here even in the same
# position: those carry a more specific, deliberate signal (interrogative/exclamatory framing) than a period's
# generic "sentence is over" default, and the pilot never observed either being spuriously invented -- only the
# period showed this bias. Deliberately NOT a blanket "strip punctuation from short utterances" rule (owner
# caution: word count alone isn't a perfect indicator, and a short utterance CAN genuinely be complete) -- this
# only ever suppresses an *added period*, only at the *final* position, only when the live text had *no mark at
# all* there already; replacing an existing wrong mark, any non-final position, non-period marks, and anything
# above this threshold are all unaffected.
SHORT_UTTERANCE_WORD_THRESHOLD = 3


def restore_punctuation(original: str, candidate: str) -> str:
    """Only safe to call where the word sequences are known to match (the `a == b` path in refine_text, which
    compares with fillers already dropped on both sides). Patches punctuation only -- never rewrites or drops a
    word, including a filler the candidate itself already contains (test_guard_accepts_formatting_and_number_fixes
    requires a candidate's own "uh" to survive verbatim). Original's fillers are excluded only from the
    *alignment count*, not reintroduced into the output -- the candidate's own token list, fillers and all, is
    what gets returned, with punctuation marks patched in at the non-filler positions. The mark at each matched
    position is candidate's if it added one the original lacked, else original's -- EXCEPT a newly-added PERIOD
    at the final position of a short utterance (SHORT_UTTERANCE_WORD_THRESHOLD, see above), which is dropped
    instead; added question marks/exclamation points are never suppressed, at any length. Falls back to
    `candidate` unchanged if the non-filler counts don't actually line up (defensive; the only caller already
    guarantees they should)."""
    orig_tokens = [t for t in _split_surface(original) if _word_of(t).lower() not in _FILLERS]
    cand_tokens = _split_surface(candidate)
    cand_positions = [i for i, t in enumerate(cand_tokens) if _word_of(t).lower() not in _FILLERS]
    if len(orig_tokens) != len(cand_positions):
        return candidate
    out = list(cand_tokens)
    is_short = len(orig_tokens) <= SHORT_UTTERANCE_WORD_THRESHOLD
    last_idx = len(orig_tokens) - 1
    for idx, (o, pos) in enumerate(zip(orig_tokens, cand_positions)):
        c = cand_tokens[pos]
        orig_mark, cand_mark = _mark_of(o), _mark_of(c)
        if is_short and idx == last_idx and not orig_mark and cand_mark == ".":
            mark = ""  # don't trust an invented terminal PERIOD on a short/fragment utterance (? and ! kept)
        else:
            mark = cand_mark or orig_mark
        out[pos] = _word_of(c) + mark
    return " ".join(out)


def _punct_count(text: str) -> int:
    return sum(1 for ch in text if ch in _SCORED_PUNCT)


def _punctuation_collapsed(original: str, candidate: str) -> bool:
    """True if candidate kept less than half of original's scored punctuation marks. Only meaningful (and only
    called) on the fuzzy-match path, where word positions can shift and a precise splice isn't safe -- this is a
    coarser, reject-only check for that path specifically, not a replacement for restore_punctuation."""
    orig_n = _punct_count(original)
    return orig_n > 0 and _punct_count(candidate) < orig_n / 2


def _words(text: str) -> list[str]:
    """Comparison form: digits instead of spoken numbers, lowercase, no punctuation, no filler words."""
    return [w for w in _WORD.findall(to_digits(text).lower()) if w not in _FILLERS]


def refine_text(original: str, refined: str) -> str | None:
    """The text to show instead of `original`, or None to keep the live text.

    Numbers are written as digits. The refinement is applied only if it is a plausible re-transcription:
    - it doesn't look like leaked prompt instructions, a preamble, or empty/malformed output
      (refine_leakage.detect_instruction_leakage), checked first and independent of the word-level checks below;
    - same words once case, punctuation, fillers and number format are ignored -- original's punctuation is kept
      at each word position unless the candidate justifiably added a mark the original lacked (restore_punctuation),
      rather than letting a punctuation-stripped candidate win outright; or
    - for utterances of 4+ words: word count within 25% and word-level similarity of at least 0.8, provided the
      candidate didn't collapse the original's punctuation (word positions aren't guaranteed to align here, so a
      precise splice isn't attempted -- a punctuation-collapsed candidate on this path is rejected, not repaired).
    A result that is empty, identical to the live text, a different sentence, or a short utterance with changed words
    is rejected."""
    if detect_instruction_leakage(refined) is not None:
        return None
    final = to_digits((refined or "").strip())
    if not final or final == original.strip():
        return None
    a, b = _words(original), _words(final)
    if not a or not b:
        return None
    if a == b:
        return restore_punctuation(original, final)
    if len(a) < MIN_WORDS_TO_CHANGE_WORDS:
        return None
    if not (1 - MAX_LEN_DRIFT) <= len(b) / len(a) <= 1 / (1 - MAX_LEN_DRIFT):
        return None
    if difflib.SequenceMatcher(None, a, b).ratio() < MIN_SIMILARITY:
        return None
    if _punctuation_collapsed(original, final):
        return None
    return final


def accept(original: str, refined: str) -> bool:
    return refine_text(original, refined) is not None


class Refiner:
    def __init__(self, engine, max_pending: int = 6, concurrency: int = 1, timeout: float = 20.0, log_path: str | None = None):
        self.engine = engine
        self.max_pending = max_pending
        self.timeout = timeout
        self.log_path = log_path
        self._sem = asyncio.Semaphore(concurrency)
        self._pending = 0
        self._tasks: set[asyncio.Task] = set()
        self.stats = {"submitted": 0, "applied": 0, "unchanged": 0, "rejected": 0, "dropped": 0, "failed": 0}

    def submit(self, pcm: bytes, original: str, on_refined, job_id: str | None = None) -> bool:
        """Queue a job and return at once. `on_refined(refined_text)` is awaited only when the result is accepted.

        job_id (2026-12-09): opt-in correlation string for the log file (core/refiner.py's _log), e.g.
        "{session_id}:{store_seq}". Existing callers that don't pass it are unaffected -- defaults to None, and
        _log still writes a line either way. Added to let an external client that knows its own session_id and
        can count its own finals (0-indexed, matching transcript_store's store_seq assignment order) look up
        exactly what happened to each final after a run, including the "completed, no change needed" outcome a
        pure wire-protocol client cannot otherwise distinguish from "never responded" -- see
        docs/validation/CANARY_REFINEMENT_DESIGN.md and the 2026-12-09 pilot rerun that this was built to
        diagnose correctly."""
        if len(pcm) < MIN_UTTERANCE_SECONDS * SAMPLE_RATE * 2:
            return False
        if self._pending >= self.max_pending:
            self.stats["dropped"] += 1
            return False
        self._pending += 1
        self.stats["submitted"] += 1
        task = asyncio.create_task(self._run(pcm, original, on_refined, job_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return True

    async def _recognize(self, pcm: bytes, original: str) -> str:
        stream = await self.engine.open_stream(original_text=original)
        try:
            for i in range(0, len(pcm), CHUNK_BYTES):
                await stream.send_audio(pcm[i:i + CHUNK_BYTES])
            await stream.flush()
            async for ev in stream.events():
                if ev.get("type") == "final":
                    return (ev.get("text") or "").strip()
                if ev.get("type") == "error":
                    raise RuntimeError(ev.get("detail"))
            return ""
        finally:
            await stream.close()

    async def _run(self, pcm: bytes, original: str, on_refined, job_id: str | None = None):
        t0 = time.monotonic()
        try:
            async with self._sem:
                refined = await asyncio.wait_for(self._recognize(pcm, original), self.timeout)
            final = refine_text(original, refined)
            if final is not None:
                outcome = "changed"
            elif to_digits(refined.strip()) == original.strip():
                outcome = "unchanged"
            else:
                outcome = "rejected"
            self._log(original, refined, final, time.monotonic() - t0, len(pcm) / (SAMPLE_RATE * 2), outcome, job_id)
            if outcome == "changed":
                await on_refined(final)
            self.stats[{"changed": "applied", "unchanged": "unchanged", "rejected": "rejected"}[outcome]] += 1
        except Exception as e:  # any failure keeps the live EOU text
            self.stats["failed"] += 1
            logger.warning("refinement skipped: %s", type(e).__name__)
            # 2026-12-09: failures used to never reach _log at all -- indistinguishable, from a diagnostic log
            # reader's perspective, from a job that was never submitted. Logged now (refined/final both None,
            # outcome="failed") so a post-hoc reconciliation (e.g. a pilot script correlating by job_id) can
            # tell "Canary genuinely failed/timed out" apart from "this job_id was never submitted at all."
            self._log(original, None, None, time.monotonic() - t0, len(pcm) / (SAMPLE_RATE * 2), "failed", job_id)
        finally:
            self._pending -= 1

    def _log(self, original, refined, final, took, audio_s, outcome: str, job_id: str | None):
        if not self.log_path:
            return
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": round(time.time(), 3), "audio_s": round(audio_s, 2), "took_s": round(took, 3),
                                    "job_id": job_id, "outcome": outcome, "accepted": final is not None,
                                    "eou": original, "nemotron": refined, "shown": final}) + "\n")
        except OSError:
            pass
