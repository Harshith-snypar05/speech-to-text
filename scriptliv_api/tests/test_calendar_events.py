"""P3.3 Workstream B -- calendar event/session association tests. mongomock only; no real network call."""
import threading
import time

import mongomock
import pytest
from bson import ObjectId

from app import calendar_events as ce
from app import connectors as conn
from app import db as dbmod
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


def _make_session(db, owner_id, session_id=None):
    session_id = session_id or f"sess-{ObjectId()}"
    db.sessions.insert_one({"session_id": session_id, "owner_id": owner_id, "started_at": time.time(), "title": "Standup"})
    return session_id


def _event(event_id="evt-1", start="2026-12-30T10:00:00-05:00", end="2026-12-30T11:00:00-05:00",
           time_zone="America/New_York", all_day=False, status="confirmed", attendee_count=3, title="Standup"):
    return CalendarEvent(external_event_id=event_id, title=title, start=start, end=end,
                          all_day=all_day, time_zone=time_zone, status=status, attendee_count=attendee_count)


def _personal_connector(db, owner):
    identity = ws.resolve_workspace_identity(db, owner, None)
    return conn.create_connector(db, identity, "google_calendar", str(owner["_id"]))


def _shared_connector(db, owner):
    workspace = ws.create_workspace(db, str(owner["_id"]), "Shared Workspace") if hasattr(ws, "create_workspace") else None
    if workspace is None:
        return _personal_connector(db, owner)
    identity = ws.resolve_workspace_identity(db, owner, str(workspace["_id"]))
    return conn.create_connector(db, identity, "google_calendar", str(owner["_id"]))


# ---------------------------------------------------------------------------------- valid association

def test_valid_association_creates_a_reference(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    doc = ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event())
    assert doc["session_id"] == session_id
    assert doc["external_event_id"] == "evt-1"
    assert doc["connector_id"] == connector["_id"]


def test_field_minimization_only_cached_fields_are_stored(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    doc = ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event())
    expected_keys = {"_id", "connector_id", "external_event_id", "owner_canonical", "title", "start", "end",
                      "all_day", "time_zone", "attendee_count", "session_id", "created_at", "updated_at"}
    assert set(doc.keys()) == expected_keys


def test_timezone_and_all_day_fields_are_preserved(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    doc = ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id,
                                       _event(all_day=True, time_zone=None, start="2026-12-25", end="2026-12-26"))
    assert doc["all_day"] is True
    assert doc["time_zone"] is None


# ---------------------------------------------------------------------------------- duplicate / idempotency

def test_repeated_association_for_the_same_event_updates_not_duplicates(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    first = ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(title="Standup"))
    second = ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(title="Standup (renamed)"))
    assert first["_id"] == second["_id"]
    assert second["title"] == "Standup (renamed)"
    assert db[ce.COLLECTION].count_documents({}) == 1


def test_changed_metadata_on_update_is_reflected(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(attendee_count=2))
    updated = ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(attendee_count=5))
    assert updated["attendee_count"] == 5


def test_concurrent_association_for_the_same_event_creates_exactly_one_reference(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    barrier = threading.Barrier(2)
    results = []

    def worker():
        barrier.wait()
        results.append(ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event()))

    t1, t2 = threading.Thread(target=worker), threading.Thread(target=worker)
    t1.start(); t2.start(); t1.join(); t2.join()
    assert db[ce.COLLECTION].count_documents({}) == 1
    assert results[0]["_id"] == results[1]["_id"]


# ---------------------------------------------------------------------------------- cancelled events

def test_cancelled_event_refuses_a_new_reference(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    with pytest.raises(ce.CalendarEventReferenceNotFound):
        ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(status="cancelled"))


def test_cancelled_status_is_allowed_on_an_update_to_an_existing_reference(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(status="confirmed"))
    updated = ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event(status="cancelled", title="Cancelled now"))
    assert updated["title"] == "Cancelled now"


# ---------------------------------------------------------------------------------- authorization

def test_stranger_cannot_associate_using_someone_elses_connector(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    stranger = _make_user(db)
    session_id = _make_session(db, str(stranger["_id"]))
    with pytest.raises(ce.CalendarEventReferenceNotFound):
        ce.associate_calendar_event(db, str(stranger["_id"]), str(connector["_id"]), session_id, _event())


def test_non_owned_session_is_rejected_even_with_a_valid_connector(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    other_owner = _make_user(db)
    other_session = _make_session(db, str(other_owner["_id"]))
    with pytest.raises(ce.CalendarEventReferenceNotFound):
        ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), other_session, _event())


def test_invalid_connector_id_is_not_found_not_a_crash(db):
    owner = _make_user(db)
    session_id = _make_session(db, str(owner["_id"]))
    with pytest.raises(ce.CalendarEventReferenceNotFound):
        ce.associate_calendar_event(db, str(owner["_id"]), "not-an-object-id", session_id, _event())


def test_invalid_session_id_is_not_found_not_a_crash(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    with pytest.raises(ce.CalendarEventReferenceNotFound):
        ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), "does-not-exist", _event())


def test_authorized_read_access_control(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    doc = ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event())
    fetched = ce.get_calendar_event_reference_for_caller(db, str(owner["_id"]), str(doc["_id"]))
    assert fetched["_id"] == doc["_id"]
    stranger = _make_user(db)
    with pytest.raises(ce.CalendarEventReferenceNotFound):
        ce.get_calendar_event_reference_for_caller(db, str(stranger["_id"]), str(doc["_id"]))


def test_invalid_reference_identifier_is_not_found_not_a_crash(db):
    owner = _make_user(db)
    with pytest.raises(ce.CalendarEventReferenceNotFound):
        ce.get_calendar_event_reference_for_caller(db, str(owner["_id"]), "not-an-object-id")


# ---------------------------------------------------------------------------------- ambiguous-matching (pure function)

def test_find_candidates_none_when_no_overlap():
    events = [_event(start="2026-12-30T14:00:00-05:00", end="2026-12-30T15:00:00-05:00")]
    result = ce.find_candidate_events_for_session(events, session_start_epoch=1798700000, session_end_epoch=1798700600)
    assert result.status == "none"


def test_find_candidates_unambiguous_single_overlap():
    import datetime
    session_start = datetime.datetime(2026, 12, 30, 10, 0, tzinfo=datetime.timezone.utc).timestamp()
    session_end = session_start + 1800
    events = [_event(event_id="evt-a", start="2026-12-30T10:00:00+00:00", end="2026-12-30T10:30:00+00:00")]
    result = ce.find_candidate_events_for_session(events, session_start, session_end)
    assert result.status == "unambiguous"
    assert len(result.candidates) == 1


def test_find_candidates_ambiguous_multiple_overlaps():
    import datetime
    session_start = datetime.datetime(2026, 12, 30, 10, 0, tzinfo=datetime.timezone.utc).timestamp()
    session_end = session_start + 1800
    events = [
        _event(event_id="evt-a", start="2026-12-30T10:00:00+00:00", end="2026-12-30T10:30:00+00:00"),
        _event(event_id="evt-b", start="2026-12-30T10:05:00+00:00", end="2026-12-30T10:35:00+00:00"),
    ]
    result = ce.find_candidate_events_for_session(events, session_start, session_end)
    assert result.status == "ambiguous"
    assert len(result.candidates) == 2


def test_find_candidates_excludes_cancelled_events():
    import datetime
    session_start = datetime.datetime(2026, 12, 30, 10, 0, tzinfo=datetime.timezone.utc).timestamp()
    events = [_event(start="2026-12-30T10:00:00+00:00", end="2026-12-30T10:30:00+00:00", status="cancelled")]
    result = ce.find_candidate_events_for_session(events, session_start, session_start + 1800)
    assert result.status == "none"


def test_find_candidates_excludes_all_day_events():
    import datetime
    session_start = datetime.datetime(2026, 12, 30, 10, 0, tzinfo=datetime.timezone.utc).timestamp()
    events = [_event(all_day=True, start="2026-12-30", end="2026-12-31")]
    result = ce.find_candidate_events_for_session(events, session_start, session_start + 1800)
    assert result.status == "none"


def test_find_candidates_never_uses_title_for_matching():
    import datetime
    session_start = datetime.datetime(2026, 12, 30, 10, 0, tzinfo=datetime.timezone.utc).timestamp()
    events = [_event(title="Completely unrelated title", start="2026-12-30T10:00:00+00:00", end="2026-12-30T10:30:00+00:00")]
    result = ce.find_candidate_events_for_session(events, session_start, session_start + 1800)
    assert result.status == "unambiguous"   # matched purely on time overlap, title never inspected


def test_find_candidates_tolerance_window_allows_a_late_start():
    import datetime
    session_start = datetime.datetime(2026, 12, 30, 10, 10, tzinfo=datetime.timezone.utc).timestamp()  # started 10 min late
    events = [_event(start="2026-12-30T10:00:00+00:00", end="2026-12-30T10:30:00+00:00")]
    result = ce.find_candidate_events_for_session(events, session_start, session_start + 1200, tolerance_seconds=900)
    assert result.status == "unambiguous"


# ---------------------------------------------------------------------------------- revocation retention

def test_reference_survives_connector_revocation(db):
    from app import credentials as creds
    from app import oauth_foundation as found
    from app import oauth_providers as providers
    from app import google_calendar_adapter as gcal

    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    doc = ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event())

    providers.register_provider(providers.ProviderConfig(
        provider="google_calendar", authorization_endpoint=gcal.AUTHORIZATION_ENDPOINT,
        token_endpoint=gcal.TOKEN_ENDPOINT, client_id="client-123", client_secret="sekret",
        redirect_uri="https://scriptliv.test/callback", scopes=[gcal.READONLY_SCOPE]))
    found.register_adapters("google_calendar", found.AdapterSet(
        found.DisconnectedAdapter(), found.DisconnectedAdapter(), found.DisconnectedAdapter(), found.DisconnectedAdapter()))
    try:
        found.revoke_credential(db, "google_calendar", connector["_id"], "access-token-value")
        still_there = db[ce.COLLECTION].find_one({"_id": doc["_id"]})
        assert still_there is not None
        assert still_there["session_id"] == session_id
    finally:
        providers.clear_registry()
        found.clear_adapter_registry()


# ---------------------------------------------------------------------------------- session-deletion cascade

def test_delete_references_for_session_removes_all_of_them(db):
    owner = _make_user(db)
    connector = _personal_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    ce.associate_calendar_event(db, str(owner["_id"]), str(connector["_id"]), session_id, _event())
    deleted = ce.delete_references_for_session(db, session_id)
    assert deleted == 1
    assert db[ce.COLLECTION].count_documents({"session_id": session_id}) == 0


def test_delete_references_for_session_is_a_no_op_for_a_session_with_none(db):
    assert ce.delete_references_for_session(db, "sess-with-no-reference") == 0


def test_deleting_a_session_via_the_real_router_cascades_to_its_calendar_reference(client, user):
    from app.db import get_db
    db = get_db()
    owner_doc = db.users.find_one({"email": user["email"]}) if "email" in user else db.users.find_one({"_id": ObjectId(user["id"])})
    connector = _personal_connector(db, owner_doc)
    session_id = _make_session(db, user["id"])
    doc = ce.associate_calendar_event(db, user["id"], str(connector["_id"]), session_id, _event())
    r = client.delete(f"/v1/sessions/{session_id}", headers=user["h"])
    assert r.status_code == 204
    assert db[ce.COLLECTION].find_one({"_id": doc["_id"]}) is None
