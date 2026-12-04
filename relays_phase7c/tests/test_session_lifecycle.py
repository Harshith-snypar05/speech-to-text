"""Session lifecycle in the relay: a paused recording stays alive, and a superseded connection cannot end its replacement.

Deterministic: no network, database or model. `_post` is faked; the heartbeat interval is shrunk to milliseconds.
"""
import asyncio

import mongomock
import pytest

import core.billing as B
import core.mongo_mirror as M
import core.transcript_store as transcript_store
from core.session_manager import SessionRegistry

from .conftest import FakeWebSocket

SR = 16000


def _ctx(monkeypatch, posts, generation="gen-1", interval=0.02):
    def fake_post(path, body):
        posts.append(dict(body))
        return {"allowed": True, "remaining_seconds": 100}

    monkeypatch.setattr(B, "_post", fake_post)
    monkeypatch.setattr(B, "FINAL_RETRY_DELAY", 0.0)
    monkeypatch.setattr(B, "HEARTBEAT_SECONDS", interval)
    return B.BillingContext("u1", "sess_1234567", 300, 0.0, None, generation)


# ------------------------------------------------------------------------------------------------ heartbeat while paused

async def test_a_paused_session_keeps_reporting_liveness_without_audio_or_billing(monkeypatch):
    posts = []
    c = _ctx(monkeypatch, posts)
    c.take(5 * SR, SR)       # speak for 5 s, then pause: no more audio frames arrive
    c.start_heartbeat()
    await asyncio.sleep(0.15)
    await c.finish()
    beats = [p for p in posts if not p["final"]]
    assert len(beats) >= 2
    assert {p["cumulative_seconds"] for p in beats} == {5.0}   # same cumulative seconds: nothing is billed twice
    assert posts[-1]["final"] is True and posts[-1]["cumulative_seconds"] == 5.0


async def test_heartbeat_stops_when_the_session_finishes(monkeypatch):
    posts = []
    c = _ctx(monkeypatch, posts)
    c.start_heartbeat()
    await asyncio.sleep(0.07)
    await c.finish()
    n = len(posts)
    await asyncio.sleep(0.1)
    assert len(posts) == n   # nothing after the closing report
    assert posts[-1]["final"] is True and sum(p["final"] for p in posts) == 1


async def test_heartbeat_does_not_double_up_with_audio_driven_reports(monkeypatch):
    posts = []
    c = _ctx(monkeypatch, posts, interval=0.2)
    c.start_heartbeat()
    await asyncio.sleep(0.15)
    c._last_report_mono = B._now()   # an audio-driven report went out just before the beat is due
    await asyncio.sleep(0.1)         # the beat fires at 0.2 s and sees it is less than half an interval old
    await c.finish()
    assert [p["final"] for p in posts] == [True]   # the beat saw a fresh report and skipped


async def test_heartbeat_does_not_run_for_a_stopped_allowance(monkeypatch):
    posts = []
    c = _ctx(monkeypatch, posts)
    c.exhausted = True
    c.start_heartbeat()
    await asyncio.sleep(0.1)
    await c.finish()
    assert [p["final"] for p in posts] == [True]


async def test_a_failing_report_does_not_kill_the_heartbeat(monkeypatch):
    posts, calls = [], {"n": 0}

    def flaky(path, body):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("api down")
        posts.append(dict(body))
        return {"allowed": True, "remaining_seconds": 100}

    monkeypatch.setattr(B, "_post", flaky)
    monkeypatch.setattr(B, "HEARTBEAT_SECONDS", 0.02)
    monkeypatch.setattr(B, "FINAL_RETRY_DELAY", 0.0)
    c = B.BillingContext("u1", "sess_1234567", 300, 0.0, None, "g")
    c.start_heartbeat()
    await asyncio.sleep(0.12)
    await c.finish()
    assert any(not p["final"] for p in posts)   # later beats got through


# ------------------------------------------------------------------------------------------------ generation on the wire

async def test_every_report_carries_the_connections_generation(monkeypatch):
    posts = []
    c = _ctx(monkeypatch, posts, generation="abc123")
    c.take(12 * SR, SR)   # crosses the periodic report threshold
    await asyncio.sleep(0.02)
    await c.finish()
    assert len(posts) >= 2 and all(p["generation"] == "abc123" for p in posts)


async def test_reports_omit_generation_when_the_api_did_not_issue_one(monkeypatch):
    posts = []
    c = _ctx(monkeypatch, posts, generation=None)
    await c.finish()
    assert "generation" not in posts[-1]


# ------------------------------------------------------------------------------------------------ takeover: stale disconnect

async def test_a_superseded_speakers_disconnect_does_not_end_the_replacement_session():
    reg = SessionRegistry()
    old = reg.speaker_connected("take-over", "CODE")
    new = reg.speaker_connected("take-over", "CODE")   # reconnect closes the old one; both overlap for a moment
    assert new > old
    ws = FakeWebSocket()
    viewer = asyncio.create_task(reg.handle_viewer(ws, "take-over", "CODE"))
    await asyncio.sleep(0.02)
    await reg.speaker_disconnected("take-over", old)   # the old speaker's cleanup runs late
    await asyncio.sleep(0.02)
    assert not viewer.done() and ws.close_code is None   # viewer is still attached
    assert "take-over" in reg.active_speakers and reg.access_codes.get("take-over") == "CODE"
    row = transcript_store._conn.execute("SELECT ended_at FROM sessions WHERE session_id = ?", ("take-over",)).fetchone()
    assert row is not None and row[0] is None   # local record not ended either
    await reg.speaker_disconnected("take-over", new)   # the real, current stop still ends it
    await viewer
    assert "take-over" not in reg.active_speakers


async def test_a_disconnect_without_an_epoch_keeps_the_old_behaviour():
    reg = SessionRegistry()
    reg.speaker_connected("legacy")
    await reg.speaker_disconnected("legacy")
    assert "legacy" not in reg.active_speakers


# ------------------------------------------------------------------------------------------------ mirror: API owns ended_at

def _owned_db():
    db = mongomock.MongoClient().db
    from bson import ObjectId
    uid = ObjectId()
    db.users.insert_one({"_id": uid})
    db.sessions.insert_one({"session_id": "s1", "owner_id": str(uid), "started_at": 1.0, "ended_at": None})
    return db


def test_in_account_mode_a_queued_end_never_writes_ended_at(monkeypatch):
    monkeypatch.setattr(M, "owned_mode", lambda: True)
    M._blocked.clear()
    db = _owned_db()
    M._apply(db, ("end", "s1", 99.0))
    assert db.sessions.find_one({"session_id": "s1"})["ended_at"] is None


def test_in_legacy_mode_the_first_end_still_wins(monkeypatch):
    monkeypatch.setattr(M, "owned_mode", lambda: False)
    db = mongomock.MongoClient().db
    db.sessions.insert_one({"session_id": "s1", "started_at": 1.0, "ended_at": None})
    M._apply(db, ("end", "s1", 50.0))
    M._apply(db, ("end", "s1", 99.0))
    assert db.sessions.find_one({"session_id": "s1"})["ended_at"] == 50.0
