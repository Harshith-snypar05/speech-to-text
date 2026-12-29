"""Second-pass refinement: acceptance guard, bounded queue, failure isolation, store update, wire format."""
import asyncio
import json
import tempfile
from pathlib import Path

from core import refiner as R
from core.protocol import refine_message


def test_accept_punctuation_and_case_fix():
    assert R.accept("hello can you hear me", "Hello, can you hear me?")


def test_reject_identical_empty_hallucinated_and_truncated():
    assert not R.accept("hello can you hear me", "hello can you hear me")
    assert not R.accept("hello can you hear me", "")
    assert not R.accept("hello can you hear me", "thank you for watching see you next time")
    assert not R.accept("one two three four five six", "one")
    assert not R.accept("one two three", "one two three four five six seven eight")


def test_refine_message_has_no_text_key():
    m = refine_message(3, "a b", "A, b.")
    assert "text" not in m and m["type"] == "refine" and m["seq"] == 3


def test_identical_words_restores_live_punctuation_when_candidate_strips_it():
    # the regression this whole change targets: Canary returning the right words with no punctuation at all
    # must not win outright over a live final that already had sentence structure.
    live = "Doing nothing, getting idle and staying at home."
    candidate = "doing nothing getting idle and staying at home"
    result = R.refine_text(live, candidate)
    assert result == "doing nothing, getting idle and staying at home."


def test_identical_words_keeps_candidate_added_punctuation():
    # a mark the live text lacked but the candidate justifiably added is a real correction, not noise -- kept.
    assert R.refine_text("can i get my order delivered", "Can I get my order delivered?") == \
        "Can I get my order delivered?"


def test_identical_words_fillers_in_live_text_dont_break_alignment():
    # live text can contain disfluencies Parakeet left in; Canary's own output already has them stripped
    # (canary_worker.py's _FILLER). Position alignment must survive that length mismatch.
    live = "uh with this plan, uh the poor people get a home"
    candidate = "with this plan the poor people get a home"
    result = R.refine_text(live, candidate)
    assert result == "with this plan, the poor people get a home"


def test_fuzzy_match_rejects_when_punctuation_collapses():
    # word-level similarity alone would have accepted this (a real correction + a few word changes); the
    # punctuation-collapse check must still reject it since positions aren't reliably alignable here.
    live = "Discrimination is also a big issue in schools, and colleges."
    candidate = "discrimination is also an issue in schools and colleges"
    assert R.refine_text(live, candidate) is None


def test_fuzzy_match_accepts_when_punctuation_preserved():
    live = "Discrimination is also a big issue in schools, and colleges."
    candidate = "Discrimination is also an issue in schools, and colleges."
    assert R.refine_text(live, candidate) == candidate


def test_restore_punctuation_falls_back_when_token_counts_mismatch():
    # defensive path: if somehow called where counts don't line up, don't corrupt the candidate -- return it as-is
    assert R.restore_punctuation("a b c", "x y") == "x y"


class TestShortUtteranceTerminalPunctuationSafeguard:
    """2026-12-09: real pilot cases ("Last"->"Last.", "Visual"->"Visual.", "Zamp"->"Zamp.") where Canary
    invented a terminal period on an isolated-word/short-fragment utterance. See the safeguard's own docstring
    in core/refiner.py (restore_punctuation) for the exact, narrow scope: only an ADDED PERIOD, only at the
    FINAL position, only when the live text had no mark there at all, only at or below
    SHORT_UTTERANCE_WORD_THRESHOLD words."""

    # 1. isolated single words -- the exact real-pilot failure cases
    def test_isolated_single_word_period_suppressed(self):
        assert R.restore_punctuation("Last", "Last.") == "Last"
        assert R.restore_punctuation("Visual", "Visual.") == "Visual"
        assert R.restore_punctuation("Zamp", "Zamp.") == "Zamp"

    # 2. short incomplete phrases (multi-word, still at/under the threshold) -- same suppression
    def test_short_incomplete_phrase_period_suppressed(self):
        assert R.restore_punctuation("thank you", "Thank you.") == "Thank you"
        assert R.restore_punctuation("not yet", "Not yet.") == "Not yet"

    # 3. complete short sentences -- a genuine question/exclamation must NOT be suppressed, only the period bias
    def test_complete_short_sentence_question_and_exclamation_preserved(self):
        assert R.restore_punctuation("who is this", "Who is this?") == "Who is this?"
        assert R.restore_punctuation("watch out", "Watch out!") == "Watch out!"

    # 3b. a short utterance that already HAD a period (correcting a wrong mark, not inventing from nothing) --
    # must still be allowed through; the safeguard only blocks adding a period where none existed.
    def test_short_utterance_existing_period_can_still_be_corrected(self):
        assert R.restore_punctuation("ok.", "OK!") == "OK!"

    # 4. longer sentences -- normal punctuation correction, including periods, is unaffected
    def test_longer_sentence_period_addition_unaffected(self):
        live = "that is a very long and complete sentence with plenty of words in it"
        candidate = "That is a very long and complete sentence with plenty of words in it."
        assert R.restore_punctuation(live, candidate) == candidate

    # mid-utterance marks on a short utterance are never touched by this safeguard (only the final position is)
    def test_short_utterance_mid_comma_unaffected(self):
        assert R.restore_punctuation("yes sir", "Yes, sir") == "Yes, sir"


class FakeStream:
    def __init__(self, text, fail=False, delay=0.0):
        self.text, self.fail, self.delay = text, fail, delay

    async def send_audio(self, pcm):
        pass

    async def flush(self):
        pass

    async def events(self):
        await asyncio.sleep(self.delay)
        if self.fail:
            raise ConnectionError("worker down")
        yield {"type": "partial", "text": "x"}
        yield {"type": "final", "text": self.text}

    async def close(self):
        pass


class FakeEngine:
    def __init__(self, **kw):
        self.kw = kw
        self.last_original_text = None

    async def open_stream(self, original_text=None):
        self.last_original_text = original_text
        return FakeStream(**self.kw)


PCM = b"\x01\x00" * R.SAMPLE_RATE  # 1 s


def _collect():
    got = []

    async def on(x):
        got.append(x)

    return got, on


def test_submit_passes_original_text_to_engine():
    # 2026-12-09: the whole point of the prompt change in canary_worker.py is that the worker now receives the
    # live text alongside the audio -- confirm the relay side actually threads it through to open_stream().
    async def go():
        engine = FakeEngine(text="Hello there.")
        r = R.Refiner(engine)
        _, on = _collect()
        r.submit(PCM, "hello there", on)
        await asyncio.gather(*r._tasks)
        return engine.last_original_text
    assert asyncio.run(go()) == "hello there"


def test_applies_accepted_refinement():
    async def go():
        r = R.Refiner(FakeEngine(text="Hello, can you hear me?"))
        got, on = _collect()
        assert r.submit(PCM, "hello can you hear me", on)
        await asyncio.gather(*r._tasks)
        return got, r.stats
    got, stats = asyncio.run(go())
    assert got == ["Hello, can you hear me?"] and stats["applied"] == 1


def test_failure_keeps_live_text_and_counts():
    async def go():
        r = R.Refiner(FakeEngine(text="", fail=True))
        got, on = _collect()
        r.submit(PCM, "hello there", on)
        await asyncio.gather(*r._tasks)
        return got, r.stats, r._pending
    got, stats, pending = asyncio.run(go())
    assert got == [] and stats["failed"] == 1 and pending == 0


def test_timeout_keeps_live_text():
    async def go():
        r = R.Refiner(FakeEngine(text="Hello there.", delay=2), timeout=0.1)
        got, on = _collect()
        r.submit(PCM, "hello there", on)
        await asyncio.gather(*r._tasks)
        return got, r.stats
    got, stats = asyncio.run(go())
    assert got == [] and stats["failed"] == 1


def test_queue_is_bounded_and_short_audio_skipped():
    async def go():
        r = R.Refiner(FakeEngine(text="Hello there.", delay=0.2), max_pending=2)
        _, on = _collect()
        ok = [r.submit(PCM, "hello there", on) for _ in range(4)]
        short = r.submit(b"\x00\x00" * 100, "hello there", on)
        await asyncio.gather(*r._tasks)
        return ok, short, r.stats
    ok, short, stats = asyncio.run(go())
    assert ok == [True, True, False, False] and short is False and stats["dropped"] == 2


def test_job_id_and_outcome_appear_in_log_for_applied_change():
    # 2026-12-09: a pilot/diagnostic client that knows its own job_id can now distinguish "changed" from
    # "unchanged" from "failed" by reading the log file -- this is what makes that reconciliation possible.
    async def go(log_path):
        r = R.Refiner(FakeEngine(text="Hello, can you hear me?"), log_path=log_path)
        _, on = _collect()
        r.submit(PCM, "hello can you hear me", on, job_id="sess-1:0")
        await asyncio.gather(*r._tasks)
    with tempfile.TemporaryDirectory() as d:
        log_path = Path(d) / "refine.jsonl"
        asyncio.run(go(str(log_path)))
        lines = [json.loads(l) for l in log_path.read_text().splitlines()]
    assert len(lines) == 1
    assert lines[0]["job_id"] == "sess-1:0"
    assert lines[0]["outcome"] == "changed"


def test_unchanged_outcome_logged_distinctly_from_changed():
    async def go(log_path):
        r = R.Refiner(FakeEngine(text="hello there"), log_path=log_path)  # identical to the live text
        _, on = _collect()
        r.submit(PCM, "hello there", on, job_id="sess-2:0")
        await asyncio.gather(*r._tasks)
        return r.stats
    with tempfile.TemporaryDirectory() as d:
        log_path = Path(d) / "refine.jsonl"
        stats = asyncio.run(go(str(log_path)))
        lines = [json.loads(l) for l in log_path.read_text().splitlines()]
    assert lines[0]["outcome"] == "unchanged"
    assert stats["unchanged"] == 1


def test_failure_is_now_logged_with_failed_outcome():
    # 2026-12-09: failures used to never reach the log at all -- indistinguishable from a job that was never
    # submitted. A reconciliation script must be able to tell these apart, so failures are logged too now.
    async def go(log_path):
        r = R.Refiner(FakeEngine(text="", fail=True), log_path=log_path)
        _, on = _collect()
        r.submit(PCM, "hello there", on, job_id="sess-3:0")
        await asyncio.gather(*r._tasks)
    with tempfile.TemporaryDirectory() as d:
        log_path = Path(d) / "refine.jsonl"
        asyncio.run(go(str(log_path)))
        lines = [json.loads(l) for l in log_path.read_text().splitlines()]
    assert len(lines) == 1
    assert lines[0]["outcome"] == "failed"
    assert lines[0]["job_id"] == "sess-3:0"
    assert lines[0]["shown"] is None


def test_job_id_defaults_to_none_for_existing_callers():
    # production call sites (core/speaker_session.py, core/streaming_session.py) that don't pass job_id must
    # keep working exactly as before -- this is purely additive.
    async def go():
        r = R.Refiner(FakeEngine(text="Hello, can you hear me?"))
        got, on = _collect()
        r.submit(PCM, "hello can you hear me", on)  # no job_id
        await asyncio.gather(*r._tasks)
        return got, r.stats
    got, stats = asyncio.run(go())
    assert got == ["Hello, can you hear me?"] and stats["applied"] == 1


def test_store_update_only_when_line_unchanged(monkeypatch):
    from core import transcript_store as ts

    class NoMirror:
        record_event = staticmethod(lambda *a: None)
        refine_event = staticmethod(lambda *a: None)
        is_blocked = staticmethod(lambda *a: False)   # the store asks the mirror whether the owning account is gone

    monkeypatch.setattr(ts, "mongo_mirror", NoMirror)
    sid = "refine_test_session_unit"
    ts._conn.execute("DELETE FROM transcript_events WHERE session_id = ?", (sid,))
    s0 = ts.record_event(sid, "hello there")
    s1 = ts.record_event(sid, "how are you")
    assert (s0, s1) == (0, 1)
    assert ts.update_event(sid, 0, "hello there", "Hello there.")
    assert not ts.update_event(sid, 0, "hello there", "Other")  # line already replaced
    assert ts.get_history(sid) == ["Hello there.", "how are you"]
    ts._conn.execute("DELETE FROM transcript_events WHERE session_id = ?", (sid,))
    ts._conn.commit()
