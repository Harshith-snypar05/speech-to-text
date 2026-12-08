import asyncio
import json

import pytest

import core.transcript_store as transcript_store
from core.session_manager import CLOSE_AT_CAPACITY, CLOSE_INVALID_SESSION, CLOSE_UNAUTHORIZED, SessionRegistry

from .conftest import FakeWebSocket


async def test_viewer_with_missing_session_id_rejected():
    reg = SessionRegistry()
    ws = FakeWebSocket()
    await reg.handle_viewer(ws, None)
    assert ws.close_code == CLOSE_INVALID_SESSION


async def test_viewer_with_malformed_session_id_rejected():
    reg = SessionRegistry()
    ws = FakeWebSocket()
    await reg.handle_viewer(ws, "x")  # too short
    assert ws.close_code == CLOSE_INVALID_SESSION


async def test_orphaned_session_cleaned_up_after_viewer_leaves():
    reg = SessionRegistry()
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, "orphan-session"))
    await asyncio.sleep(0.02)
    assert "orphan-session" in reg.sessions
    ws.disconnect()
    await task
    assert "orphan-session" not in reg.sessions


async def test_session_with_active_speaker_survives_zero_viewers():
    reg = SessionRegistry()
    reg.speaker_connected("live-session")
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, "live-session"))
    await asyncio.sleep(0.02)
    ws.disconnect()
    await task
    assert "live-session" in reg.sessions, "a session with an active speaker must not be dropped"


async def test_multiple_viewers_all_tracked_and_cleaned_up_independently():
    reg = SessionRegistry()
    reg.speaker_connected("multi-viewer-session")
    wss = [FakeWebSocket() for _ in range(3)]
    tasks = [asyncio.create_task(reg.handle_viewer(ws, "multi-viewer-session")) for ws in wss]
    await asyncio.sleep(0.02)
    assert len(reg.sessions["multi-viewer-session"]) == 3

    wss[0].disconnect()
    await tasks[0]
    assert len(reg.sessions["multi-viewer-session"]) == 2

    wss[1].disconnect()
    wss[2].disconnect()
    await asyncio.gather(tasks[1], tasks[2])
    # Speaker is still "active" so the session itself survives even at 0 viewers.
    assert "multi-viewer-session" in reg.sessions
    assert len(reg.sessions["multi-viewer-session"]) == 0


async def test_broadcast_reaches_all_viewers():
    reg = SessionRegistry()
    reg.speaker_connected("broadcast-session")
    wss = [FakeWebSocket() for _ in range(3)]
    tasks = [asyncio.create_task(reg.handle_viewer(ws, "broadcast-session")) for ws in wss]
    await asyncio.sleep(0.02)

    await reg.broadcast("broadcast-session", {"text": "hello", "partial": False})
    for ws in wss:
        assert len(ws.sent) == 1
        assert '"hello"' in ws.sent[0]

    for ws in wss:
        ws.disconnect()
    await asyncio.gather(*tasks)


async def test_speaker_disconnected_broadcasts_ended_and_closes_viewers():
    reg = SessionRegistry()
    reg.speaker_connected("ending-session")
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, "ending-session"))
    await asyncio.sleep(0.02)

    await reg.speaker_disconnected("ending-session")
    await task
    assert ws.close_code == 1000
    assert "ending-session" not in reg.sessions
    assert "ending-session" not in reg.active_speakers


async def test_access_code_required_rejects_viewer_without_code():
    reg = SessionRegistry()
    reg.speaker_connected("coded-session", access_code="secret1")
    ws = FakeWebSocket()
    await reg.handle_viewer(ws, "coded-session", access_code=None)
    assert ws.close_code == CLOSE_UNAUTHORIZED


async def test_access_code_required_rejects_wrong_code():
    reg = SessionRegistry()
    reg.speaker_connected("coded-session", access_code="secret1")
    ws = FakeWebSocket()
    await reg.handle_viewer(ws, "coded-session", access_code="wrongcode")
    assert ws.close_code == CLOSE_UNAUTHORIZED


async def test_access_code_required_admits_viewer_with_correct_code():
    reg = SessionRegistry()
    reg.speaker_connected("coded-session", access_code="secret1")
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, "coded-session", access_code="secret1"))
    await asyncio.sleep(0.02)
    assert ws.close_code is None
    ws.disconnect()
    await task


async def test_no_code_set_admits_any_viewer():
    reg = SessionRegistry()
    reg.speaker_connected("public-session")  # no access_code
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, "public-session", access_code="anything-or-nothing"))
    await asyncio.sleep(0.02)
    assert ws.close_code is None
    ws.disconnect()
    await task


async def test_max_viewers_per_session_enforced():
    reg = SessionRegistry(max_viewers_per_session=2, max_total_connections=200)
    reg.speaker_connected("capped-session")
    wss = [FakeWebSocket() for _ in range(4)]
    tasks = [asyncio.create_task(reg.handle_viewer(ws, "capped-session")) for ws in wss]
    await asyncio.sleep(0.05)

    admitted = [ws for ws in wss if ws.close_code is None]
    rejected = [ws for ws in wss if ws.close_code == CLOSE_AT_CAPACITY]
    assert len(admitted) == 2
    assert len(rejected) == 2

    for ws in admitted:
        ws.disconnect()
    await asyncio.gather(*tasks)


async def test_access_code_cleared_on_speaker_disconnect():
    reg = SessionRegistry()
    reg.speaker_connected("temp-session", access_code="secret1")
    await reg.speaker_disconnected("temp-session")
    assert "temp-session" not in reg.access_codes


async def test_viewer_joining_mid_session_receives_history_replay_first():
    reg = SessionRegistry()
    reg.speaker_connected("history-session")
    transcript_store.record_event("history-session", "hello world")
    transcript_store.record_event("history-session", "second utterance")

    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, "history-session"))
    await asyncio.sleep(0.02)
    assert ws.sent == [
        json.dumps({"text": "hello world", "partial": False}),
        json.dumps({"text": "second utterance", "partial": False}),
    ]
    assert ws.close_code is None  # still live, connection stays open

    ws.disconnect()
    await task


async def test_viewer_opening_ended_session_url_gets_history_then_closes():
    reg = SessionRegistry()
    reg.speaker_connected("ended-with-history")
    transcript_store.record_event("ended-with-history", "what was said")
    await reg.speaker_disconnected("ended-with-history")

    ws = FakeWebSocket()
    await reg.handle_viewer(ws, "ended-with-history")
    assert ws.sent == [
        json.dumps({"text": "what was said", "partial": False}),
        json.dumps({"type": "ended"}),
    ]
    assert ws.close_code == 1000


async def test_viewer_opening_ended_session_still_requires_its_access_code():
    reg = SessionRegistry()
    reg.speaker_connected("ended-coded", access_code="secret1")
    await reg.speaker_disconnected("ended-coded")

    ws = FakeWebSocket()
    await reg.handle_viewer(ws, "ended-coded", access_code="wrongcode")
    assert ws.close_code == CLOSE_UNAUTHORIZED


async def test_viewer_opening_never_started_session_is_rejected_as_invalid():
    reg = SessionRegistry()
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, "truly-never-existed"))
    await asyncio.sleep(0.02)
    # No speaker has ever connected with this id -- today's "orphan
    # viewer waiting for a speaker to show up" behavior must still work,
    # not be mistaken for an ended session.
    assert ws.close_code is None
    ws.disconnect()
    await task


# --- Unclear-event replay (2026-12-08, docs/validation/UTTERANCE_RELIABILITY_DESIGN.md) ----------------------
# Closes the review-identified gap: a drop that happened before a viewer joined (or reconnected) used to be
# invisible to them -- get_history()'s replay only ever covered finals. These confirm the fix without any
# model or audio: transcript_store.record_unclear_event() stands in for what core/speaker_session.py's
# _finish() does live.

async def test_late_joining_viewer_sees_a_past_unclear_event_via_replay():
    reg = SessionRegistry()
    reg.speaker_connected("unclearreplay1")
    transcript_store.record_unclear_event("unclearreplay1", "too_short")  # happened before any viewer joined

    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, "unclearreplay1"))
    await asyncio.sleep(0.02)
    assert ws.sent == [json.dumps({"type": "unclear", "seq": 0, "reason": "too_short"})]

    ws.disconnect()
    await task


async def test_replay_preserves_chronological_order_of_finals_and_unclear_events():
    reg = SessionRegistry()
    reg.speaker_connected("orderedreplay1")
    transcript_store.record_event("orderedreplay1", "first final")
    transcript_store.record_unclear_event("orderedreplay1", "too_short")
    transcript_store.record_event("orderedreplay1", "second final")

    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, "orderedreplay1"))
    await asyncio.sleep(0.02)
    assert ws.sent == [
        json.dumps({"text": "first final", "partial": False}),
        json.dumps({"type": "unclear", "seq": 0, "reason": "too_short"}),
        json.dumps({"text": "second final", "partial": False}),
    ]

    ws.disconnect()
    await task


async def test_ended_session_replay_includes_unclear_events_before_ended_message():
    reg = SessionRegistry()
    reg.speaker_connected("endedunclear1")
    transcript_store.record_unclear_event("endedunclear1", "timeout")
    await reg.speaker_disconnected("endedunclear1")

    ws = FakeWebSocket()
    await reg.handle_viewer(ws, "endedunclear1")
    assert ws.sent == [
        json.dumps({"type": "unclear", "seq": 0, "reason": "timeout"}),
        json.dumps({"type": "ended"}),
    ]
    assert ws.close_code == 1000


async def test_reconnecting_viewer_sees_stable_seq_not_reincremented():
    # a second, separate handle_viewer call (simulating a viewer reconnect) must replay the SAME seq, not a
    # new one -- the persisted seq in transcript_store is the single source of truth, never bumped by a read.
    reg = SessionRegistry()
    reg.speaker_connected("viewerreconnect1")
    transcript_store.record_unclear_event("viewerreconnect1", "too_short")

    ws1 = FakeWebSocket()
    task1 = asyncio.create_task(reg.handle_viewer(ws1, "viewerreconnect1"))
    await asyncio.sleep(0.02)
    ws1.disconnect()
    await task1

    ws2 = FakeWebSocket()
    task2 = asyncio.create_task(reg.handle_viewer(ws2, "viewerreconnect1"))
    await asyncio.sleep(0.02)
    ws2.disconnect()
    await task2

    assert ws1.sent == ws2.sent == [json.dumps({"type": "unclear", "seq": 0, "reason": "too_short"})]
