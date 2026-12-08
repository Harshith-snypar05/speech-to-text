import asyncio
import json

import core.speaker_session as speaker_session_module
import core.transcript_store as transcript_store
from core.audio_processor import UtteranceBuffer
from core.session_manager import SessionRegistry
from core.speaker_session import run_speaker_session

from .conftest import FakeEngine, FakeWebSocket, make_speech_chunk


def _buf(**overrides):
    defaults = dict(
        sample_rate=16000, bytes_per_sample=2, silence_rms_threshold=0.01,
        silence_hang_seconds=0.3, min_utterance_seconds=0.2, max_utterance_seconds=8.0,
    )
    defaults.update(overrides)
    return UtteranceBuffer(**defaults)


async def _run_until_done(ws, session_id, engine, buf, registry):
    task = asyncio.create_task(run_speaker_session(ws, session_id, engine, buf, registry))
    await asyncio.sleep(0.02)
    return task


def _sent_payloads(ws):
    return [json.loads(m) for m in ws.sent]


async def test_pause_triggered_final_flush_sends_final_message():
    ws = FakeWebSocket()
    engine = FakeEngine(final_text="ask not what your country can do for you")
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "speakertest1", engine, buf, registry)

    for _ in range(3):  # 0.3s speech, above min_utterance_seconds
        ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
        await asyncio.sleep(0.01)
    for _ in range(4):  # 0.4s silence, above silence_hang_seconds
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)

    payloads = _sent_payloads(ws)
    finals = [p for p in payloads if p.get("partial") is False]
    assert len(finals) == 1
    assert finals[0]["text"] == "ask not what your country can do for you"
    assert len(engine.final_calls) == 1

    ws.disconnect()
    await task


async def test_disconnect_with_pending_utterance_still_flushes():
    """The core Phase 1 fix: speech in progress, no pause yet, then an
    abrupt disconnect -- the final must still be computed and sent (to
    any viewers) rather than silently dropped."""
    ws = FakeWebSocket()
    engine = FakeEngine(final_text="the last thing said before disconnecting")
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "disconnecttest1", engine, buf, registry)

    for _ in range(3):
        ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
        await asyncio.sleep(0.01)
    # No trailing silence -- disconnect immediately mid-utterance.
    ws.disconnect()
    await task

    assert len(engine.final_calls) == 1, "final transcription must still be computed on disconnect"
    # The speaker's own socket is already closed by the time flush()
    # resolves (matches the real scenario this guards against: the relay's
    # send() swallows ConnectionClosed to the speaker itself and still
    # broadcasts to any viewers) -- what matters here is that the engine
    # call happened at all instead of being abandoned mid-flight.


async def test_malformed_audio_frame_does_not_crash_session():
    ws = FakeWebSocket()
    engine = FakeEngine()
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "malformedtest1", engine, buf, registry)

    ws.feed(b'\x01\x02\x03')  # odd length, not a multiple of 2
    await asyncio.sleep(0.02)
    # Session must still be alive and able to process a normal chunk after.
    ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
    await asyncio.sleep(0.02)
    assert not task.done(), "a malformed frame must not crash the session task"

    ws.disconnect()
    await task
    assert task.exception() is None


async def test_engine_failure_on_final_does_not_crash_session():
    ws = FakeWebSocket()
    engine = FakeEngine(raise_on_final=True)
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "enginefailtest1", engine, buf, registry)

    for _ in range(3):
        ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
        await asyncio.sleep(0.01)
    for _ in range(4):
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)

    assert not task.done(), "an engine exception must not crash the session task"
    payloads = _sent_payloads(ws)
    assert all(p.get("partial") is not False for p in payloads), "no final message should be sent when the engine raised"

    ws.disconnect()
    await task


async def test_partial_updates_sent_for_engine_that_supports_them(monkeypatch):
    monkeypatch.setattr(speaker_session_module, "PARTIAL_CYCLE_SECONDS", 0.05)
    ws = FakeWebSocket()
    engine = FakeEngine(supports_partial=True, partial_words=["hello"])
    registry = SessionRegistry()
    buf = _buf(min_utterance_seconds=0.05)
    task = await _run_until_done(ws, "partialtest1", engine, buf, registry)

    ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
    await asyncio.sleep(0.15)  # let at least one partial cycle fire

    payloads = _sent_payloads(ws)
    partials = [p for p in payloads if p.get("partial") is True]
    assert len(partials) >= 1
    assert partials[0]["text"] == "hello"

    ws.disconnect()
    await task


async def test_partial_updates_never_sent_for_engine_without_support(monkeypatch):
    monkeypatch.setattr(speaker_session_module, "PARTIAL_CYCLE_SECONDS", 0.05)
    ws = FakeWebSocket()
    engine = FakeEngine(supports_partial=False)  # whisper.cpp / openai-whisper style
    registry = SessionRegistry()
    buf = _buf(min_utterance_seconds=0.05)
    task = await _run_until_done(ws, "nopartialtest1", engine, buf, registry)

    ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
    await asyncio.sleep(0.15)

    payloads = _sent_payloads(ws)
    assert not any(p.get("partial") is True for p in payloads)
    assert len(engine.partial_calls) == 0, "transcribe_partial must never be called for a non-partial engine"

    ws.disconnect()
    await task


async def test_session_max_duration_ends_session_proactively(monkeypatch):
    monkeypatch.setattr(speaker_session_module, "SESSION_MAX_DURATION_SECONDS", 0.05)
    ws = FakeWebSocket()
    engine = FakeEngine()
    registry = SessionRegistry()
    buf = _buf()
    task = asyncio.create_task(run_speaker_session(ws, "expiretest1", engine, buf, registry))

    await asyncio.sleep(0.02)
    for _ in range(10):
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.02))
        await asyncio.sleep(0.02)

    await asyncio.wait_for(task, timeout=1.0)
    assert ws.close_code == 1000
    assert ws.close_reason == "session time limit reached"


async def test_final_utterance_is_persisted_for_later_viewer_replay():
    ws = FakeWebSocket()
    engine = FakeEngine(final_text="ask not what your country can do for you")
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "persisttest1", engine, buf, registry)

    for _ in range(3):
        ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
        await asyncio.sleep(0.01)
    for _ in range(4):
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)

    assert transcript_store.get_history("persisttest1") == ["ask not what your country can do for you"]

    ws.disconnect()
    await task
    session = transcript_store.get_session("persisttest1")
    assert session is not None and session["ended_at"] is not None


async def test_speaker_connected_and_disconnected_tracked_in_registry():
    ws = FakeWebSocket()
    engine = FakeEngine()
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "registrytest1", engine, buf, registry)
    assert "registrytest1" in registry.active_speakers

    ws.disconnect()
    await task
    assert "registrytest1" not in registry.active_speakers


# --- Utterance-loss visibility (2026-12-09, docs/validation/UTTERANCE_RELIABILITY_DESIGN.md) ---------------
# Pure-function tests for the reason-classification logic, plus a few session-level integration tests
# confirming the "unclear" event actually reaches the wire for the cases FakeEngine can drive (empty text,
# exception, not-pending) and is never sent on a successful final. No model, no audio processing beyond the
# synthetic chunks already used throughout this file.

def test_not_pending_reason_too_short_when_total_duration_below_floor():
    assert speaker_session_module._not_pending_reason(total_s=0.1, min_utterance_seconds=0.3) == "too_short"


def test_not_pending_reason_too_quiet_when_duration_sufficient_but_speech_s_was_not():
    # has_pending_utterance() already guarantees speech_s < floor by the time this is called; enough total
    # time passed, so the only explanation left is that RMS classified it as silence throughout.
    assert speaker_session_module._not_pending_reason(total_s=0.5, min_utterance_seconds=0.3) == "too_quiet"


def test_unclear_reason_map_covers_every_non_success_outcome():
    # every outcome string in the module's own _finish call sites must resolve to one of the 5 documented
    # reasons -- this guards against a future new outcome silently falling through to the "connection" default
    # without anyone noticing (not wrong, but worth being deliberate about).
    expected = {
        "dropped_expired_in_queue": "timeout",
        "dropped_timeout_running": "timeout",
        "dropped_timeout": "timeout",
        "dropped_cancelled_before_dispatch": "connection",
        "dropped_cancelled": "connection",
        "dropped_exception": "decode_failed",
        "dropped_send_exception": "connection",
        "dropped_empty_text": "decode_failed",
    }
    assert speaker_session_module._UNCLEAR_REASON_MAP == expected


async def test_too_short_utterance_sends_unclear_not_final():
    # Deliberately min_utterance_seconds > max_utterance_seconds: the only way to force a mid-session flush
    # (boundary=True) while speech_s can never reach the (unreachably high) floor is the hard time cap, which
    # fires while total_s is still well under that floor -- a real, if contrived, way to exercise this path
    # with the connection still open (checking ws.sent after disconnect() wouldn't work: disconnect closes the
    # speaker's own socket first, and send() correctly, silently drops anything sent to an already-closed
    # socket -- same reason every other test in this file checks payloads before disconnecting, not after).
    ws = FakeWebSocket()
    engine = FakeEngine()
    registry = SessionRegistry()
    buf = _buf(min_utterance_seconds=10.0, max_utterance_seconds=0.1)
    task = await _run_until_done(ws, "unclearshort1", engine, buf, registry)

    ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))  # exactly one chunk, at the cap -- one flush only
    await asyncio.sleep(0.01)

    payloads = _sent_payloads(ws)
    assert not any(p.get("partial") is False for p in payloads), "no final should be sent"
    unclear = [p for p in payloads if p.get("type") == "unclear"]
    assert unclear == [{"type": "unclear", "seq": 0, "reason": "too_short"}]

    ws.disconnect()
    await task


async def test_too_quiet_utterance_sends_unclear_not_final():
    # min_utterance_seconds stays small and comfortably below max_utterance_seconds, so the hard cap forces a
    # mid-session flush (connection still open, same reasoning as the too_short test above) once total_s
    # clears the floor -- while every chunk is quiet enough that speech_s never does.
    ws = FakeWebSocket()
    engine = FakeEngine()
    registry = SessionRegistry()
    buf = _buf(min_utterance_seconds=0.2, max_utterance_seconds=0.3)
    task = await _run_until_done(ws, "unclearquiet1", engine, buf, registry)

    for _ in range(4):  # 0.4s total, above the 0.2s floor and the 0.3s cap; every chunk below the RMS threshold
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
        await asyncio.sleep(0.01)

    payloads = _sent_payloads(ws)
    assert not any(p.get("partial") is False for p in payloads), "no final should be sent"
    unclear = [p for p in payloads if p.get("type") == "unclear"]
    assert unclear == [{"type": "unclear", "seq": 0, "reason": "too_quiet"}]

    ws.disconnect()
    await task


async def test_empty_decode_sends_unclear_with_decode_failed_reason():
    ws = FakeWebSocket()
    engine = FakeEngine(final_text="")
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "unclearempty1", engine, buf, registry)

    for _ in range(3):
        ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
        await asyncio.sleep(0.01)
    for _ in range(4):
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)

    unclear = [p for p in _sent_payloads(ws) if p.get("type") == "unclear"]
    assert unclear == [{"type": "unclear", "seq": 0, "reason": "decode_failed"}]

    ws.disconnect()
    await task


async def test_engine_exception_sends_unclear_with_decode_failed_reason():
    ws = FakeWebSocket()
    engine = FakeEngine(raise_on_final=True)
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "unclearexc1", engine, buf, registry)

    for _ in range(3):
        ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
        await asyncio.sleep(0.01)
    for _ in range(4):
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)

    unclear = [p for p in _sent_payloads(ws) if p.get("type") == "unclear"]
    assert unclear == [{"type": "unclear", "seq": 0, "reason": "decode_failed"}]

    ws.disconnect()
    await task


async def test_successful_final_never_sends_unclear():
    ws = FakeWebSocket()
    engine = FakeEngine(final_text="this decoded just fine")
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "unclearsuccess1", engine, buf, registry)

    for _ in range(3):
        ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
        await asyncio.sleep(0.01)
    for _ in range(4):
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)

    payloads = _sent_payloads(ws)
    assert not any(p.get("type") == "unclear" for p in payloads), "a successful final must never also send unclear"
    assert [p["text"] for p in payloads if p.get("partial") is False] == ["this decoded just fine"]

    ws.disconnect()
    await task


async def test_unclear_seq_matches_flush_attempt_number_across_multiple_drops():
    # two dropped utterances in the same session must get two different, increasing seq values -- a
    # reconnecting client's dedup-by-seq logic depends on this never repeating within one session.
    ws = FakeWebSocket()
    engine = FakeEngine(final_text="")
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "unclearseq1", engine, buf, registry)

    for _ in range(2):
        for _ in range(3):
            ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
            await asyncio.sleep(0.01)
        for _ in range(4):
            ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)

    unclear = [p for p in _sent_payloads(ws) if p.get("type") == "unclear"]
    assert [u["seq"] for u in unclear] == [0, 1]

    ws.disconnect()
    await task


async def test_unclear_seq_survives_an_actual_reconnect_no_collision():
    # 2026-12-08 (docs/validation/UTTERANCE_RELIABILITY_DESIGN.md): the exact collision the owner's review
    # found -- two genuinely separate connections (a disconnect, then a brand new run_speaker_session call,
    # same session_id) must NOT both report seq=0 for their respective drops. Persisted seq (via
    # transcript_store.record_unclear_event) is what makes this pass; the old in-memory flush_seq always
    # reset to 0 on every fresh connection and would fail this exact test.
    engine = FakeEngine()
    registry = SessionRegistry()
    session_id = "realreconnect1"

    ws1 = FakeWebSocket()
    buf1 = _buf(min_utterance_seconds=10.0, max_utterance_seconds=0.1)
    task1 = await _run_until_done(ws1, session_id, engine, buf1, registry)
    ws1.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
    await asyncio.sleep(0.02)
    ws1.disconnect()
    await task1

    ws2 = FakeWebSocket()
    buf2 = _buf(min_utterance_seconds=10.0, max_utterance_seconds=0.1)
    task2 = await _run_until_done(ws2, session_id, engine, buf2, registry)
    ws2.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
    await asyncio.sleep(0.02)
    ws2.disconnect()
    await task2

    seq1 = [p["seq"] for p in _sent_payloads(ws1) if p.get("type") == "unclear"]
    seq2 = [p["seq"] for p in _sent_payloads(ws2) if p.get("type") == "unclear"]
    assert seq1 == [0] and seq2 == [1], f"expected no collision across reconnect, got {seq1} then {seq2}"


async def test_clean_disconnect_with_empty_buffer_emits_no_unclear_event():
    # 2026-12-08: found while testing the reconnect fix above. The trailing flush() on disconnect always runs
    # (core/speaker_session.py's finally block), and hits the "not pending" branch even when the buffer is
    # completely empty (nothing said since the last flush -- the normal end-of-session state, not a loss).
    # Before this fix, that flush still emitted and PERSISTED an unclear event -- invisible to the live socket
    # (already closing) but newly visible to a later viewer replay as a phantom gap that never really happened.
    ws = FakeWebSocket()
    engine = FakeEngine(final_text="hello world")
    registry = SessionRegistry()
    buf = _buf()
    task = await _run_until_done(ws, "emptydisconnect1", engine, buf, registry)

    for _ in range(3):
        ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
        await asyncio.sleep(0.01)
    # exactly 3 quiet chunks (0.3s) to just cross silence_hang_seconds=0.3 -- any more would leave a genuine
    # leftover fragment in the buffer at disconnect, which IS worth reporting and isn't what this test is for.
    for _ in range(3):
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)
    # buffer is now empty (consumed by the silence-hang flush above); disconnect finds nothing left to report
    ws.disconnect()
    await task

    assert [p for p in _sent_payloads(ws) if p.get("type") == "unclear"] == []
    assert transcript_store.get_replay_events("emptydisconnect1") == [{"kind": "final", "text": "hello world"}], \
        "no phantom unclear event should be persisted for a genuinely empty trailing flush"


# --- Persistence/live-delivery decoupling (2026-12-08, owner review of 82570a6) -------------------------------
# Previously one try/except covered both the DB write and the live send -- an exception from
# record_unclear_event (anything beyond the handled "blocked" None return) silently discarded the live
# notification too, even to an otherwise-healthy websocket.

async def test_live_delivery_survives_a_persistence_exception(monkeypatch):
    ws = FakeWebSocket()
    engine = FakeEngine()
    registry = SessionRegistry()
    buf = _buf(min_utterance_seconds=10.0, max_utterance_seconds=0.1)

    def broken_record(*a, **kw):
        raise RuntimeError("simulated DB failure")
    monkeypatch.setattr(transcript_store, "record_unclear_event", broken_record)

    task = await _run_until_done(ws, "dbfail1", engine, buf, registry)
    ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
    await asyncio.sleep(0.02)

    sent = _sent_payloads(ws)
    assert sent == [{"type": "unclear", "seq": 1, "reason": "too_short"}], \
        f"live delivery must survive a persistence exception, got {sent}"

    ws.disconnect()
    await task


async def test_session_does_not_crash_when_persistence_raises(monkeypatch):
    ws = FakeWebSocket()
    engine = FakeEngine()
    registry = SessionRegistry()
    buf = _buf(min_utterance_seconds=10.0, max_utterance_seconds=0.1)

    def broken_record(*a, **kw):
        raise RuntimeError("simulated DB failure")
    monkeypatch.setattr(transcript_store, "record_unclear_event", broken_record)

    task = await _run_until_done(ws, "dbfail2", engine, buf, registry)
    ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
    await asyncio.sleep(0.02)
    assert not task.done(), "a persistence exception must not crash the session task"

    ws.disconnect()
    await task
    assert task.exception() is None


class _FakeRefiner:
    """Records submissions; `fire` runs the refined-text handler the way the real Refiner does after the second pass."""
    def __init__(self):
        self.submitted = []

    def submit(self, pcm, original, on_refined, job_id=None):
        self.submitted.append((pcm, original, on_refined, job_id))


async def test_final_is_submitted_to_refiner_and_refine_is_stored_and_sent():
    ws = FakeWebSocket()
    engine = FakeEngine(final_text="hello wrld")
    registry = SessionRegistry()
    refiner = _FakeRefiner()
    task = asyncio.create_task(run_speaker_session(ws, "refinetest1", engine, _buf(), registry, refiner=refiner))
    await asyncio.sleep(0.02)

    for _ in range(3):
        ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
        await asyncio.sleep(0.01)
    for _ in range(4):
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)

    assert len(refiner.submitted) == 1
    pcm, original, on_refined, job_id = refiner.submitted[0]
    assert original == "hello wrld" and len(pcm) > 0
    # 2026-12-09: job_id lets a diagnostic reader correlate a refine-log entry back to this exact session/seq
    assert job_id == "refinetest1:0"
    # the live final went out first, untouched
    assert [p["text"] for p in _sent_payloads(ws) if p.get("partial") is False] == ["hello wrld"]

    await on_refined("hello world")
    refines = [p for p in _sent_payloads(ws) if p.get("type") == "refine"]
    assert refines == [{"type": "refine", "seq": 0, "original": "hello wrld", "refined": "hello world"}]
    assert transcript_store.get_history("refinetest1") == ["hello world"]

    ws.disconnect()
    await task


async def test_no_refiner_means_no_refine_traffic():
    ws = FakeWebSocket()
    engine = FakeEngine(final_text="plain text")
    task = asyncio.create_task(run_speaker_session(ws, "refinetest2", engine, _buf(), SessionRegistry()))
    await asyncio.sleep(0.02)
    for _ in range(3):
        ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.1))
        await asyncio.sleep(0.01)
    for _ in range(4):
        ws.feed(make_speech_chunk(amplitude=0.001, seconds=0.1))
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)
    assert not [p for p in _sent_payloads(ws) if p.get("type") == "refine"]
    ws.disconnect()
    await task
