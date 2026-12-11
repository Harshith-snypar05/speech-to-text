"""Synthetic, deterministic tests for Phase 2 Milestone 9's version-comparison endpoints. Never calls a real
LLM. Exercises the generic `intelligence.version_compare` across several artifact shapes (a plain
`_TYPE_CONFIG` type, and a composite `meeting_template:<name>` type) via their actual router routes, since the
interesting risk here is route-ordering (a literal "compare" path segment must never be swallowed by the
adjacent `{version}: int` route) as much as the comparison logic itself."""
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


def _decisions_result(text="Launch is delayed."):
    return {"decisions": [{"text": text, "rationale": "", "owner": "", "date": "", "evidence_seqs": [0]}], "uncertainties": []}


# --- Compare across every artifact shape ------------------------------------------------------------------

def test_compare_two_versions_of_a_plain_artifact_type(client, user, db, monkeypatch):
    _ended_session(client, user, db)
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result("First.")))
    client.post("/v1/sessions/sess-01/decisions", headers=user["h"])
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result("Second.")))
    client.post("/v1/sessions/sess-01/decisions/regenerate", headers=user["h"])

    r = client.get("/v1/sessions/sess-01/decisions/versions/compare", headers=user["h"], params={"a": 1, "b": 2})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["type"] == "decision_register"
    assert body["a"]["version"] == 1 and body["a"]["content"]["decisions"][0]["text"] == "First."
    assert body["b"]["version"] == 2 and body["b"]["content"]["decisions"][0]["text"] == "Second."


def test_compare_reflects_a_correction_on_one_side_only(client, user, db, monkeypatch):
    _ended_session(client, user, db)
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result("Original.")))
    client.post("/v1/sessions/sess-01/decisions", headers=user["h"])
    corrected = {"decisions": [{"text": "Corrected.", "rationale": "", "owner": None, "date": None, "evidence_seqs": [0]}], "uncertainties": []}
    client.put("/v1/sessions/sess-01/decisions", headers=user["h"], json={"version": 1, "content": corrected})
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result("Second.")))
    client.post("/v1/sessions/sess-01/decisions/regenerate", headers=user["h"])

    r = client.get("/v1/sessions/sess-01/decisions/versions/compare", headers=user["h"], params={"a": 1, "b": 2})
    body = r.json()
    assert body["a"]["corrected"] is True
    assert body["a"]["content"]["decisions"][0]["text"] == "Corrected."
    assert body["a"]["generated_content"]["decisions"][0]["text"] == "Original."   # provenance: the model's own output survives
    assert body["b"]["corrected"] is False


def test_compare_a_meeting_template_composite_type(client, user, db, monkeypatch):
    _ended_session(client, user, db)
    result1 = {"pain_points": [], "objections": [], "next_steps": [], "deal_stage_signals": [], "uncertainties": []}
    _patch_provider(monkeypatch, _FakeProvider(result=result1))
    client.post("/v1/sessions/sess-01/templates/sales_call", headers=user["h"])
    _patch_provider(monkeypatch, _FakeProvider(result=result1))
    client.post("/v1/sessions/sess-01/templates/sales_call/regenerate", headers=user["h"])

    r = client.get("/v1/sessions/sess-01/templates/sales_call/versions/compare", headers=user["h"], params={"a": 1, "b": 2})
    assert r.status_code == 200, r.text
    assert r.json()["type"] == "meeting_template:sales_call"


def test_unknown_template_name_is_rejected_before_compare_runs(client, user, db):
    _ended_session(client, user, db)
    r = client.get("/v1/sessions/sess-01/templates/not_a_real_template/versions/compare", headers=user["h"], params={"a": 1, "b": 2})
    assert r.status_code == 400


# --- Not found: missing artifact, missing version(s), auth -----------------------------------------------

def test_compare_404s_when_no_artifact_exists_yet(client, user, db):
    _ended_session(client, user, db)
    r = client.get("/v1/sessions/sess-01/decisions/versions/compare", headers=user["h"], params={"a": 1, "b": 2})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_compare_404s_when_one_version_does_not_exist(client, user, db, monkeypatch):
    _ended_session(client, user, db)
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result()))
    client.post("/v1/sessions/sess-01/decisions", headers=user["h"])
    r = client.get("/v1/sessions/sess-01/decisions/versions/compare", headers=user["h"], params={"a": 1, "b": 99})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "version_not_found"


def test_compare_requires_auth(client, user, db, monkeypatch):
    _ended_session(client, user, db)
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result()))
    client.post("/v1/sessions/sess-01/decisions", headers=user["h"])
    r = client.get("/v1/sessions/sess-01/decisions/versions/compare", params={"a": 1, "b": 1})
    assert r.status_code in (401, 403)


def test_compare_is_refused_for_a_session_owned_by_someone_else(client, user, db, monkeypatch):
    from tests.conftest import _register
    _ended_session(client, user, db)
    _patch_provider(monkeypatch, _FakeProvider(result=_decisions_result()))
    client.post("/v1/sessions/sess-01/decisions", headers=user["h"])
    other = _register(client, email="other-compare@example.com")
    r = client.get("/v1/sessions/sess-01/decisions/versions/compare", headers=other["h"], params={"a": 1, "b": 1})
    assert r.status_code == 404   # same "not found, not forbidden" convention as every other ownership check


def test_version_compare_unit_returns_none_for_a_missing_version():
    doc = {"_id": "x", "session_id": "s", "type": "decision_register",
           "versions": [{"version": 1, "status": "completed", "content": {}, "correction": None, "generation": None, "created_at": 1.0}]}
    assert intelligence.version_compare(doc, 1, 2) is None
    assert intelligence.version_compare(doc, 1, 1) is not None
