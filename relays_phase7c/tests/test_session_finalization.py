"""Recording-to-saved-transcript handoff in the relay.

The API marks a session ended when it receives the relay's closing usage report, and the relay's last utterances reach the
database through an asynchronous mirror. These tests pin the ordering (mirror drained before the closing report), the bounded
wait, and that a second "end" never moves an end time that is already set. Deterministic: no database, API or model.
"""
import asyncio
import queue
import time

import mongomock
import pytest

import core.billing as B
import core.mongo_mirror as M
from core.session_manager import SessionRegistry
from core.speaker_session import run_speaker_session
from core.streaming_session import run_streaming_session

from core.audio_processor import UtteranceBuffer

from .conftest import FakeEngine, FakeWebSocket, make_speech_chunk
from .test_streaming_session import FakeStreamEngine


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(M, "_pending", 0)
    M._blocked.clear()
    yield
    M._blocked.clear()


# ------------------------------------------------------------------------------------------------------ drain

async def test_drain_returns_at_once_when_the_mirror_is_disabled(monkeypatch):
    monkeypatch.delenv("MONGODB_URI", raising=False)
    monkeypatch.setattr(M, "_pending", 7)   # irrelevant: nothing is queued when disabled
    t = time.monotonic()
    assert await M.drain(timeout=5) is True
    assert time.monotonic() - t < 0.5


async def test_drain_waits_until_every_queued_write_was_attempted(monkeypatch):
    monkeypatch.setenv("MONGODB_URI", "mongodb://unused")
    monkeypatch.setattr(M, "_pending", 2)
    loop = asyncio.get_running_loop()
    loop.call_later(0.05, lambda: setattr(M, "_pending", 1))
    loop.call_later(0.10, lambda: setattr(M, "_pending", 0))
    t = time.monotonic()
    assert await M.drain(timeout=3) is True
    assert 0.09 <= time.monotonic() - t < 2


async def test_drain_is_bounded_when_the_cluster_is_stuck(monkeypatch):
    monkeypatch.setenv("MONGODB_URI", "mongodb://unused")
    monkeypatch.setattr(M, "_pending", 1)   # never completes
    t = time.monotonic()
    assert await M.drain(timeout=0.2) is False
    assert time.monotonic() - t < 2          # a stuck cluster costs the timeout, never a hung disconnect


def test_put_counts_pending_writes_and_a_full_queue_does_not_leak_the_count(monkeypatch):
    monkeypatch.setenv("MONGODB_URI", "mongodb://unused")
    monkeypatch.setattr(M, "_started", True)            # pretend the worker thread already runs: nothing consumes
    monkeypatch.setattr(M, "_q", queue.Queue(maxsize=1))
    M._put(("event", "s", 0, "a", 1.0))
    assert M._pending == 1
    M._put(("event", "s", 1, "b", 2.0))                 # queue full: dropped, and not counted as outstanding
    assert M._pending == 1


def test_worker_decrements_the_pending_count_after_each_op(monkeypatch):
    monkeypatch.setenv("MONGODB_URI", "mongodb://unused")
    monkeypatch.setattr(M, "_pending", 1)
    q = queue.Queue()
    q.put(("event", "s", 0, "a", 1.0))
    q.put(None)
    monkeypatch.setattr(M, "_q", q)
    def step(state, op):   # the real _step swallows write errors itself; it only has to return
        if op is None:
            raise SystemExit
    monkeypatch.setattr(M, "_step", step)
    with pytest.raises(SystemExit):
        M._worker()
    assert M._pending == 0


# ------------------------------------------------------------------------------------------- first end wins

def test_mirror_end_never_moves_an_end_that_is_already_set(monkeypatch):
    monkeypatch.setattr(M, "owned_mode", lambda: False)
    db = mongomock.MongoClient()["scriptliv"]
    db.sessions.insert_one({"session_id": "s1", "started_at": 1.0, "ended_at": None})
    M._apply(db, ("end", "s1", 50.0))
    M._apply(db, ("end", "s1", 99.0))    # a duplicate close (retry, late cleanup) is a no-op
    assert db.sessions.find_one({"session_id": "s1"})["ended_at"] == 50.0
    M._apply(db, ("start", "s1", "CODE", 100.0, False))   # a reconnect reopens it
    M._apply(db, ("end", "s1", 120.0))
    assert db.sessions.find_one({"session_id": "s1"})["ended_at"] == 120.0


# ------------------------------------------- relay finalization order: last text first, then the closing report

def _record_order(monkeypatch):
    order = []

    async def drain(timeout=5.0):
        order.append("drain")
        return True

    def post(path, body):
        order.append("final" if body.get("final") else "live")
        return {"allowed": True, "remaining_seconds": 999}

    monkeypatch.setattr(M, "drain", drain)
    monkeypatch.setattr(B, "_post", post)
    monkeypatch.setattr(B, "FINAL_RETRY_DELAY", 0.0)
    return order


async def test_streaming_session_drains_the_mirror_before_the_closing_report(monkeypatch):
    order = _record_order(monkeypatch)
    ws, eng = FakeWebSocket(), FakeStreamEngine(has_eou=True)
    ctx = B.BillingContext("u1", "fin_stream_1", 600, 0.0)
    task = asyncio.create_task(run_streaming_session(ws, "fin_stream_1", eng, SessionRegistry(), billing=ctx))
    await asyncio.sleep(0.02)
    ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.2))
    await eng.stream.q.put({"type": "final", "text": "last words"})
    await asyncio.sleep(0.05)
    ws.disconnect()
    await asyncio.wait_for(task, timeout=6)
    assert order[-2:] == ["drain", "final"], order
    assert order.count("final") == 1


async def test_speaker_session_drains_the_mirror_before_the_closing_report(monkeypatch):
    order = _record_order(monkeypatch)
    ws, eng = FakeWebSocket(), FakeEngine()
    ctx = B.BillingContext("u1", "fin_speaker_1", 600, 0.0)
    task = asyncio.create_task(run_speaker_session(ws, "fin_speaker_1", eng, UtteranceBuffer(16000, 2, 0.01, 0.3, 0.2, 8.0), SessionRegistry(), billing=ctx))
    await asyncio.sleep(0.02)
    ws.feed(make_speech_chunk(amplitude=0.5, seconds=0.5))
    await asyncio.sleep(0.05)
    ws.disconnect()
    await asyncio.wait_for(task, timeout=8)
    assert order[-2:] == ["drain", "final"], order


async def test_a_failing_drain_still_sends_the_closing_report(monkeypatch):
    order = _record_order(monkeypatch)

    async def broken(timeout=5.0):
        order.append("drain")
        raise RuntimeError("boom")

    monkeypatch.setattr(M, "drain", broken)
    ws, eng = FakeWebSocket(), FakeStreamEngine(has_eou=True)
    ctx = B.BillingContext("u1", "fin_stream_2", 600, 0.0)
    task = asyncio.create_task(run_streaming_session(ws, "fin_stream_2", eng, SessionRegistry(), billing=ctx))
    await asyncio.sleep(0.02)
    ws.disconnect()
    await asyncio.wait_for(task, timeout=6)
    assert order[-2:] == ["drain", "final"], order
