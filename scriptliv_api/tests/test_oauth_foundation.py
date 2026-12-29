"""P3.2.5 OAuth foundation orchestration tests (plan doc SS34/SS35) -- mongomock only, no real Keychain,
no real provider HTTP call, no real token exchange or credential persistence anywhere in this file."""
import threading
import time

import mongomock
import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app import credentials as creds
from app import oauth_foundation as found
from app import oauth_lifecycle as lifecycle
from app import oauth_providers as providers
from app.db import ensure_indexes


@pytest.fixture(autouse=True)
def _clear_registry():
    providers.clear_registry()
    yield
    providers.clear_registry()


@pytest.fixture
def db():
    d = mongomock.MongoClient().scriptliv_test
    ensure_indexes(d)
    return d


def _register_test_provider():
    providers.register_provider(providers.ProviderConfig(
        provider="test-provider", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read", "write"]))


def _fake_connector():
    return {"_id": ObjectId()}


def test_create_pending_authorization_persists_record_and_builds_url(db):
    _register_test_provider()
    connector = _fake_connector()
    url, state = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")
    assert "example.test/authorize" in url
    assert f"state={state}" in url
    assert "code_challenge=" in url
    assert "code_challenge_method=S256" in url
    doc = db.oauth_pending_states.find_one({"state": state})
    assert doc is not None
    assert doc["connector_id"] == connector["_id"]
    assert doc["used"] is False


def test_create_pending_authorization_raises_for_unregistered_provider(db):
    connector = _fake_connector()
    with pytest.raises(providers.ProviderNotConfigured):
        found.create_pending_authorization(db, connector, "never-registered", "test-user-id")


def test_authorization_url_never_contains_the_pkce_verifier(db):
    _register_test_provider()
    connector = _fake_connector()
    url, state = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")
    doc = db.oauth_pending_states.find_one({"state": state})
    assert doc["code_verifier"] not in url


def test_validate_callback_success(db):
    _register_test_provider()
    connector = _fake_connector()
    _, state = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")
    cb = lifecycle.OAuthCallbackRequest(state=state, code="auth-code-xyz")
    result = found.validate_callback(db, cb)
    assert result.connector_id == connector["_id"]
    assert result.provider == "test-provider"
    doc = db.oauth_pending_states.find_one({"state": state})
    assert doc["used"] is True


def test_validate_callback_rejects_replay(db):
    _register_test_provider()
    connector = _fake_connector()
    _, state = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")
    cb = lifecycle.OAuthCallbackRequest(state=state, code="auth-code-xyz")
    found.validate_callback(db, cb)
    with pytest.raises(lifecycle.OAuthStateError, match="replay"):
        found.validate_callback(db, cb)


def test_validate_callback_rejects_unknown_state(db):
    cb = lifecycle.OAuthCallbackRequest(state="never-issued", code="auth-code-xyz")
    with pytest.raises(lifecycle.OAuthStateError):
        found.validate_callback(db, cb)


def test_validate_callback_rejects_provider_error_response(db):
    _register_test_provider()
    connector = _fake_connector()
    _, state = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")
    cb = lifecycle.OAuthCallbackRequest(state=state, error="access_denied")
    with pytest.raises(ValueError, match="access_denied"):
        found.validate_callback(db, cb)


def test_validate_callback_rejects_missing_code(db):
    _register_test_provider()
    connector = _fake_connector()
    _, state = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")
    cb = lifecycle.OAuthCallbackRequest(state=state)
    with pytest.raises(ValueError, match="no authorization code"):
        found.validate_callback(db, cb)


def test_validate_callback_rejects_expired_state(db):
    _register_test_provider()
    connector = _fake_connector()
    _, state = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")
    cb = lifecycle.OAuthCallbackRequest(state=state, code="auth-code-xyz")
    far_future = time.time() + lifecycle.OAUTH_STATE_TTL_SECONDS + 3600
    with pytest.raises(lifecycle.OAuthStateError, match="expired"):
        found.validate_callback(db, cb, now=far_future)


def test_two_connectors_pending_states_are_isolated_by_state_value(db):
    """Context isolation: a state issued for connector A can never resolve to connector B, even though
    both pending records live in the same collection."""
    _register_test_provider()
    connector_a, connector_b = _fake_connector(), _fake_connector()
    _, state_a = found.create_pending_authorization(db, connector_a, "test-provider", "test-user-id-a")
    _, state_b = found.create_pending_authorization(db, connector_b, "test-provider", "test-user-id-b")
    result_a = found.validate_callback(db, lifecycle.OAuthCallbackRequest(state=state_a, code="c1"))
    result_b = found.validate_callback(db, lifecycle.OAuthCallbackRequest(state=state_b, code="c2"))
    assert result_a.connector_id == connector_a["_id"]
    assert result_b.connector_id == connector_b["_id"]
    assert result_a.connector_id != result_b.connector_id


# ---------------------------------------------------------------------------------- adapter contracts

def test_disconnected_adapter_raises_on_every_operation():
    """As of Stage 2, DisconnectedAdapter is the default for any provider with nothing registered --
    the error message now names the actual reason (no adapter registered for THIS provider), not the
    stale 'P3.2.4 is not owner-accepted' (P3.2.4 is in fact accepted as of 2026-12-28; that was never
    the real reason a provider stayed disconnected)."""
    adapter = found.DisconnectedAdapter()
    config = providers.ProviderConfig(provider="p", authorization_endpoint="https://example.test/a",
                                       token_endpoint="https://example.test/t", client_id="c",
                                       redirect_uri="https://scriptliv.test/cb", scopes=["read"])
    with pytest.raises(NotImplementedError, match="not implemented for provider 'p'"):
        adapter.exchange_code(config, "code", "verifier")
    with pytest.raises(NotImplementedError, match="not implemented for provider 'p'"):
        adapter.persist(None, None, ObjectId(), "p", None)
    with pytest.raises(NotImplementedError, match="not implemented for provider 'p'"):
        adapter.refresh(config, "refresh-token")
    with pytest.raises(NotImplementedError, match="not implemented for provider 'p'"):
        adapter.revoke(config, "token")


def test_get_adapters_defaults_to_disconnected_for_any_unregistered_provider():
    adapters = found.get_adapters("never-registered-provider")
    assert isinstance(adapters.exchange, found.DisconnectedAdapter)
    assert isinstance(adapters.persistence, found.DisconnectedAdapter)
    assert isinstance(adapters.refresh, found.DisconnectedAdapter)
    assert isinstance(adapters.revocation, found.DisconnectedAdapter)


def test_register_adapters_only_affects_the_named_provider():
    class _FakeExchange:
        def exchange_code(self, config, code, code_verifier):
            raise AssertionError("never actually called by this test")

    found.register_adapters("only-this-one", found.AdapterSet(
        exchange=_FakeExchange(), persistence=found.DisconnectedAdapter(),
        refresh=found.DisconnectedAdapter(), revocation=found.DisconnectedAdapter()))
    try:
        assert not isinstance(found.get_adapters("only-this-one").exchange, found.DisconnectedAdapter)
        assert isinstance(found.get_adapters("some-other-provider").exchange, found.DisconnectedAdapter)
    finally:
        found.clear_adapter_registry()


# ---------------------------------------------------------------------------------- SS35: atomic consumption / failure handling

def test_concurrent_callbacks_on_the_same_state_only_one_succeeds(db):
    """The actual race this section exists to close: two real threads calling validate_callback with the
    SAME state at (as close as Python threading allows) the same time. Exactly one must succeed; the
    other must see a clean rejection, never a second success."""
    _register_test_provider()
    connector = _fake_connector()
    _, state = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")

    results = []
    start_gate = threading.Barrier(2)

    def attempt():
        start_gate.wait()
        try:
            found.validate_callback(db, lifecycle.OAuthCallbackRequest(state=state, code="c"))
            results.append("success")
        except lifecycle.OAuthStateError:
            results.append("rejected")

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count("success") == 1
    assert results.count("rejected") == 1


def test_database_failure_during_consume_propagates_not_a_false_success(db, monkeypatch):
    """A database failure must never be swallowed into a false validation success."""
    _register_test_provider()
    connector = _fake_connector()
    _, state = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")

    def _raise(*a, **kw):
        raise ConnectionError("simulated database failure")

    monkeypatch.setattr(db[found.PENDING_STATE_COLLECTION], "find_one_and_update", _raise)
    with pytest.raises(ConnectionError):
        found.validate_callback(db, lifecycle.OAuthCallbackRequest(state=state, code="c"))


def test_create_pending_authorization_propagates_duplicate_state_insertion(db, monkeypatch):
    """A duplicate `state` value (the unique index's own job to prevent in practice; forced here to
    confirm the failure path) must propagate, never silently succeed or silently overwrite."""
    _register_test_provider()
    connector = _fake_connector()

    def _raise(*a, **kw):
        raise DuplicateKeyError("simulated duplicate state")

    monkeypatch.setattr(db[found.PENDING_STATE_COLLECTION], "insert_one", _raise)
    with pytest.raises(DuplicateKeyError):
        found.create_pending_authorization(db, connector, "test-provider", "test-user-id")


def test_rejected_callback_does_not_corrupt_an_unrelated_connectors_pending_state(db):
    """A failed/replayed callback against connector A's state must leave connector B's still-valid,
    still-unused pending state completely untouched."""
    _register_test_provider()
    connector_a, connector_b = _fake_connector(), _fake_connector()
    _, state_a = found.create_pending_authorization(db, connector_a, "test-provider", "test-user-id-a")
    _, state_b = found.create_pending_authorization(db, connector_b, "test-provider", "test-user-id-b")

    found.validate_callback(db, lifecycle.OAuthCallbackRequest(state=state_a, code="c1"))
    with pytest.raises(lifecycle.OAuthStateError, match="replay"):
        found.validate_callback(db, lifecycle.OAuthCallbackRequest(state=state_a, code="c1"))

    doc_b = db.oauth_pending_states.find_one({"state": state_b})
    assert doc_b["used"] is False
    result_b = found.validate_callback(db, lifecycle.OAuthCallbackRequest(state=state_b, code="c2"))
    assert result_b.connector_id == connector_b["_id"]


def test_sequential_replay_gives_a_specific_replay_error(db):
    _register_test_provider()
    connector = _fake_connector()
    _, state = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")
    found.validate_callback(db, lifecycle.OAuthCallbackRequest(state=state, code="c"))
    with pytest.raises(lifecycle.OAuthStateError, match="replay"):
        found.validate_callback(db, lifecycle.OAuthCallbackRequest(state=state, code="c"))


# ---------------------------------------------------------------------------------- SS34: redirect_uri integrity / scope validation

def test_authorization_url_always_uses_the_registered_redirect_uri(db):
    """There is no caller-supplied redirect_uri parameter anywhere in the connect flow -- this locks in
    that the authorization URL is always built from the registered ProviderConfig's own value, never
    from anything request-controlled, so a future change can't silently introduce one without this
    failing."""
    _register_test_provider()
    connector = _fake_connector()
    url, _ = found.create_pending_authorization(db, connector, "test-provider", "test-user-id")
    from urllib.parse import urlparse, parse_qs
    query = parse_qs(urlparse(url).query)
    assert query["redirect_uri"] == ["https://scriptliv.test/callback"]


def test_validate_granted_scopes_accepts_full_grant():
    found.validate_granted_scopes(requested=["read", "write"], granted=["read", "write"])


def test_validate_granted_scopes_accepts_extra_granted_scopes():
    found.validate_granted_scopes(requested=["read"], granted=["read", "write", "admin"])


def test_validate_granted_scopes_rejects_a_narrowed_grant():
    with pytest.raises(found.GrantedScopeError, match="write"):
        found.validate_granted_scopes(requested=["read", "write"], granted=["read"])


def test_validate_granted_scopes_rejects_an_empty_grant():
    with pytest.raises(found.GrantedScopeError):
        found.validate_granted_scopes(requested=["read"], granted=[])


# ---------------------------------------------------------------------------------- SS36 Stage 2: permission revalidation

from app import connectors as conn
from app import workspaces as ws


def _make_user(db, email):
    oid = db.users.insert_one({"name": "U", "email": email, "created_at": time.time()}).inserted_id
    return db.users.find_one({"_id": oid})


def test_revalidate_connector_permission_succeeds_while_membership_is_unchanged(db):
    owner = _make_user(db, "owner@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = ws.resolve_workspace_identity(db, owner, str(workspace["_id"]))
    connector = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    result = found.revalidate_connector_permission(db, str(owner["_id"]), connector["_id"])
    assert result["_id"] == connector["_id"]


def test_revalidate_connector_permission_raises_when_membership_is_removed_mid_flow(db):
    """The exact scenario this function exists for: a member who was admin when the OAuth flow started
    is removed from the workspace before the callback arrives."""
    owner = _make_user(db, "owner@example.com")
    admin = _make_user(db, "admin@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin["_id"]), "admin", "owner")
    identity = ws.resolve_workspace_identity(db, admin, str(workspace["_id"]))
    connector = conn.create_connector(db, identity, "jira", str(admin["_id"]))

    # Permission is valid right now -- this is the connect-time check passing.
    found.revalidate_connector_permission(db, str(admin["_id"]), connector["_id"])

    # Now simulate the real-world gap: the admin's membership is removed before the callback arrives.
    ws.remove_member(db, workspace["_id"], str(admin["_id"]), "owner")

    with pytest.raises(found.ConnectorPermissionRevoked):
        found.revalidate_connector_permission(db, str(admin["_id"]), connector["_id"])


# ---------------------------------------------------------------------------------- SS36 Stage 2: complete_authorization orchestration

class _FakeExchangeAdapter:
    def __init__(self, result=None, raise_exc=None):
        self._result = result
        self._raise = raise_exc

    def exchange_code(self, config, code, code_verifier):
        if self._raise:
            raise self._raise
        return self._result


class _FakePersistenceAdapter:
    def __init__(self):
        self.calls = []

    def persist(self, db, store, connector_id, provider, result):
        self.calls.append((connector_id, provider, result))
        return {"persisted": True}


def _setup_connector_and_pending(db, provider="jira"):
    owner = _make_user(db, "owner2@example.com")
    identity = ws.resolve_workspace_identity(db, owner, None)
    connector = conn.create_connector(db, identity, provider, str(owner["_id"]))
    providers.register_provider(providers.ProviderConfig(
        provider=provider, authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read:jira-work"]))
    _, state = found.create_pending_authorization(db, connector, provider, str(owner["_id"]))
    cb = lifecycle.OAuthCallbackRequest(state=state, code="auth-code-xyz")
    callback = found.validate_callback(db, cb)
    return owner, connector, callback


def test_complete_authorization_success_persists_and_audits(db):
    owner, connector, callback = _setup_connector_and_pending(db)
    exchange = _FakeExchangeAdapter(result=found.TokenExchangeResult(
        access_token="AT", refresh_token="RT", expires_at=time.time() + 3600, granted_scopes=["read:jira-work"]))
    persistence = _FakePersistenceAdapter()
    found.register_adapters("jira", found.AdapterSet(exchange, persistence, found.DisconnectedAdapter(), found.DisconnectedAdapter()))
    try:
        doc = found.complete_authorization(db, "mock-store", "jira", callback, "auth-code-xyz")
        assert doc == {"persisted": True}
        assert len(persistence.calls) == 1
        events = list(db.oauth_audit_events.find({"connector_id": connector["_id"]}))
        assert len(events) == 1
        assert events[0]["reason"] == "authorized"
        assert events[0]["new_status"] == "active"
        # SS36 gap fix: the connector's OWN status field (surfaced directly by GET /v1/connectors) must
        # reflect success too, not just the credential rows and the audit log.
        assert db.connectors.find_one({"_id": connector["_id"]})["status"] == "active"
    finally:
        found.clear_adapter_registry()


def test_complete_authorization_permission_revoked_persists_nothing(db):
    owner, connector, callback = _setup_connector_and_pending(db)
    ws.remove_member(db, connector["owner_workspace_id"], str(owner["_id"]), "owner") if connector.get("owner_workspace_id") else None
    # Personal connector: simulate revocation by deleting the connector itself instead.
    db.connectors.delete_one({"_id": connector["_id"]})
    exchange = _FakeExchangeAdapter()
    persistence = _FakePersistenceAdapter()
    found.register_adapters("jira", found.AdapterSet(exchange, persistence, found.DisconnectedAdapter(), found.DisconnectedAdapter()))
    try:
        with pytest.raises(found.ConnectorPermissionRevoked):
            found.complete_authorization(db, "mock-store", "jira", callback, "auth-code-xyz")
        assert persistence.calls == []
        events = list(db.oauth_audit_events.find({"connector_id": connector["_id"]}))
        assert len(events) == 1
        assert events[0]["reason"] == "authorization_failed"
    finally:
        found.clear_adapter_registry()


def test_complete_authorization_narrowed_scope_persists_nothing(db):
    owner, connector, callback = _setup_connector_and_pending(db)
    exchange = _FakeExchangeAdapter(result=found.TokenExchangeResult(
        access_token="AT", refresh_token="RT", expires_at=time.time() + 3600, granted_scopes=[]))  # narrowed to nothing
    persistence = _FakePersistenceAdapter()
    found.register_adapters("jira", found.AdapterSet(exchange, persistence, found.DisconnectedAdapter(), found.DisconnectedAdapter()))
    try:
        with pytest.raises(found.GrantedScopeError):
            found.complete_authorization(db, "mock-store", "jira", callback, "auth-code-xyz")
        assert persistence.calls == []
        events = list(db.oauth_audit_events.find({"connector_id": connector["_id"]}))
        assert len(events) == 1
        assert events[0]["reason"] == "authorization_failed"
        assert db.connectors.find_one({"_id": connector["_id"]})["status"] == "needs_reauth"
    finally:
        found.clear_adapter_registry()


def test_complete_authorization_exchange_failure_propagates_and_persists_nothing(db):
    owner, connector, callback = _setup_connector_and_pending(db)
    exchange = _FakeExchangeAdapter(raise_exc=RuntimeError("provider outage"))
    persistence = _FakePersistenceAdapter()
    found.register_adapters("jira", found.AdapterSet(exchange, persistence, found.DisconnectedAdapter(), found.DisconnectedAdapter()))
    try:
        with pytest.raises(RuntimeError):
            found.complete_authorization(db, "mock-store", "jira", callback, "auth-code-xyz")
        assert persistence.calls == []
    finally:
        found.clear_adapter_registry()


# ---------------------------------------------------------------------------------- SS36 Stage 2: atomic refresh coordination

def test_claim_credential_for_refresh_succeeds_once(db):
    cred_id = ObjectId()
    db.connector_credentials.insert_one({"_id": cred_id, "connector_id": ObjectId(), "credential_type": "oauth2_refresh_token"})
    assert found.claim_credential_for_refresh(db, cred_id) is True
    assert found.claim_credential_for_refresh(db, cred_id) is False  # already claimed
    found.release_credential_refresh_claim(db, cred_id)
    assert found.claim_credential_for_refresh(db, cred_id) is True  # claimable again after release


def test_concurrent_refresh_claims_only_one_succeeds(db):
    cred_id = ObjectId()
    db.connector_credentials.insert_one({"_id": cred_id, "connector_id": ObjectId(), "credential_type": "oauth2_refresh_token"})
    results = []
    start_gate = threading.Barrier(2)

    def attempt():
        start_gate.wait()
        results.append(found.claim_credential_for_refresh(db, cred_id))

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 1
    assert results.count(False) == 1


# ---------------------------------------------------------------------------------- SS36 Stage 2: revocation

def test_revoke_credential_sets_local_terminal_state_even_if_provider_call_fails(db):
    connector_id = ObjectId()
    db.connectors.insert_one({"_id": connector_id, "status": "active"})
    db.connector_credentials.insert_one({"_id": ObjectId(), "connector_id": connector_id, "credential_type": "oauth2_access_token", "status": "active"})
    providers.register_provider(providers.ProviderConfig(
        provider="jira", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read:jira-work"]))

    class _FailingRevocationAdapter:
        def revoke(self, config, token):
            raise RuntimeError("provider revoke endpoint down")

    found.register_adapters("jira", found.AdapterSet(
        found.DisconnectedAdapter(), found.DisconnectedAdapter(), found.DisconnectedAdapter(), _FailingRevocationAdapter()))
    try:
        provider_confirmed = found.revoke_credential(db, "jira", connector_id, "access-token-value")
        assert provider_confirmed is False
        # P3.2.6 gap closure: hard-deleted (P3.1 SS11), not soft-marked -- no row survives to check a status on.
        doc = db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_access_token"})
        assert doc is None
        events = list(db.oauth_audit_events.find({"connector_id": connector_id}))
        assert events[-1]["reason"] == "revoked_by_user"
        assert events[-1]["previous_status"] == "active"
    finally:
        found.clear_adapter_registry()


def test_revoke_credential_records_provider_confirmation_on_success(db):
    connector_id = ObjectId()
    db.connector_credentials.insert_one({"_id": ObjectId(), "connector_id": connector_id, "credential_type": "oauth2_access_token", "status": "active"})
    providers.register_provider(providers.ProviderConfig(
        provider="jira", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read:jira-work"]))

    class _SucceedingRevocationAdapter:
        def revoke(self, config, token):
            pass

    found.register_adapters("jira", found.AdapterSet(
        found.DisconnectedAdapter(), found.DisconnectedAdapter(), found.DisconnectedAdapter(), _SucceedingRevocationAdapter()))
    try:
        provider_confirmed = found.revoke_credential(db, "jira", connector_id, "access-token-value")
        assert provider_confirmed is True
    finally:
        found.clear_adapter_registry()


# ---------------------------------------------------------------------------------- SS36 gap fix: connectors.status mirrors credential state

def test_revoke_credential_also_updates_the_connector_status_field(db):
    """GET /v1/connectors surfaces `connectors.status` directly (app/routers/connectors.py) -- a revoke
    must flip it to "revoked" too, not just the credential rows, or a revoked connector would still be
    reported as whatever it was before."""
    owner = _make_user(db, "revoke-status-owner@example.com")
    identity = ws.resolve_workspace_identity(db, owner, None)
    connector = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    db.connectors.update_one({"_id": connector["_id"]}, {"$set": {"status": "active"}})
    db.connector_credentials.insert_one({"_id": ObjectId(), "connector_id": connector["_id"], "credential_type": "oauth2_access_token", "status": "active"})
    providers.register_provider(providers.ProviderConfig(
        provider="jira", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read:jira-work"]))
    found.register_adapters("jira", found.AdapterSet(
        found.DisconnectedAdapter(), found.DisconnectedAdapter(), found.DisconnectedAdapter(), found.DisconnectedAdapter()))
    try:
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        assert db.connectors.find_one({"_id": connector["_id"]})["status"] == "revoked"
    finally:
        found.clear_adapter_registry()


# ---------------------------------------------------------------------------------- SS36 gap fix: revocation audit-event accuracy

def _setup_revocable_connector(db, provider="jira", initial_status="active"):
    owner = _make_user(db, f"revoke-audit-{initial_status}-{ObjectId()}@example.com")
    identity = ws.resolve_workspace_identity(db, owner, None)
    connector = conn.create_connector(db, identity, provider, str(owner["_id"]))
    db.connectors.update_one({"_id": connector["_id"]}, {"$set": {"status": initial_status}})
    db.connector_credentials.insert_one({"_id": ObjectId(), "connector_id": connector["_id"],
                                          "credential_type": "oauth2_access_token", "status": initial_status})
    providers.register_provider(providers.ProviderConfig(
        provider=provider, authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read:jira-work"]))
    found.register_adapters(provider, found.AdapterSet(
        found.DisconnectedAdapter(), found.DisconnectedAdapter(), found.DisconnectedAdapter(), found.DisconnectedAdapter()))
    return connector


def test_first_revocation_records_exactly_one_active_to_revoked_transition(db):
    connector = _setup_revocable_connector(db)
    try:
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        events = list(db.oauth_audit_events.find({"connector_id": connector["_id"]}))
        assert len(events) == 1
        assert events[0]["previous_status"] == "active"
        assert events[0]["new_status"] == "revoked"
        assert events[0]["reason"] == "revoked_by_user"
    finally:
        found.clear_adapter_registry()


def test_repeated_revocation_does_not_record_a_false_second_transition(db):
    connector = _setup_revocable_connector(db)
    try:
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        events = list(db.oauth_audit_events.find({"connector_id": connector["_id"]}).sort("at", 1))
        assert len(events) == 2
        # Exactly ONE genuine transition is ever recorded, regardless of how many times revoke is called.
        transitions = [e for e in events if e["reason"] == "revoked_by_user"]
        assert len(transitions) == 1
        assert transitions[0]["previous_status"] == "active"
        assert transitions[0]["new_status"] == "revoked"
    finally:
        found.clear_adapter_registry()


def test_repeated_revocation_is_represented_accurately_as_a_repeat_not_a_transition(db):
    connector = _setup_revocable_connector(db)
    try:
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        events = list(db.oauth_audit_events.find({"connector_id": connector["_id"]}).sort("at", 1))
        repeats = [e for e in events if e["reason"] == "revocation_repeated"]
        assert len(repeats) == 1
        assert repeats[0]["previous_status"] == "revoked"
        assert repeats[0]["new_status"] == "revoked"
    finally:
        found.clear_adapter_registry()


def test_connector_stays_revoked_and_credential_stays_deleted_after_repeated_revocation_requests(db):
    connector = _setup_revocable_connector(db)
    try:
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        assert db.connectors.find_one({"_id": connector["_id"]})["status"] == "revoked"
        cred = db.connector_credentials.find_one({"connector_id": connector["_id"], "credential_type": "oauth2_access_token"})
        assert cred is None
    finally:
        found.clear_adapter_registry()


def test_revoke_credential_deletes_the_encrypted_credential_material(db):
    """P3.1 SS11 (already-approved, cross-checked against P3.2.6 §12): revocation must delete the
    ConnectorCredential's encrypted material immediately, irreversibly -- not soft-delete it. Dedicated,
    unambiguous test for exactly this requirement, independent of the audit/connector-status assertions
    covered elsewhere."""
    connector = _setup_revocable_connector(db)
    db.connector_credentials.insert_one({"_id": ObjectId(), "connector_id": connector["_id"],
                                          "credential_type": "oauth2_refresh_token", "status": "active"})
    try:
        before = db.connector_credentials.count_documents({"connector_id": connector["_id"]})
        assert before == 2   # access + refresh rows both present before revocation
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        after = db.connector_credentials.count_documents({"connector_id": connector["_id"]})
        assert after == 0   # both rows gone, not merely status-flagged
    finally:
        found.clear_adapter_registry()


def test_refresh_refuses_a_revoked_credential_at_the_foundation_level(db):
    """Router-level coverage of this already exists (test_oauth_api.py); this confirms the same
    refusal directly at the `oauth_foundation.refresh_credential` level this patch touches."""
    connector = _setup_revocable_connector(db)
    db.connector_credentials.insert_one({"_id": ObjectId(), "connector_id": connector["_id"],
                                          "credential_type": "oauth2_refresh_token", "status": "active"})
    try:
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        # Re-fetch: `revoke_credential` updates the real document, not this test's own in-memory snapshot
        # -- exactly as a real second HTTP request would see it (the router always re-fetches per request).
        refreshed_connector = db.connectors.find_one({"_id": connector["_id"]})
        with pytest.raises(creds.CredentialNeedsReauth):
            found.refresh_credential(db, "mock-store", "jira", refreshed_connector)
    finally:
        found.clear_adapter_registry()


def test_refresh_credential_raises_needs_reauth_for_a_revoked_connector_even_with_no_credential_row_left(db):
    """Distinct from the test above: this confirms the NEW upfront connector-status check fires correctly
    even in the degenerate case where the credential row was never re-inserted at all after a hard delete
    -- the connector's own retained lifecycle state alone is sufficient to produce the 409-mapped
    CredentialNeedsReauth, never a 404-mapped CredentialNotFound, for an explicitly revoked connector."""
    connector = _setup_revocable_connector(db)
    try:
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        refreshed_connector = db.connectors.find_one({"_id": connector["_id"]})
        assert db.connector_credentials.count_documents({"connector_id": connector["_id"]}) == 0
        with pytest.raises(creds.CredentialNeedsReauth):
            found.refresh_credential(db, "mock-store", "jira", refreshed_connector)
    finally:
        found.clear_adapter_registry()


def test_two_concurrent_revocations_cannot_both_record_a_genuine_transition(db):
    connector = _setup_revocable_connector(db)
    start_gate = threading.Barrier(2)

    def attempt():
        start_gate.wait()
        found.revoke_credential(db, "jira", connector["_id"], "access-token-value")

    try:
        threads = [threading.Thread(target=attempt) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        events = list(db.oauth_audit_events.find({"connector_id": connector["_id"]}))
        assert len(events) == 2
        transitions = [e for e in events if e["reason"] == "revoked_by_user"]
        repeats = [e for e in events if e["reason"] == "revocation_repeated"]
        assert len(transitions) == 1   # exactly one caller ever sees the genuine active->revoked transition
        assert len(repeats) == 1       # the other is correctly classified as a repeat, never a second transition
        # Idempotent hard-delete: both concurrent calls' delete_many run safely; the row is gone exactly
        # once, never a duplicate-delete error, regardless of which thread's delete actually removed it.
        assert db.connector_credentials.count_documents({"connector_id": connector["_id"]}) == 0
    finally:
        found.clear_adapter_registry()


def test_revocation_response_and_idempotency_unchanged_across_repeated_calls(db):
    connector = _setup_revocable_connector(db)
    try:
        first = found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        second = found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
        assert first == second == False   # no revocation_endpoint configured -- provider_confirmed is honestly False both times
        assert db.connectors.find_one({"_id": connector["_id"]})["status"] == "revoked"
    finally:
        found.clear_adapter_registry()


def test_revocation_audit_records_remain_append_only_across_repeats(db):
    connector = _setup_revocable_connector(db)
    try:
        counts = []
        for _ in range(3):
            found.revoke_credential(db, "jira", connector["_id"], "access-token-value")
            counts.append(db.oauth_audit_events.count_documents({"connector_id": connector["_id"]}))
        assert counts == sorted(counts)   # strictly non-decreasing -- nothing is ever updated or deleted in place
        assert counts[-1] == 3
    finally:
        found.clear_adapter_registry()


def test_refresh_credential_success_sets_connector_status_active(db, monkeypatch):
    monkeypatch.setattr(creds, "decrypt_credential_for_internal_use", lambda *a, **kw: b"old-refresh-token")
    owner = _make_user(db, "refresh-status-owner@example.com")
    identity = ws.resolve_workspace_identity(db, owner, None)
    connector = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    db.connector_credentials.insert_one({"_id": ObjectId(), "connector_id": connector["_id"], "credential_type": "oauth2_refresh_token", "status": "active"})
    providers.register_provider(providers.ProviderConfig(
        provider="jira", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read:jira-work"]))

    class _FakeRefresh:
        def refresh(self, config, refresh_token):
            return found.TokenExchangeResult(access_token="AT2", refresh_token="RT2", expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])

    persistence = _FakePersistenceAdapter()
    found.register_adapters("jira", found.AdapterSet(
        found.DisconnectedAdapter(), persistence, _FakeRefresh(), found.DisconnectedAdapter()))
    try:
        found.refresh_credential(db, "mock-store", "jira", connector)
        assert db.connectors.find_one({"_id": connector["_id"]})["status"] == "active"
    finally:
        found.clear_adapter_registry()


def test_refresh_credential_failure_sets_connector_status_needs_reauth(db, monkeypatch):
    owner = _make_user(db, "refresh-fail-status-owner@example.com")
    identity = ws.resolve_workspace_identity(db, owner, None)
    connector = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    db.connectors.update_one({"_id": connector["_id"]}, {"$set": {"status": "active"}})
    db.connector_credentials.insert_one({"_id": ObjectId(), "connector_id": connector["_id"], "credential_type": "oauth2_refresh_token", "status": "active"})
    providers.register_provider(providers.ProviderConfig(
        provider="jira", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read:jira-work"]))

    class _FailingRefresh:
        def refresh(self, config, refresh_token):
            raise RuntimeError("refresh failed")

    monkeypatch.setattr(creds, "decrypt_credential_for_internal_use", lambda *a, **kw: b"old-refresh-token")
    found.register_adapters("jira", found.AdapterSet(
        found.DisconnectedAdapter(), found.DisconnectedAdapter(), _FailingRefresh(), found.DisconnectedAdapter()))
    try:
        with pytest.raises(RuntimeError):
            found.refresh_credential(db, "mock-store", "jira", connector)
        assert db.connectors.find_one({"_id": connector["_id"]})["status"] == "needs_reauth"
    finally:
        found.clear_adapter_registry()


def test_revoked_credential_cannot_be_subsequently_decrypted_via_internal_use(db):
    """Demonstrates the actual security property revocation is supposed to provide: a credential marked
    `revoked` must not be usable by decrypt_credential_for_internal_use (which only ever operates on
    `active` credentials)."""
    class _MockStore:
        def __init__(self):
            self._kek = None
        def retrieve(self):
            if self._kek is None:
                raise creds.KEKNotFound("none yet")
            return self._kek
        def create(self, key_bytes):
            self._kek = key_bytes
        def reference(self):
            return "mock"
        def verify_accessibility(self):
            return "mock"

    store = _MockStore()
    store.create(creds.generate_dek())
    connector_id = ObjectId()
    doc = creds.create_credential(db, store, {"_id": connector_id}, "oauth2_access_token", b"plaintext-token")
    db.connector_credentials.update_one({"_id": doc["_id"]}, {"$set": {"status": "revoked"}})
    with pytest.raises(creds.CredentialNeedsReauth):
        creds.decrypt_credential_for_internal_use(db, store, {"_id": connector_id}, "oauth2_access_token")


# ---------------------------------------------------------------------------------- SS36 Stage 2: audit persistence

def test_persist_audit_event_writes_only_safe_fields(db):
    connector_id = ObjectId()
    event = lifecycle.OAuthAuditEvent(connector_id=str(connector_id), previous_status=lifecycle.CredentialLifecycleStatus.ACTIVE,
                                       new_status=lifecycle.CredentialLifecycleStatus.NEEDS_REAUTH,
                                       reason=lifecycle.OAuthAuditReason.REFRESH_FAILED, at=time.time())
    found.persist_audit_event(db, event)
    doc = db.oauth_audit_events.find_one({"connector_id": connector_id})
    assert doc["reason"] == "refresh_failed"
    assert set(doc.keys()) == {"_id", "connector_id", "previous_status", "new_status", "reason", "at"}


def test_audit_write_failure_does_not_propagate_or_mask_the_real_outcome(db, monkeypatch):
    """`_best_effort_audit` must swallow an audit-write failure -- the caller's own real success/failure
    must still be what the caller sees."""
    def _raise(*a, **kw):
        raise RuntimeError("simulated audit collection write failure")
    monkeypatch.setattr(db.oauth_audit_events, "insert_one", _raise)
    # Must not raise -- the whole point of _best_effort_audit.
    found._best_effort_audit(db, ObjectId(), lifecycle.CredentialLifecycleStatus.ACTIVE,
                              lifecycle.CredentialLifecycleStatus.REVOKED, lifecycle.OAuthAuditReason.REVOKED_BY_USER)


# ---------------------------------------------------------------------------------- SS36 Jira readiness: extra_authorize_params

def test_build_authorization_url_includes_extra_authorize_params():
    """Generic, provider-agnostic mechanism (plan doc SS36) -- Atlassian's required `audience`/`prompt`
    params are the motivating case, but this module itself knows nothing about Atlassian; it only knows
    how to pass through whatever `ProviderConfig.extra_authorize_params` a deployment configured."""
    config = providers.ProviderConfig(
        provider="atlassian-like", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read"],
        extra_authorize_params={"audience": "api.atlassian.com", "prompt": "consent"})
    url = found.build_authorization_url(config, "state-value", "challenge-value")
    assert "audience=api.atlassian.com" in url
    assert "prompt=consent" in url


def test_build_authorization_url_extra_params_never_shadow_protocol_critical_ones():
    """A misconfigured extra param (even one colliding with a reserved name) can never override
    `client_id`, `redirect_uri`, `scope`, `state`, or `response_type` -- the base params are applied
    after, and win, no matter what `extra_authorize_params` contains."""
    config = providers.ProviderConfig(
        provider="collision-test", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="real-client-id",
        redirect_uri="https://scriptliv.test/callback", scopes=["read"],
        extra_authorize_params={"client_id": "attacker-supplied-client-id", "state": "attacker-supplied-state"})
    url = found.build_authorization_url(config, "real-state-value", "challenge-value")
    assert "client_id=real-client-id" in url
    assert "attacker-supplied-client-id" not in url
    assert "state=real-state-value" in url
    assert "attacker-supplied-state" not in url


def test_provider_config_extra_authorize_params_defaults_to_empty():
    config = providers.ProviderConfig(
        provider="no-extras", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read"])
    assert config.extra_authorize_params == {}
