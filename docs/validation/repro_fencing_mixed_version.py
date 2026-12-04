"""Reproduction of mixed-version generation-fencing gaps (see GENERATION_FENCING_MIXED_VERSION.md).

Run:  cd scriptliv_api && python -m pytest ../docs/validation/repro_fencing_mixed_version.py -q -p no:cacheprovider

Local only: the real API app in-process on mongomock. No relay, no ASR model, no secrets, no network.
Each test PASSES while the gap is present (it asserts today's behaviour). After a fix, G1 and G2 are expected to fail
and should be inverted into regression tests that assert the new, fenced behaviour.
"""
import sys
from pathlib import Path

API = Path(__file__).resolve().parents[2] / "scriptliv_api"
sys.path.insert(0, str(API))
sys.path.insert(0, str(API / "tests"))
from conftest import env, db, client, user, unverified_user, _register  # noqa: E402,F401  (pytest fixtures)

R = {"X-Relay-Secret": "test-relay-secret"}
SID = "sess-01"


def start(client, user):
    r = client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": SID})
    assert r.status_code == 200 and r.json()["allowed"]
    return r.json()


def report(client, user, secs, generation=None, final=False):
    body = {"user_id": user["id"], "session_id": SID, "cumulative_seconds": secs, "final": final}
    if generation is not None:
        body["generation"] = generation
    r = client.post("/internal/v1/usage", headers=R, json=body)
    assert r.status_code == 200
    return r.json()


def old_api_start(db, user):
    """What a pre-fencing API did on /sessions/start: upsert the row WITHOUT touching `generation`."""
    db.sessions.update_one({"session_id": SID}, {"$set": {"owner_id": user["id"], "ended_at": None}}, upsert=True)


def test_G1_old_relay_stale_final_ends_the_new_connections_session(client, user, db):
    """New API plus a relay that predates fencing (sends no generation). The old relay's connection is superseded by a
    reconnect on a new relay; its late final report has no generation, so it counts as current and ends the live session."""
    start(client, user)                                        # connection 1, served by the OLD relay (ignores `generation`)
    start(client, user)                                        # connection 2, NEW relay, supersedes it
    r = report(client, user, 9, generation=None, final=True)   # connection 1's closing report carries no generation
    assert "stale" not in r                                    # not recognised as stale
    assert db.sessions.find_one({"session_id": SID})["ended_at"] is not None   # live connection 2's session is marked ended


def test_G2_old_api_start_leaves_a_stale_generation_so_the_superseded_connection_looks_current(client, user, db):
    """One API replica without fencing in the pool. Connection 1 admitted by a NEW API (generation G1). Connection 2 is
    admitted by an OLD API replica: it does not rotate the row's generation and returns none, so connection 2 reports
    without one. Connection 1's late final carries G1, which still equals the row's, so it is treated as current."""
    g1 = start(client, user)["generation"]
    old_api_start(db, user)                                    # connection 2 admitted by the old replica: row keeps G1
    assert db.sessions.find_one({"session_id": SID})["generation"] == g1
    r = report(client, user, 9, generation=g1, final=True)     # connection 1's late final
    assert "stale" not in r
    assert db.sessions.find_one({"session_id": SID})["ended_at"] is not None   # connection 2 (live) was ended


def test_G3_new_relay_against_old_api_degrades_to_unfenced_but_works(client, user, db):
    """New relay, API without fencing: no generation issued, none sent. Same as before the feature: no regression."""
    old_api_start(db, user)
    r = report(client, user, 5)                                # the relay sends no generation because /start gave none
    assert r["allowed"] is True


def test_G4_no_capability_signal_exists(client, user, db):
    """Neither side can tell whether the other fences: /start carries `generation` only when allowed and nothing states a
    protocol version, so a relay cannot refuse to run unfenced and the API cannot refuse an unfenced report."""
    r = start(client, user)
    assert "generation" in r and not any(k in r for k in ("fencing", "protocol", "version"))
