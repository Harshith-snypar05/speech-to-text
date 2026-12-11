"""Synthetic, deterministic tests for Phase 2 Milestone 9's evaluation-feedback capture: flagging a specific
generated item (a versioned artifact, by type+version) or an Ask This Meeting turn (by turn_id) as
incorrect/incomplete/unsupported/useful. Never calls a real LLM."""
import pytest

from app import intelligence

R = {"X-Relay-Secret": "test-relay-secret"}


def _ended_session(client, user, db, session_id="sess-01", lines=("We discussed the Q3 roadmap.", "Ravi will ship the API by Friday.")):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": session_id})
    db.transcript_events.insert_many([{"session_id": session_id, "seq": i, "text": t, "created_at": 1_000_000.0 + i} for i, t in enumerate(lines)])
    client.post("/internal/v1/usage", headers=R, json={"user_id": user["id"], "session_id": session_id, "cumulative_seconds": 5, "final": True})


class _FakeProvider:
    def __init__(self, result=None):
        self.result = result

    model = "fake-model-1"

    def generate_json(self, system_instruction, user_content, response_schema):
        return self.result


def _patch_provider(monkeypatch, provider):
    monkeypatch.setattr(intelligence, "get_llm_provider", lambda settings=None: provider)


def _decisions_result():
    return {"decisions": [{"text": "Launch is delayed.", "rationale": "", "owner": "", "date": "", "evidence_seqs": [0]}], "uncertainties": []}


# --- Submit: every category, on a versioned artifact ------------------------------------------------------

def test_submit_feedback_on_a_versioned_artifact(client, user, db, monkeypatch):
    _ended_session(client, user, db)
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result()))
    client.post("/v1/sessions/sess-01/decisions", headers=user["h"])
    r = client.post("/v1/sessions/sess-01/feedback", headers=user["h"],
                     json={"artifact_type": "decision_register", "version": 1, "category": "incorrect",
                           "quote": "Launch is delayed.", "note": "No one actually said this."})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["category"] == "incorrect" and body["version"] == 1 and body["turn_id"] is None
    assert body["artifact_type"] == "decision_register"
    assert body["quote"] == "Launch is delayed." and body["note"] == "No one actually said this."


@pytest.mark.parametrize("category", ["incorrect", "incomplete", "unsupported", "useful"])
def test_every_feedback_category_is_accepted(client, user, db, monkeypatch, category):
    _ended_session(client, user, db)
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result()))
    client.post("/v1/sessions/sess-01/decisions", headers=user["h"])
    r = client.post("/v1/sessions/sess-01/feedback", headers=user["h"],
                     json={"artifact_type": "decision_register", "version": 1, "category": category})
    assert r.status_code == 200, r.text
    assert r.json()["category"] == category


def test_unknown_category_is_rejected(client, user, db, monkeypatch):
    _ended_session(client, user, db)
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result()))
    client.post("/v1/sessions/sess-01/decisions", headers=user["h"])
    r = client.post("/v1/sessions/sess-01/feedback", headers=user["h"],
                     json={"artifact_type": "decision_register", "version": 1, "category": "spam"})
    assert r.status_code == 422


def test_unknown_artifact_type_is_rejected(client, user, db):
    _ended_session(client, user, db)
    r = client.post("/v1/sessions/sess-01/feedback", headers=user["h"],
                     json={"artifact_type": "not_a_real_type", "version": 1, "category": "incorrect"})
    assert r.status_code == 400


def test_a_meeting_template_composite_type_is_a_known_artifact_type(client, user, db):
    _ended_session(client, user, db)
    r = client.post("/v1/sessions/sess-01/feedback", headers=user["h"],
                     json={"artifact_type": "meeting_template:sales_call", "version": 1, "category": "useful"})
    assert r.status_code == 200, r.text


def test_versioned_artifact_type_requires_a_version(client, user, db):
    _ended_session(client, user, db)
    r = client.post("/v1/sessions/sess-01/feedback", headers=user["h"],
                     json={"artifact_type": "decision_register", "category": "useful"})
    assert r.status_code == 422


# --- Submit: on an Ask This Meeting turn, by turn_id --------------------------------------------------------

def test_submit_feedback_on_an_ask_turn(client, user, db, monkeypatch):
    _ended_session(client, user, db)
    _patch_provider(monkeypatch, _FakeProvider(result={"answered": True, "answer": "Ravi.", "evidence_seqs": [1]}))
    turn = client.post("/v1/sessions/sess-01/ask", headers=user["h"], json={"question": "Who ships the API?"}).json()
    r = client.post("/v1/sessions/sess-01/feedback", headers=user["h"],
                     json={"artifact_type": "ask", "turn_id": turn["turn_id"], "category": "useful"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["artifact_type"] == "ask" and body["turn_id"] == turn["turn_id"] and body["version"] is None


def test_ask_feedback_requires_a_turn_id(client, user, db):
    _ended_session(client, user, db)
    r = client.post("/v1/sessions/sess-01/feedback", headers=user["h"],
                     json={"artifact_type": "ask", "category": "useful"})
    assert r.status_code == 422


# --- List: scoped to one session, oldest first --------------------------------------------------------------

def test_list_feedback_is_scoped_to_one_session_oldest_first(client, user, db, monkeypatch):
    _ended_session(client, user, db, session_id="sess-01")
    _ended_session(client, user, db, session_id="sess-02")
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result()))
    client.post("/v1/sessions/sess-01/decisions", headers=user["h"])
    client.post("/v1/sessions/sess-02/decisions", headers=user["h"])
    client.post("/v1/sessions/sess-01/feedback", headers=user["h"], json={"artifact_type": "decision_register", "version": 1, "category": "incorrect"})
    client.post("/v1/sessions/sess-01/feedback", headers=user["h"], json={"artifact_type": "decision_register", "version": 1, "category": "useful"})
    client.post("/v1/sessions/sess-02/feedback", headers=user["h"], json={"artifact_type": "decision_register", "version": 1, "category": "incomplete"})

    r = client.get("/v1/sessions/sess-01/feedback", headers=user["h"])
    assert r.status_code == 200
    items = r.json()["feedback"]
    assert [i["category"] for i in items] == ["incorrect", "useful"]   # sess-02's entry never leaks in


# --- Delete: owner only, idempotent-safe 404 on anything else ------------------------------------------------

def test_owner_can_delete_their_own_feedback(client, user, db):
    _ended_session(client, user, db)
    fid = client.post("/v1/sessions/sess-01/feedback", headers=user["h"],
                       json={"artifact_type": "decision_register", "version": 1, "category": "incorrect"}).json()["feedback_id"]
    r = client.delete(f"/v1/sessions/sess-01/feedback/{fid}", headers=user["h"])
    assert r.status_code == 204
    assert client.get("/v1/sessions/sess-01/feedback", headers=user["h"]).json()["feedback"] == []


def test_deleting_a_nonexistent_feedback_id_is_a_404(client, user, db):
    _ended_session(client, user, db)
    r = client.delete("/v1/sessions/sess-01/feedback/000000000000000000000000", headers=user["h"])
    assert r.status_code == 404


def test_deleting_with_a_malformed_id_is_a_404_not_a_500(client, user, db):
    _ended_session(client, user, db)
    r = client.delete("/v1/sessions/sess-01/feedback/not-an-object-id", headers=user["h"])
    assert r.status_code == 404


# --- Auth and tenant isolation ---------------------------------------------------------------------------------

def test_feedback_requires_auth(client, user, db):
    _ended_session(client, user, db)
    r = client.post("/v1/sessions/sess-01/feedback", json={"artifact_type": "decision_register", "version": 1, "category": "useful"})
    assert r.status_code in (401, 403)


def test_feedback_is_refused_for_a_session_owned_by_someone_else(client, user, db):
    from tests.conftest import _register
    _ended_session(client, user, db)
    other = _register(client, email="other-feedback@example.com")
    r = client.post("/v1/sessions/sess-01/feedback", headers=other["h"],
                     json={"artifact_type": "decision_register", "version": 1, "category": "useful"})
    assert r.status_code == 404
    r2 = client.get("/v1/sessions/sess-01/feedback", headers=other["h"])
    assert r2.status_code == 404


def test_another_user_cannot_delete_feedback_on_a_session_they_do_not_own(client, user, db):
    from tests.conftest import _register
    _ended_session(client, user, db)
    fid = client.post("/v1/sessions/sess-01/feedback", headers=user["h"],
                       json={"artifact_type": "decision_register", "version": 1, "category": "incorrect"}).json()["feedback_id"]
    other = _register(client, email="other-feedback-del@example.com")
    r = client.delete(f"/v1/sessions/sess-01/feedback/{fid}", headers=other["h"])
    assert r.status_code == 404
    assert len(client.get("/v1/sessions/sess-01/feedback", headers=user["h"]).json()["feedback"]) == 1   # untouched


# --- Unit-level: the storage functions directly -----------------------------------------------------------

def test_submit_list_delete_round_trip_at_the_storage_layer(db):
    doc = intelligence.submit_feedback(db, "u1", "s1", "decision_register", "incorrect", version=1, quote="x", note="y")
    assert doc["category"] == "incorrect"
    assert [f["feedback_id"] for f in intelligence.list_feedback(db, "s1")] == [doc["feedback_id"]]
    intelligence.delete_feedback(db, "u1", "s1", doc["feedback_id"])
    assert intelligence.list_feedback(db, "s1") == []


def test_delete_raises_not_found_for_a_different_owner(db):
    doc = intelligence.submit_feedback(db, "u1", "s1", "decision_register", "incorrect", version=1)
    with pytest.raises(intelligence.FeedbackNotFound):
        intelligence.delete_feedback(db, "someone-else", "s1", doc["feedback_id"])
