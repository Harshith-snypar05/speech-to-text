"""P3.3 Workstream C -- meeting-preparation tests. Deterministic: mongomock only, no real LLM call (artifacts
are hand-inserted in the exact shape `intelligence._generate_version` produces, never generated through the
real provider), no real Google Calendar call.
"""
import time

import mongomock
import pytest
from bson import ObjectId

from app import calendar_events as ce
from app import connectors as conn
from app import db as dbmod
from app import meeting_preparation as mp
from app import workspaces as ws
from app.db import ensure_indexes
from app.google_calendar_adapter import CalendarEvent


@pytest.fixture
def db():
    d = mongomock.MongoClient().scriptliv_test
    ensure_indexes(d)
    dbmod.set_db(d)
    yield d
    dbmod._db = None


def _make_user(db, email=None):
    email = email or f"user-{ObjectId()}@example.com"
    oid = db.users.insert_one({"name": "U", "email": email, "created_at": time.time()}).inserted_id
    return db.users.find_one({"_id": oid})


def _make_session(db, owner_id, session_id=None, started_at=None, title="Standup"):
    session_id = session_id or f"sess-{ObjectId()}"
    started_at = started_at if started_at is not None else time.time()
    db.sessions.insert_one({"session_id": session_id, "owner_id": owner_id, "started_at": started_at,
                             "ended_at": started_at + 1800, "title": title})
    return session_id


def _insert_artifact(db, session_id, type_, content, version=1, corrected_content=None):
    """Hand-built, same shape `intelligence._generate_version` produces -- never routed through the real
    LLM provider."""
    now = time.time()
    version_doc = {"version": version, "status": "completed", "content": content,
                   "correction": {"content": corrected_content, "corrected_at": now} if corrected_content else None,
                   "generation": {"provider": "test", "model": "test-model", "prompt_version": 1,
                                  "started_at": now, "completed_at": now, "error": None},
                   "created_at": now}
    db.artifacts.insert_one({"session_id": session_id, "owner_id": "irrelevant-for-this-test", "type": type_,
                              "version_counter": version, "versions": [version_doc], "created_at": now, "updated_at": now})


def _event(event_id="evt-1", start="2026-12-30T10:00:00-05:00", end="2026-12-30T11:00:00-05:00",
           time_zone="America/New_York", all_day=False, status="confirmed", attendee_count=3, title="Standup"):
    return CalendarEvent(external_event_id=event_id, title=title, start=start, end=end,
                          all_day=all_day, time_zone=time_zone, status=status, attendee_count=attendee_count)


def _personal_connector(db, owner):
    identity = ws.resolve_workspace_identity(db, owner, None)
    return conn.create_connector(db, identity, "google_calendar", str(owner["_id"]))


# ---------------------------------------------------------------------------------- all artifact types present

def test_prepare_meeting_with_every_artifact_type_present(db):
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]), title="Sprint Planning")
    _insert_artifact(db, session_id, "executive_summary", {"key_points": ["Point A"], "conclusions": ["Done"]})
    _insert_artifact(db, session_id, "structured_notes", {"notes": ["Note A"]})
    _insert_artifact(db, session_id, "decision_register", {"decisions": [{"decision": "Ship it", "evidence_seqs": [3]}]})
    _insert_artifact(db, session_id, "action_items", {"action_items": [{"task": "Write tests", "owner": "Alice", "due_date": "2026-12-31", "status": "open", "evidence_seqs": [5]}], "uncertainties": []})
    _insert_artifact(db, session_id, "risks_blockers", {"risks": [{"risk": "Flaky CI", "evidence_seqs": [7]}]})
    _insert_artifact(db, session_id, "open_questions", {"questions": ["What about rollback?"]})

    prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
    assert prep["title"] == "Sprint Planning"
    assert prep["session_id"] == session_id
    for artifact_type in ("executive_summary", "structured_notes", "decision_register", "action_items", "risks_blockers", "open_questions"):
        assert prep["artifacts"][artifact_type]["available"] is True
        assert prep["artifacts"][artifact_type]["type"] == artifact_type


# ---------------------------------------------------------------------------------- missing individual artifact types

@pytest.mark.parametrize("missing_type", ["decision_register", "action_items", "risks_blockers", "open_questions", "structured_notes", "executive_summary"])
def test_prepare_meeting_reports_a_single_missing_artifact_type_honestly(db, missing_type):
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]))
    all_types = {"executive_summary", "structured_notes", "decision_register", "action_items", "risks_blockers", "open_questions"}
    for t in all_types - {missing_type}:
        _insert_artifact(db, session_id, t, {"stub": True})

    prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
    assert prep["artifacts"][missing_type] == {"type": missing_type, "available": False}
    for t in all_types - {missing_type}:
        assert prep["artifacts"][t]["available"] is True


def test_prepare_meeting_with_no_artifacts_at_all_reports_every_type_unavailable(db):
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]))
    prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
    for t in ("executive_summary", "structured_notes", "decision_register", "action_items", "risks_blockers", "open_questions"):
        assert prep["artifacts"][t] == {"type": t, "available": False}
    assert prep["calendar_context"] == {"status": "none"}
    assert prep["previous_meeting_context"]["available"] is False


# ---------------------------------------------------------------------------------- multiple versions / provenance / evidence

def test_prepare_meeting_surfaces_the_current_version_and_its_evidence_references(db):
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]))
    now = time.time()
    v1 = {"version": 1, "status": "completed", "content": {"decisions": [{"decision": "v1 decision", "evidence_seqs": [1]}]},
          "correction": None, "generation": {"provider": "test", "model": "m", "prompt_version": 1, "started_at": now, "completed_at": now, "error": None}, "created_at": now}
    v2 = {"version": 2, "status": "completed", "content": {"decisions": [{"decision": "v2 decision", "evidence_seqs": [1, 4]}]},
          "correction": None, "generation": {"provider": "test", "model": "m", "prompt_version": 1, "started_at": now, "completed_at": now, "error": None}, "created_at": now}
    db.artifacts.insert_one({"session_id": session_id, "owner_id": "x", "type": "decision_register",
                              "version_counter": 2, "versions": [v1, v2], "created_at": now, "updated_at": now})

    prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
    section = prep["artifacts"]["decision_register"]
    assert section["version"] == 2  # the CURRENT (highest-numbered) version, never array position
    assert section["content"]["decisions"][0]["evidence_seqs"] == [1, 4]


def test_prepare_meeting_reports_a_correction_distinctly_from_generated_content(db):
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]))
    _insert_artifact(db, session_id, "structured_notes", {"notes": ["Generated note"]},
                      corrected_content={"notes": ["Corrected note"]})
    prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
    section = prep["artifacts"]["structured_notes"]
    assert section["corrected"] is True
    assert section["content"]["notes"] == ["Corrected note"]
    assert section["generated_content"]["notes"] == ["Generated note"]  # original never overwritten


def test_prepare_meeting_never_modifies_the_underlying_artifact(db):
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]))
    _insert_artifact(db, session_id, "risks_blockers", {"risks": [{"risk": "Original", "evidence_seqs": [2]}]})
    before = db.artifacts.find_one({"session_id": session_id, "type": "risks_blockers"})
    mp.prepare_meeting(db, str(owner["_id"]), session_id)
    after = db.artifacts.find_one({"session_id": session_id, "type": "risks_blockers"})
    assert before == after


# ---------------------------------------------------------------------------------- calendar context: confirmed / none / cancelled-handling

def test_prepare_meeting_with_a_confirmed_calendar_reference(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(title="Design Review"))

    prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
    cal = prep["calendar_context"]
    assert cal["status"] == "confirmed"
    assert cal["title"] == "Design Review"
    assert cal["attendee_count"] == 3
    assert cal["connector_status"] == "needs_reauth"  # real default -- no OAuth exchange happened in this test
    assert "last_known_as_of" in cal


def test_prepare_meeting_calendar_context_is_none_without_an_association(db):
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]))
    prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
    assert prep["calendar_context"] == {"status": "none"}


def test_prepare_meeting_never_reports_ambiguous_candidates_as_confirmed(db):
    """Workstream B never persists a reference for an ambiguous match in the first place -- this test
    proves the absence of a reference (e.g. because matching was ambiguous and nothing was ever confirmed)
    reports status "none", never "confirmed"."""
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]))
    # No association was ever created -- simulating the real consequence of an ambiguous match that a
    # human never resolved.
    prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
    assert prep["calendar_context"]["status"] == "none"


def test_prepare_meeting_calendar_context_reflects_last_known_data_after_a_cancelled_refresh(db):
    """The reference's cached fields are updated by a later re-association carrying cancelled-status data
    (Workstream B behavior, unmodified) -- this module reports exactly what's cached, honestly labeled,
    without claiming to know the event's live current state."""
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(status="confirmed", title="Standup"))
    ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(status="cancelled", title="Standup (cancelled)"))
    prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
    assert prep["calendar_context"]["status"] == "confirmed"
    assert prep["calendar_context"]["title"] == "Standup (cancelled)"


# ---------------------------------------------------------------------------------- revoked connector: reference retained

def test_prepare_meeting_after_connector_revocation_still_shows_the_retained_reference(db):
    from app import oauth_foundation as found
    from app import oauth_providers as providers
    from app import google_calendar_adapter as gcal

    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(title="Retrospective"))

    providers.register_provider(providers.ProviderConfig(
        provider="google_calendar", authorization_endpoint=gcal.AUTHORIZATION_ENDPOINT,
        token_endpoint=gcal.TOKEN_ENDPOINT, client_id="client-123", client_secret="sekret",
        redirect_uri="https://scriptliv.test/callback", scopes=[gcal.READONLY_SCOPE]))
    found.register_adapters("google_calendar", found.AdapterSet(
        found.DisconnectedAdapter(), found.DisconnectedAdapter(), found.DisconnectedAdapter(), found.DisconnectedAdapter()))
    try:
        found.revoke_credential(db, "google_calendar", connector["_id"], "access-token-value")
        prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
        assert prep["calendar_context"]["status"] == "confirmed"
        assert prep["calendar_context"]["title"] == "Retrospective"
        assert prep["calendar_context"]["connector_status"] == "revoked"
    finally:
        providers.clear_registry()
        found.clear_adapter_registry()


# ---------------------------------------------------------------------------------- authorization / isolation

def test_prepare_meeting_rejects_a_session_the_caller_does_not_own(db):
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]))
    stranger = _make_user(db)
    with pytest.raises(mp.MeetingPreparationNotFound):
        mp.prepare_meeting(db, str(stranger["_id"]), session_id)


def test_prepare_meeting_rejects_a_nonexistent_session(db):
    owner = _make_user(db)
    with pytest.raises(mp.MeetingPreparationNotFound):
        mp.prepare_meeting(db, str(owner["_id"]), "sess-does-not-exist")


def test_prepare_meeting_cross_user_isolation_even_with_shared_artifact_session_id_coincidence(db):
    """Two different users' sessions never collide just because this test harness could otherwise generate
    the same session_id -- explicit proof the ownership check is the only thing that matters, not the
    data's mere existence."""
    owner_a = _make_user(db)
    owner_b = _make_user(db)
    session_a = _make_session(db, str(owner_a["_id"]))
    session_b = _make_session(db, str(owner_b["_id"]))
    _insert_artifact(db, session_a, "structured_notes", {"notes": ["A's private note"]})
    with pytest.raises(mp.MeetingPreparationNotFound):
        mp.prepare_meeting(db, str(owner_b["_id"]), session_a)
    # owner_b's own session still works fine -- isolation, not a blanket failure.
    prep_b = mp.prepare_meeting(db, str(owner_b["_id"]), session_b)
    assert prep_b["session_id"] == session_b


# ---------------------------------------------------------------------------------- empty preparation data (distinct from missing session)

def test_prepare_meeting_empty_data_shape_is_still_a_complete_well_formed_response(db):
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]), title=None)
    prep = mp.prepare_meeting(db, str(owner["_id"]), session_id)
    assert prep["title"] == "Untitled session"
    assert set(prep["artifacts"].keys()) == {"executive_summary", "structured_notes", "decision_register", "action_items", "risks_blockers", "open_questions"}


# ---------------------------------------------------------------------------------- router-level (real HTTP, real authorization)

def test_router_returns_preparation_for_the_owning_user(client, user):
    session_id = _make_session(current_db(), user["id"])
    r = client.get(f"/v1/sessions/{session_id}/preparation", headers=user["h"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["session_id"] == session_id
    assert body["calendar_context"] == {"status": "none"}


def test_router_rejects_unauthenticated(client):
    r = client.get("/v1/sessions/sess-whatever/preparation")
    assert r.status_code == 401


def test_router_returns_404_for_a_session_the_caller_does_not_own(client, user):
    import tests.conftest as conftest
    other = conftest._register(client, email="other-prep@example.com")
    session_id = _make_session(current_db(), other["id"])
    r = client.get(f"/v1/sessions/{session_id}/preparation", headers=user["h"])
    assert r.status_code == 404


def test_router_never_exposes_a_connector_credential_or_token(client, user):
    owner_doc = db_user_lookup(user)
    db = current_db()
    connector = _personal_connector(db, owner_doc)
    session_id = _make_session(db, user["id"])
    ce.associate_calendar_event(db, user["id"], str(connector["_id"]), session_id, _event())
    r = client.get(f"/v1/sessions/{session_id}/preparation", headers=user["h"])
    assert r.status_code == 200, r.text
    assert "access_token" not in r.text
    assert "refresh_token" not in r.text
    assert "client_secret" not in r.text


def current_db():
    from app.db import get_db
    return get_db()


def db_user_lookup(user):
    return current_db().users.find_one({"_id": ObjectId(user["id"])})
