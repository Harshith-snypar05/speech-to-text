"""P3.3 Workstream D -- ActionProposal generation tests. Deterministic: mongomock only, no real LLM call,
no real Jira call (mocked providers, no httpx.post ever invoked for issue creation -- proven explicitly
below)."""
import threading
import time

import mongomock
import pytest
from bson import ObjectId

from app import action_proposals as ap
from app import connectors as conn
from app import db as dbmod
from app import workspaces as ws
from app.db import ensure_indexes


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


def _jira_connector(db, owner):
    identity = ws.resolve_workspace_identity(db, owner, None)
    return conn.create_connector(db, identity, "jira", str(owner["_id"]))


def _google_connector(db, owner):
    identity = ws.resolve_workspace_identity(db, owner, None)
    return conn.create_connector(db, identity, "google_calendar", str(owner["_id"]))


def _action_items_artifact(db, session_id, items, version=1):
    now = time.time()
    version_doc = {"version": version, "status": "completed",
                    "content": {"action_items": items, "uncertainties": []}, "correction": None,
                    "generation": {"provider": "test", "model": "m", "prompt_version": 1, "started_at": now, "completed_at": now, "error": None},
                    "created_at": now}
    doc_id = db.artifacts.insert_one({"session_id": session_id, "owner_id": "irrelevant", "type": "action_items",
                                       "version_counter": version, "versions": [version_doc],
                                       "created_at": now, "updated_at": now}).inserted_id
    return db.artifacts.find_one({"_id": doc_id})


def _item(task="Write tests", owner="Alice", due_date="2026-12-31", status="open", evidence_seqs=None):
    """Real stored shape (`intelligence._validate_claim`'s output): `evidence`, a list of
    `{seq, text, created_at}` -- never a raw `evidence_seqs` field, which does not survive into stored
    content."""
    seqs = evidence_seqs if evidence_seqs is not None else [5]
    return {"task": task, "owner": owner, "due_date": due_date, "status": status,
            "evidence": [{"seq": s, "text": f"line {s}", "created_at": 1.0} for s in seqs]}


def _generate(db, user, connector, session_id, version=1, index=0, **kw):
    kw.setdefault("project_key", "ENG")
    kw.setdefault("issue_type", "Task")
    return ap.generate_action_proposal(db, str(user["_id"]), str(connector["_id"]), session_id, version, index, **kw)


# ---------------------------------------------------------------------------------- mapping

def test_valid_action_item_maps_to_the_expected_payload(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    artifact = _action_items_artifact(db, session_id, [_item(task="Ship the PR", owner="Bob", due_date="2027-01-15", evidence_seqs=[3, 4])])

    doc = _generate(db, owner, connector, session_id, priority="High", labels=["backend"])
    fields = doc["payload"]["fields"]
    assert fields["project"] == {"key": "ENG"}
    assert fields["issuetype"] == {"name": "Task"}
    assert fields["summary"] == "Ship the PR"
    assert fields["duedate"] == "2027-01-15"
    assert fields["priority"] == {"name": "High"}
    assert fields["labels"] == ["backend"]
    assert str(artifact["_id"]) in fields["description"]
    assert "[3, 4]" in fields["description"]
    assert "assignee" not in fields  # never invented -- see module docstring
    assert doc["suggested_owner"] == "Bob"
    assert doc["status"] == "pending_approval"
    assert doc["evidence_seqs"] == [3, 4]


def test_missing_task_is_a_validation_error_not_a_fabricated_summary(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item(task="")])
    with pytest.raises(ap.MissingRequiredField):
        _generate(db, owner, connector, session_id)


def test_missing_owner_is_not_fatal_and_is_surfaced_as_suggested_owner_only(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item(owner=None)])
    doc = _generate(db, owner, connector, session_id)
    assert doc["suggested_owner"] is None
    assert "assignee" not in doc["payload"]["fields"]


def test_missing_due_date_simply_omits_duedate_field(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item(due_date=None)])
    doc = _generate(db, owner, connector, session_id)
    assert "duedate" not in doc["payload"]["fields"]


def test_missing_project_key_raises_validation_error(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    with pytest.raises(ap.MissingJiraConfiguration):
        _generate(db, owner, connector, session_id, project_key="")


def test_missing_issue_type_raises_validation_error(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    with pytest.raises(ap.MissingJiraConfiguration):
        _generate(db, owner, connector, session_id, issue_type="")


def test_unsupported_action_item_status_is_rejected(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item(status="done"), _item(status="cancelled")])
    with pytest.raises(ap.ActionItemNotEligible):
        _generate(db, owner, connector, session_id, index=0)
    with pytest.raises(ap.ActionItemNotEligible):
        _generate(db, owner, connector, session_id, index=1)


def test_evidence_references_are_preserved_exactly(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item(evidence_seqs=[1, 2, 9])])
    doc = _generate(db, owner, connector, session_id)
    assert doc["evidence_seqs"] == [1, 2, 9]


def test_connector_must_be_a_jira_connector(db):
    owner = _make_user(db)
    connector = _google_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    with pytest.raises(ap.MissingJiraConfiguration):
        _generate(db, owner, connector, session_id)


# ---------------------------------------------------------------------------------- source integrity

def test_source_artifact_is_unchanged_after_proposal_generation(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    before = db.artifacts.find_one({"session_id": session_id, "type": "action_items"})
    _generate(db, owner, connector, session_id)
    after = db.artifacts.find_one({"session_id": session_id, "type": "action_items"})
    assert before == after


def test_proposal_records_correct_artifact_version_and_session_reference(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    artifact = _action_items_artifact(db, session_id, [_item()], version=1)
    doc = _generate(db, owner, connector, session_id, version=1)
    assert doc["artifact_id"] == artifact["_id"]
    assert doc["artifact_version"] == 1
    assert doc["session_id"] == session_id


def test_proposal_records_correct_source_action_item_index(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item(task="First"), _item(task="Second")])
    doc0 = _generate(db, owner, connector, session_id, index=0)
    doc1 = _generate(db, owner, connector, session_id, index=1)
    assert doc0["payload"]["fields"]["summary"] == "First"
    assert doc1["payload"]["fields"]["summary"] == "Second"
    assert doc0["action_item_index"] == 0
    assert doc1["action_item_index"] == 1


# ---------------------------------------------------------------------------------- idempotency

def test_repeated_generation_against_the_same_source_returns_the_same_proposal(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    first = _generate(db, owner, connector, session_id)
    second = _generate(db, owner, connector, session_id)
    assert first["_id"] == second["_id"]
    assert db[ap.COLLECTION].count_documents({}) == 1


def test_repeated_generation_with_different_project_or_issue_type_does_not_overwrite_the_original(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    first = _generate(db, owner, connector, session_id, project_key="ENG", issue_type="Task")
    second = _generate(db, owner, connector, session_id, project_key="OPS", issue_type="Bug")
    assert second["payload"]["fields"]["project"] == {"key": "ENG"}
    assert first["_id"] == second["_id"]


def test_concurrent_generation_against_the_same_source_creates_exactly_one_proposal(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])

    barrier = threading.Barrier(2)
    results = []

    def worker():
        barrier.wait()
        results.append(_generate(db, owner, connector, session_id))

    t1, t2 = threading.Thread(target=worker), threading.Thread(target=worker)
    t1.start(); t2.start(); t1.join(); t2.join()

    assert db[ap.COLLECTION].count_documents({}) == 1
    assert results[0]["_id"] == results[1]["_id"]


def test_a_newer_artifact_version_gets_its_own_distinct_proposal(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    doc = _action_items_artifact(db, session_id, [_item(task="v1 task")], version=1)
    db.artifacts.update_one({"_id": doc["_id"]}, {"$push": {"versions": {
        "version": 2, "status": "completed", "content": {"action_items": [_item(task="v2 task")], "uncertainties": []},
        "correction": None, "generation": {"provider": "test", "model": "m", "prompt_version": 1,
                                            "started_at": time.time(), "completed_at": time.time(), "error": None},
        "created_at": time.time()}}, "$set": {"version_counter": 2}})

    v1_proposal = _generate(db, owner, connector, session_id, version=1)
    v2_proposal = _generate(db, owner, connector, session_id, version=2)
    assert v1_proposal["_id"] != v2_proposal["_id"]
    assert v1_proposal["payload"]["fields"]["summary"] == "v1 task"
    assert v2_proposal["payload"]["fields"]["summary"] == "v2 task"
    assert db[ap.COLLECTION].count_documents({}) == 2


def test_a_correction_to_the_same_version_does_not_create_a_second_proposal(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    doc = _action_items_artifact(db, session_id, [_item(task="Original task")], version=1)
    original = _generate(db, owner, connector, session_id, version=1)

    db.artifacts.update_one({"_id": doc["_id"], "versions.version": 1},
                             {"$set": {"versions.$.correction": {"content": {"action_items": [_item(task="Corrected task")], "uncertainties": []}, "corrected_at": time.time()}}})
    again = _generate(db, owner, connector, session_id, version=1)
    assert again["_id"] == original["_id"]
    assert again["payload"]["fields"]["summary"] == "Original task"  # immutable once created -- see module docstring
    assert db[ap.COLLECTION].count_documents({}) == 1


def test_duplicate_source_action_items_at_different_indices_each_get_their_own_proposal(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item(task="Send the notes"), _item(task="Send the notes")])
    doc0 = _generate(db, owner, connector, session_id, index=0)
    doc1 = _generate(db, owner, connector, session_id, index=1)
    assert doc0["_id"] != doc1["_id"]
    assert db[ap.COLLECTION].count_documents({}) == 2


# ---------------------------------------------------------------------------------- lifecycle

def test_proposal_is_always_created_pending_approval(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    doc = _generate(db, owner, connector, session_id)
    assert doc["status"] == "pending_approval"
    assert doc["approving_user_id"] is None
    assert doc["approved_at"] is None
    assert doc["external_provider_reference"] is None
    assert doc["result_detail"] is None


def test_proposal_remains_pending_approval_after_inspection(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    created = _generate(db, owner, connector, session_id)
    fetched = ap.get_action_proposal_for_caller(db, str(owner["_id"]), str(created["_id"]))
    assert fetched["status"] == "pending_approval"


def test_no_function_in_the_module_can_move_a_proposal_past_pending_approval():
    """Static proof: the only status literal written anywhere in this module is 'pending_approval'."""
    import inspect
    source = inspect.getsource(ap)
    assert "pending_approval" in source
    for forbidden in ("\"approved\"", "'approved'", "\"executing\"", "'executing'", "\"succeeded\"", "'succeeded'"):
        assert forbidden not in source


# ---------------------------------------------------------------------------------- security

def test_generation_rejects_a_session_the_caller_does_not_own(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    stranger = _make_user(db)
    with pytest.raises(ap.ActionProposalNotFound):
        _generate(db, stranger, connector, session_id)


def test_cross_user_cannot_generate_against_anothers_connector(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    other_owner = _make_user(db)
    other_session = _make_session(db, str(other_owner["_id"]))
    with pytest.raises(ap.ActionProposalNotFound):
        _generate(db, other_owner, connector, other_session)


def test_cross_workspace_member_cannot_retrieve_a_proposal(db):
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    doc = _generate(db, owner, connector, session_id)
    stranger = _make_user(db)
    with pytest.raises(ap.ActionProposalNotFound):
        ap.get_action_proposal_for_caller(db, str(stranger["_id"]), str(doc["_id"]))


def test_invalid_proposal_identifier_is_not_found_not_a_crash(db):
    owner = _make_user(db)
    with pytest.raises(ap.ActionProposalNotFound):
        ap.get_action_proposal_for_caller(db, str(owner["_id"]), "not-an-object-id")


def test_revoked_connector_still_permits_retrieval_and_new_generation_since_neither_touches_credentials(db):
    """Generation is a pure local transformation -- it never reads a credential, never calls Jira -- so a
    revoked connector's own OWNER/ADMIN role (unaffected by credential revocation, which is a separate
    concept from workspace role) still authorizes both retrieval and generation. This is intentional, not
    an oversight: blocking a side-effect-free local draft because a *credential* was revoked would conflate
    two distinct concerns this project keeps separate everywhere else."""
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item(), _item(task="Second task")])
    created = _generate(db, owner, connector, session_id, index=0)
    db.connectors.update_one({"_id": connector["_id"]}, {"$set": {"status": "revoked"}})

    fetched = ap.get_action_proposal_for_caller(db, str(owner["_id"]), str(created["_id"]))
    assert fetched["_id"] == created["_id"]
    second = _generate(db, owner, connector, session_id, index=1)
    assert second["payload"]["fields"]["summary"] == "Second task"


def test_generation_succeeds_with_no_credential_ever_stored_for_the_connector(db):
    """Every other test in this file already proves this implicitly (none of them ever create a
    credential) -- this test names it explicitly for the required test-matrix coverage."""
    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    assert db.connector_credentials.count_documents({"connector_id": connector["_id"]}) == 0
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    doc = _generate(db, owner, connector, session_id)
    assert doc["status"] == "pending_approval"


# ---------------------------------------------------------------------------------- external-write prevention

def test_generation_never_calls_httpx_post_or_get(db, monkeypatch):
    import httpx

    def _boom(*a, **k):
        raise AssertionError("no HTTP call of any kind may happen during proposal generation")

    monkeypatch.setattr(httpx, "post", _boom)
    monkeypatch.setattr(httpx, "get", _boom)

    owner = _make_user(db)
    connector = _jira_connector(db, owner)
    session_id = _make_session(db, str(owner["_id"]))
    _action_items_artifact(db, session_id, [_item()])
    doc = _generate(db, owner, connector, session_id)
    assert doc["status"] == "pending_approval"

    ap.get_action_proposal_for_caller(db, str(owner["_id"]), str(doc["_id"]))


def test_no_issue_creation_update_or_delete_capable_function_exists_anywhere_in_this_module():
    """Static proof, same technique `test_google_calendar_adapter.py`'s own write-capability negative proof
    uses -- inspects the module's own source rather than trusting a behavioral test alone to catch every
    path."""
    import inspect
    source = inspect.getsource(ap)
    for forbidden in ("createIssue", "/rest/api/", "issue.create", "requests.post", "requests.put", "requests.delete"):
        assert forbidden not in source


# ---------------------------------------------------------------------------------- router-level (real HTTP)

def current_db():
    from app.db import get_db
    return get_db()


def db_user_lookup(user):
    return current_db().users.find_one({"_id": ObjectId(user["id"])})


def test_router_creates_a_pending_approval_proposal(client, user):
    owner_doc = db_user_lookup(user)
    d = current_db()
    connector = _jira_connector(d, owner_doc)
    session_id = _make_session(d, user["id"])
    _action_items_artifact(d, session_id, [_item(task="Router task")])

    r = client.post(f"/v1/sessions/{session_id}/action-proposals", headers=user["h"], json={
        "connector_id": str(connector["_id"]), "artifact_version": 1, "action_item_index": 0,
        "project_key": "ENG", "issue_type": "Task"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "pending_approval"
    assert body["payload"]["fields"]["summary"] == "Router task"


def test_router_returns_422_for_missing_jira_configuration(client, user):
    owner_doc = db_user_lookup(user)
    d = current_db()
    connector = _jira_connector(d, owner_doc)
    session_id = _make_session(d, user["id"])
    _action_items_artifact(d, session_id, [_item()])
    r = client.post(f"/v1/sessions/{session_id}/action-proposals", headers=user["h"], json={
        "connector_id": str(connector["_id"]), "artifact_version": 1, "action_item_index": 0,
        "project_key": "", "issue_type": "Task"})
    assert r.status_code == 422


def test_router_returns_404_for_a_session_the_caller_does_not_own(client, user):
    import tests.conftest as conftest
    other = conftest._register(client, email="other-proposal@example.com")
    d = current_db()
    other_doc = db_user_lookup(other)
    connector = _jira_connector(d, other_doc)
    session_id = _make_session(d, other["id"])
    _action_items_artifact(d, session_id, [_item()])
    r = client.post(f"/v1/sessions/{session_id}/action-proposals", headers=user["h"], json={
        "connector_id": str(connector["_id"]), "artifact_version": 1, "action_item_index": 0,
        "project_key": "ENG", "issue_type": "Task"})
    assert r.status_code == 404


def test_router_get_rejects_cross_user_retrieval(client, user):
    import tests.conftest as conftest
    owner_doc = db_user_lookup(user)
    d = current_db()
    connector = _jira_connector(d, owner_doc)
    session_id = _make_session(d, user["id"])
    _action_items_artifact(d, session_id, [_item()])
    r = client.post(f"/v1/sessions/{session_id}/action-proposals", headers=user["h"], json={
        "connector_id": str(connector["_id"]), "artifact_version": 1, "action_item_index": 0,
        "project_key": "ENG", "issue_type": "Task"})
    proposal_id = r.json()["_id"]

    stranger = conftest._register(client, email="stranger-proposal@example.com")
    r2 = client.get(f"/v1/action-proposals/{proposal_id}", headers=stranger["h"])
    assert r2.status_code == 404


def test_router_has_no_approval_or_execution_endpoint():
    from app.main import app
    paths = set(app.openapi()["paths"].keys())
    for forbidden in ("/v1/action-proposals/{proposal_id}/approve", "/v1/action-proposals/{proposal_id}/execute",
                       "/v1/action-proposals/{proposal_id}/reject"):
        assert forbidden not in paths


def test_router_never_exposes_a_credential_in_the_response(client, user):
    owner_doc = db_user_lookup(user)
    d = current_db()
    connector = _jira_connector(d, owner_doc)
    session_id = _make_session(d, user["id"])
    _action_items_artifact(d, session_id, [_item()])
    r = client.post(f"/v1/sessions/{session_id}/action-proposals", headers=user["h"], json={
        "connector_id": str(connector["_id"]), "artifact_version": 1, "action_item_index": 0,
        "project_key": "ENG", "issue_type": "Task"})
    assert r.status_code == 200, r.text
    assert "access_token" not in r.text
    assert "refresh_token" not in r.text
    assert "client_secret" not in r.text
