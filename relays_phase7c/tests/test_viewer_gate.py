"""Viewers are admitted only while the owner shares the session (core/viewer_gate.py), and are dropped when sharing stops.

The API is replaced by a fake `billing._post`, so nothing here touches a network, a database or a model."""
import asyncio
import json

import pytest

import core.transcript_store as transcript_store
from core import billing, viewer_gate
from core.session_manager import CLOSE_TRY_AGAIN_LATER, CLOSE_UNAUTHORIZED, SessionRegistry

from .conftest import FakeWebSocket

SID = "shared-session-1"


class FakeApi:
    """Stands in for POST /internal/v1/sessions/viewable. `answer` is True/False, or None to simulate an unreachable API
    (or an API that answers 500: both reach the relay as an exception)."""

    def __init__(self, answer=True):
        self.answer = answer
        self.generation = "gen-1"     # changes when the owner revokes and re-shares
        self.raw = None               # when set, returned as-is (malformed or old-API replies)
        self.calls = []

    def __call__(self, path, body):
        self.calls.append((path, body))
        if self.answer is None:
            raise OSError("api down")
        if self.raw is not None:
            return self.raw
        return {"viewable": self.answer, "generation": self.generation if self.answer else None}


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(viewer_gate, "enabled", lambda: True)
    monkeypatch.setattr(billing, "_post", fake)
    monkeypatch.setattr(viewer_gate, "CACHE_SECONDS", 0.0)
    monkeypatch.setattr(viewer_gate, "RECHECK_SECONDS", 0.02)
    monkeypatch.setattr(viewer_gate, "UNVERIFIED_GRACE_SECONDS", 0.1)
    viewer_gate._cache.clear()
    viewer_gate._inflight.clear()
    yield fake
    viewer_gate._cache.clear()
    viewer_gate._inflight.clear()


def _saved_session():
    transcript_store.start_session(SID, None)
    transcript_store.record_event(SID, "secret words")


async def test_viewer_of_a_shared_session_is_admitted_and_asked_the_api(api):
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    transcript_store.record_event(SID, "hello")
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, SID))
    await asyncio.sleep(0.01)
    assert ws in reg.sessions[SID] and ws.close_code is None
    assert json.loads(ws.sent[0])["text"] == "hello"
    assert api.calls[0] == ("/internal/v1/sessions/viewable", {"session_id": SID})
    ws.disconnect()
    await task


async def test_viewer_of_an_unshared_session_gets_nothing(api):
    api.answer = False
    _saved_session()
    reg = SessionRegistry()
    ws = FakeWebSocket()
    await reg.handle_viewer(ws, SID)
    assert ws.close_code == CLOSE_UNAUTHORIZED
    assert ws.sent == [], "no saved transcript may be replayed to a viewer who is not allowed"
    assert SID not in reg.sessions


async def test_viewer_of_an_ended_unshared_session_gets_no_replay(api):
    api.answer = False
    _saved_session()
    transcript_store.end_session(SID)
    reg = SessionRegistry()
    ws = FakeWebSocket()
    await reg.handle_viewer(ws, SID)
    assert ws.close_code == CLOSE_UNAUTHORIZED and ws.sent == []


async def test_new_viewer_is_refused_when_the_api_cannot_be_reached(api):
    api.answer = None
    _saved_session()
    reg = SessionRegistry()
    ws = FakeWebSocket()
    await reg.handle_viewer(ws, SID)
    assert ws.close_code == CLOSE_TRY_AGAIN_LATER
    assert ws.sent == []


async def test_connected_viewer_is_closed_when_sharing_is_revoked(api):
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, SID))
    await asyncio.sleep(0.01)
    assert ws in reg.sessions[SID]
    api.answer = False        # the owner revoked the link (or deleted the transcript)
    await asyncio.wait_for(task, timeout=1)
    assert ws.close_code == CLOSE_UNAUTHORIZED
    assert ws not in reg.sessions.get(SID, set())


async def test_connected_viewer_survives_a_short_api_outage(api):
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, SID))
    await asyncio.sleep(0.01)
    api.answer = None
    await asyncio.sleep(0.05)   # inside the 0.1 s grace
    assert ws.close_code is None and ws in reg.sessions[SID]
    api.answer = True           # the API is back and the session is still shared
    await asyncio.sleep(0.2)
    assert ws.close_code is None
    ws.disconnect()
    await task


async def test_connected_viewer_is_closed_when_the_outage_outlasts_the_grace(api):
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, SID))
    await asyncio.sleep(0.01)
    api.answer = None
    await asyncio.wait_for(task, timeout=1)
    assert ws.close_code == CLOSE_TRY_AGAIN_LATER


async def test_answers_are_cached_so_a_burst_of_viewers_costs_one_api_call(api, monkeypatch):
    monkeypatch.setattr(viewer_gate, "CACHE_SECONDS", 60.0)
    monkeypatch.setattr(viewer_gate, "RECHECK_SECONDS", 3600.0)
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    wss = [FakeWebSocket() for _ in range(5)]
    tasks = [asyncio.create_task(reg.handle_viewer(ws, SID)) for ws in wss]
    await asyncio.sleep(0.05)
    assert len(api.calls) == 1
    assert len(reg.sessions[SID]) == 5
    for ws in wss:
        ws.disconnect()
    await asyncio.gather(*tasks)


async def test_gate_is_off_without_the_api(monkeypatch):
    """Staging without accounts keeps the old behaviour: session id (+ access code) only, and no API call is attempted."""
    monkeypatch.setattr(billing, "enabled", lambda: False)
    calls = []
    monkeypatch.setattr(billing, "_post", lambda *a: calls.append(a))
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, SID))
    await asyncio.sleep(0.02)
    assert ws in reg.sessions[SID] and calls == []
    ws.disconnect()
    await task


async def test_viewer_admitted_before_a_revoke_is_dropped_after_a_reshare(api):
    """Revoke then re-share: the relay may never observe the unshared state, but the generation changed, so the old viewer goes."""
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, SID))
    await asyncio.sleep(0.01)
    assert ws in reg.sessions[SID]
    api.generation = "gen-2"      # revoked and shared again; the session is viewable the whole time as far as the relay sees
    await asyncio.wait_for(task, timeout=1)
    assert ws.close_code == CLOSE_UNAUTHORIZED
    assert ws not in reg.sessions.get(SID, set())


async def test_viewer_reconnecting_after_a_reshare_is_admitted_under_the_new_generation(api):
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    first = FakeWebSocket()
    first_task = asyncio.create_task(reg.handle_viewer(first, SID))
    await asyncio.sleep(0.01)
    api.generation = "gen-2"
    await asyncio.wait_for(first_task, timeout=1)
    second = FakeWebSocket()
    second_task = asyncio.create_task(reg.handle_viewer(second, SID))
    await asyncio.sleep(0.01)
    assert second in reg.sessions[SID] and second.close_code is None
    await asyncio.sleep(0.1)     # several rechecks under the unchanged new generation
    assert second.close_code is None
    second.disconnect()
    await second_task


async def test_new_viewer_check_skips_the_cache_so_a_revoke_counts_at_once(api, monkeypatch):
    monkeypatch.setattr(viewer_gate, "CACHE_SECONDS", 60.0)
    monkeypatch.setattr(viewer_gate, "RECHECK_SECONDS", 3600.0)
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    first = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(first, SID))
    await asyncio.sleep(0.01)
    api.answer = False            # revoked; the cached "viewable" answer is still fresh
    late = FakeWebSocket()
    await reg.handle_viewer(late, SID)
    assert late.close_code == CLOSE_UNAUTHORIZED and late.sent == []
    first.disconnect()
    await task


@pytest.mark.parametrize("reply", [{}, {"viewable": True}, {"viewable": True, "generation": ""}, {"viewable": "yes", "generation": "g"}])
async def test_a_malformed_or_old_api_reply_never_admits_a_viewer(api, reply):
    """An API without the generation field (old version) or with an odd reply fails closed."""
    api.raw = reply
    _saved_session()
    reg = SessionRegistry()
    ws = FakeWebSocket()
    await reg.handle_viewer(ws, SID)
    assert ws.close_code == CLOSE_UNAUTHORIZED and ws.sent == []


async def test_an_api_http_error_is_unknown_not_allowed(api, monkeypatch):
    import urllib.error

    def boom(path, body):
        raise urllib.error.HTTPError("http://api/internal/v1/sessions/viewable", 500, "Internal Server Error", {}, None)

    monkeypatch.setattr(billing, "_post", boom)
    _saved_session()
    reg = SessionRegistry()
    ws = FakeWebSocket()
    await reg.handle_viewer(ws, SID)
    assert ws.close_code == CLOSE_TRY_AGAIN_LATER and ws.sent == []


async def test_revoke_during_history_replay_is_caught_by_the_first_recheck(api):
    """The documented small window: the share is revoked after the admission check but before the viewer joins the live set."""
    _saved_session()
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    ws = FakeWebSocket()
    original_send = ws.send

    async def revoke_while_replaying(message):
        api.answer = False
        await original_send(message)

    ws.send = revoke_while_replaying
    task = asyncio.create_task(reg.handle_viewer(ws, SID))
    await asyncio.wait_for(task, timeout=1)
    assert ws.close_code == CLOSE_UNAUTHORIZED
    assert ws not in reg.sessions.get(SID, set())


async def test_an_unexpected_error_in_the_recheck_never_leaves_a_viewer_unwatched(api, monkeypatch):
    reg = SessionRegistry()
    reg.speaker_connected(SID)
    ws = FakeWebSocket()
    task = asyncio.create_task(reg.handle_viewer(ws, SID))
    await asyncio.sleep(0.01)
    assert ws in reg.sessions[SID]

    async def broken(session_id, fresh=False):
        raise RuntimeError("bug")

    monkeypatch.setattr(viewer_gate, "check", broken)
    await asyncio.wait_for(task, timeout=1)       # treated as unverifiable: closed once the grace passes
    assert ws.close_code == CLOSE_TRY_AGAIN_LATER
