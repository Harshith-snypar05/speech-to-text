"""P3.2.5 OAuth HTTP surface tests (plan doc SS34/SS35) -- router-level, mongomock + TestClient, same
conventions as test_connectors_api.py. No real provider, no real Keychain, no token exchange.
"""
import io
import logging

import pytest

from app import oauth_providers as providers


@pytest.fixture(autouse=True)
def _clear_registry():
    providers.clear_registry()
    yield
    providers.clear_registry()


def _register_test_provider():
    providers.register_provider(providers.ProviderConfig(
        provider="test-provider", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read"]))


def _create_connector(client, user):
    r = client.post("/v1/connectors", json={"provider": "jira"}, headers=user["h"])
    assert r.status_code == 201, r.text
    return r.json()["connector_id"]


def _create_connector_for(client, user, provider):
    """The connector's own `provider` field must match whatever provider string the OAuth connect/
    callback/refresh/revoke flow uses -- `refresh`/`revoke` resolve which adapter set to use from the
    connector's own stored field, not from a separately-supplied string. Stage 1's own tests above use
    `_create_connector` (always "jira") with an intentionally DIFFERENT connect-body provider string,
    which only ever exercised the generic, disconnected registry mechanics -- never a real end-to-end
    flow, so that mismatch was harmless there. It is not harmless for Stage 2's connected tests below."""
    r = client.post("/v1/connectors", json={"provider": provider}, headers=user["h"])
    assert r.status_code == 201, r.text
    return r.json()["connector_id"]


def test_connect_requires_authentication(client):
    r = client.post("/v1/connectors/000000000000000000000000/oauth/connect", json={"provider": "test-provider"})
    assert r.status_code == 401


def test_connect_returns_404_for_a_connector_the_caller_does_not_own(client, user):
    _register_test_provider()
    import tests.conftest as conftest
    other = conftest._register(client, email="other@example.com")
    connector_id = _create_connector(client, other)
    r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=user["h"])
    assert r.status_code == 404


def test_connect_happy_path_returns_authorization_url_and_state(client, user):
    _register_test_provider()
    connector_id = _create_connector(client, user)
    r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=user["h"])
    assert r.status_code == 201, r.text
    body = r.json()
    assert "example.test/authorize" in body["authorization_url"]
    assert body["state"]


def test_connect_rejects_unregistered_provider(client, user):
    connector_id = _create_connector(client, user)
    r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "never-registered"}, headers=user["h"])
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "provider_not_configured"


def test_callback_rejects_unknown_state(client):
    r = client.get("/v1/oauth/callback", params={"state": "never-issued", "code": "abc"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_state"


def test_callback_rejects_provider_error(client, user):
    _register_test_provider()
    connector_id = _create_connector(client, user)
    connect_r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=user["h"])
    state = connect_r.json()["state"]
    r = client.get("/v1/oauth/callback", params={"state": state, "error": "access_denied"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_callback"


def test_callback_happy_path_validates_without_exchanging_token(client, user):
    _register_test_provider()
    connector_id = _create_connector(client, user)
    connect_r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=user["h"])
    state = connect_r.json()["state"]
    r = client.get("/v1/oauth/callback", params={"state": state, "code": "auth-code-xyz"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["validated"] is True
    assert body["connector_id"] == connector_id
    assert body["provider"] == "test-provider"
    assert "not implemented" in body["detail"]


def test_callback_rejects_replay(client, user):
    _register_test_provider()
    connector_id = _create_connector(client, user)
    connect_r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=user["h"])
    state = connect_r.json()["state"]
    first = client.get("/v1/oauth/callback", params={"state": state, "code": "auth-code-xyz"})
    assert first.status_code == 200
    second = client.get("/v1/oauth/callback", params={"state": state, "code": "auth-code-xyz"})
    assert second.status_code == 400
    assert second.json()["error"]["code"] == "invalid_state"


def test_connect_response_never_contains_the_pkce_verifier(client, user):
    _register_test_provider()
    connector_id = _create_connector(client, user)
    r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=user["h"])
    assert "code_verifier" not in r.text


# ---------------------------------------------------------------------------------- SS35: logging/response hardening

@pytest.fixture
def _access_log_capture():
    """Captures scriptliv.access output for one test without touching real log handlers/files."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("scriptliv.access")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield stream
    finally:
        logger.removeHandler(handler)


def test_callback_access_log_never_contains_state_or_code_sentinels(client, _access_log_capture):
    """Deliberately sensitive, unmistakable sentinel values -- if either appears anywhere in the
    captured log output, the test fails loudly rather than relying on a plausible-looking but wrong
    assertion."""
    client.get("/v1/oauth/callback", params={"state": "SENTINEL-STATE-VALUE-424242", "code": "SENTINEL-AUTH-CODE-999888"})
    log_output = _access_log_capture.getvalue()
    assert "SENTINEL-STATE-VALUE-424242" not in log_output
    assert "SENTINEL-AUTH-CODE-999888" not in log_output
    assert "/v1/oauth/callback" in log_output   # the path itself IS expected to be logged -- only the query string is redacted
    assert "?" not in log_output


def test_connect_access_log_never_contains_the_provider_body_field(client, user, _access_log_capture):
    """`connector_id` in the logged path is expected and fine -- it's an opaque resource identifier, the
    same as any other route's path parameter already logged elsewhere in this app. `provider` is a POST
    body field, never logged at all by the method/path/status/duration-only middleware."""
    _register_test_provider()
    connector_id = _create_connector(client, user)
    client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=user["h"])
    log_output = _access_log_capture.getvalue()
    assert "test-provider" not in log_output
    assert connector_id in log_output   # path params ARE expected in the log -- confirms this isn't over-redacted either


def test_exception_path_access_log_still_redacted_and_response_has_no_internal_detail(db, _access_log_capture, monkeypatch):
    """A simulated internal failure mid-request must not leak the query string into the access log
    (still just method/path/status/duration) and must not leak internal exception text into the
    response body (app.main's own generic server_error handler). Uses its own TestClient with
    `raise_server_exceptions=False` -- the shared `client` fixture's default re-raises for debuggability,
    which would skip the very handler this test exists to exercise."""
    import app.oauth_foundation as found
    from fastapi.testclient import TestClient
    from app.main import app

    def _raise(*a, **kw):
        raise RuntimeError("simulated internal failure with a secret-looking value: Bearer SENTINEL-TOKEN")

    monkeypatch.setattr(found, "validate_callback", _raise)
    local_client = TestClient(app, raise_server_exceptions=False)
    r = local_client.get("/v1/oauth/callback", params={"state": "SENTINEL-STATE-FOR-EXC-TEST", "code": "c"})
    assert r.status_code == 500
    assert "SENTINEL-TOKEN" not in r.text
    assert "SENTINEL-STATE-FOR-EXC-TEST" not in r.text
    log_output = _access_log_capture.getvalue()
    assert "SENTINEL-STATE-FOR-EXC-TEST" not in log_output
    assert "SENTINEL-TOKEN" not in log_output


def test_callback_success_response_never_claims_connected_status(client, user, db):
    """The response must make clear token exchange hasn't happened -- never imply the connector is now
    usable/connected."""
    _register_test_provider()
    connector_id = _create_connector(client, user)
    connect_r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=user["h"])
    state = connect_r.json()["state"]
    r = client.get("/v1/oauth/callback", params={"state": state, "code": "auth-code-xyz"})
    assert r.status_code == 200
    body = r.json()
    assert "connected" not in body["detail"].lower()
    assert "active" not in body["detail"].lower()
    assert "not implemented" in body["detail"]
    # and the connector's own persisted status must be untouched by this validation-only step -- it is
    # still "needs_reauth", exactly as every connector starts (P3.2.3), never silently flipped to active
    from bson import ObjectId
    connector = db.connectors.find_one({"_id": ObjectId(connector_id)})
    assert connector["status"] == "needs_reauth"


# ---------------------------------------------------------------------------------- SS36 Stage 2: connected-provider router tests

import time as _time

from app import credentials as creds
from app import oauth_foundation as found
from app.main import app


class _MockStoreForRouter:
    def __init__(self):
        self._kek = None
    def retrieve(self):
        if self._kek is None:
            raise creds.KEKNotFound("none yet")
        return self._kek
    def create(self, key_bytes):
        self._kek = key_bytes
    def reference(self):
        return "mock-router-store"
    def verify_accessibility(self):
        return "mock-accessible"


@pytest.fixture
def connected_provider():
    """Registers a fake provider under the name 'connected-test-provider' with real adapters (fakes,
    never touching httpx or a real Keychain) and overrides store_dep so no real Keychain is ever
    touched during these router-level tests."""
    from app.deps import store_dep

    providers.register_provider(providers.ProviderConfig(
        provider="connected-test-provider", authorization_endpoint="https://example.test/authorize",
        token_endpoint="https://example.test/token", client_id="client-123",
        redirect_uri="https://scriptliv.test/callback", scopes=["read:jira-work"]))

    class _FakeExchange:
        def exchange_code(self, config, code, code_verifier):
            return found.TokenExchangeResult(access_token="AT", refresh_token="RT",
                                              expires_at=_time.time() + 3600, granted_scopes=["read:jira-work"])

    # Reuse the real, already-tested JiraCredentialPersistenceAdapter rather than a hand-rolled fake --
    # it already correctly handles create-vs-update (first exchange creates both rows; a later refresh
    # updates them in place), which a naive fake that always calls create_credential would get wrong
    # (a second create for the same connector+type hits the unique index as a DuplicateKeyError).
    from app.oauth_jira_adapter import JiraCredentialPersistenceAdapter

    class _FakeRefresh:
        def refresh(self, config, refresh_token):
            return found.TokenExchangeResult(access_token="AT-refreshed", refresh_token=None,
                                              expires_at=_time.time() + 3600, granted_scopes=["read:jira-work"])

    class _FakeRevocation:
        def revoke(self, config, token):
            pass

    found.register_adapters("connected-test-provider", found.AdapterSet(_FakeExchange(), JiraCredentialPersistenceAdapter(), _FakeRefresh(), _FakeRevocation()))
    store = _MockStoreForRouter()
    store.create(creds.generate_dek())
    app.dependency_overrides[store_dep] = lambda: store
    try:
        yield
    finally:
        found.clear_adapter_registry()
        app.dependency_overrides.pop(store_dep, None)


def test_callback_with_connected_provider_persists_credentials_and_reports_active(client, user, db, connected_provider):
    connector_id = _create_connector_for(client, user, "connected-test-provider")
    connect_r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "connected-test-provider"}, headers=user["h"])
    state = connect_r.json()["state"]
    r = client.get("/v1/oauth/callback", params={"state": state, "code": "auth-code-xyz"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "active"
    assert "persisted" in body["detail"]
    from bson import ObjectId
    access_doc = db.connector_credentials.find_one({"connector_id": ObjectId(connector_id), "credential_type": "oauth2_access_token"})
    assert access_doc is not None


def test_callback_with_connected_provider_permission_revoked_returns_403(client, user, db, connected_provider):
    connector_id = _create_connector_for(client, user, "connected-test-provider")
    connect_r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "connected-test-provider"}, headers=user["h"])
    state = connect_r.json()["state"]
    from bson import ObjectId
    db.connectors.delete_one({"_id": ObjectId(connector_id)})  # simulate permission/connector loss mid-flow
    r = client.get("/v1/oauth/callback", params={"state": state, "code": "auth-code-xyz"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "permission_revoked"


def test_refresh_endpoint_requires_admin_permission(client, user, db, connected_provider):
    connector_id = _create_connector_for(client, user, "connected-test-provider")
    connect_r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "connected-test-provider"}, headers=user["h"])
    state = connect_r.json()["state"]
    client.get("/v1/oauth/callback", params={"state": state, "code": "auth-code-xyz"})
    r = client.post(f"/v1/connectors/{connector_id}/oauth/refresh", headers=user["h"])
    assert r.status_code == 200, r.text
    assert r.json()["refreshed"] is True


def test_refresh_endpoint_rejects_unauthenticated(client):
    r = client.post("/v1/connectors/000000000000000000000000/oauth/refresh")
    assert r.status_code == 401


def test_revoke_endpoint_deletes_credential_material_and_marks_connector_revoked(client, user, db, connected_provider):
    connector_id = _create_connector_for(client, user, "connected-test-provider")
    connect_r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "connected-test-provider"}, headers=user["h"])
    state = connect_r.json()["state"]
    client.get("/v1/oauth/callback", params={"state": state, "code": "auth-code-xyz"})
    r = client.post(f"/v1/connectors/{connector_id}/oauth/revoke", headers=user["h"])
    assert r.status_code == 200, r.text
    assert r.json()["revoked"] is True
    assert r.json()["provider_confirmed"] is True
    from bson import ObjectId
    # P3.1 SS11 / P3.2.6 gap closure: hard-deleted, not soft-marked -- no row survives.
    doc = db.connector_credentials.find_one({"connector_id": ObjectId(connector_id), "credential_type": "oauth2_access_token"})
    assert doc is None
    assert db.connectors.find_one({"_id": ObjectId(connector_id)})["status"] == "revoked"


def test_revoke_endpoint_rejects_unauthenticated(client):
    r = client.post("/v1/connectors/000000000000000000000000/oauth/revoke")
    assert r.status_code == 401


# ---------------------------------------------------------------------------------- refresh error-mapping fix: CredentialNeedsReauth -> 409

def _connect_and_authorize(client, user):
    """Shared setup for the refresh-error-mapping tests below -- creates a connector, runs it through the
    existing connect+callback flow with the `connected_provider` fixture's fake adapters, and returns the
    connector_id with both credential rows persisted and active."""
    connector_id = _create_connector_for(client, user, "connected-test-provider")
    connect_r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "connected-test-provider"}, headers=user["h"])
    state = connect_r.json()["state"]
    client.get("/v1/oauth/callback", params={"state": state, "code": "auth-code-xyz"})
    return connector_id


def test_refresh_of_revoked_credential_returns_409_reauthorization_required(client, user, db, connected_provider):
    connector_id = _connect_and_authorize(client, user)
    client.post(f"/v1/connectors/{connector_id}/oauth/revoke", headers=user["h"])
    r = client.post(f"/v1/connectors/{connector_id}/oauth/refresh", headers=user["h"])
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["error"]["code"] == "reauthorization_required"
    assert "CredentialNeedsReauth" not in body["error"]["message"]


def test_refresh_of_needs_reauth_credential_returns_same_409_response(client, user, db, connected_provider):
    """A credential can also reach `needs_reauth` status outside revocation (e.g. a prior failed refresh
    or integrity failure) -- must map to the identical stable response, not a status-specific one."""
    from bson import ObjectId
    connector_id = _connect_and_authorize(client, user)
    db.connector_credentials.update_many({"connector_id": ObjectId(connector_id)}, {"$set": {"status": "needs_reauth"}})
    r = client.post(f"/v1/connectors/{connector_id}/oauth/refresh", headers=user["h"])
    assert r.status_code == 409, r.text
    assert r.json()["error"]["code"] == "reauthorization_required"


def test_refresh_never_calls_the_provider_adapter_for_a_local_reauthorization_refusal(client, user, db, connected_provider):
    from bson import ObjectId
    connector_id = _connect_and_authorize(client, user)
    db.connector_credentials.update_many({"connector_id": ObjectId(connector_id)}, {"$set": {"status": "needs_reauth"}})

    calls = {"n": 0}
    existing = found.get_adapters("connected-test-provider")

    class _CountingRefresh:
        def refresh(self, config, refresh_token):
            calls["n"] += 1
            raise AssertionError("provider refresh adapter must never be called for a local reauthorization refusal")

    found.register_adapters("connected-test-provider", found.AdapterSet(
        existing.exchange, existing.persistence, _CountingRefresh(), existing.revocation))
    try:
        r = client.post(f"/v1/connectors/{connector_id}/oauth/refresh", headers=user["h"])
        assert r.status_code == 409, r.text
        assert calls["n"] == 0
    finally:
        found.register_adapters("connected-test-provider", existing)


def test_refresh_credential_not_found_still_returns_404(client, user, db, connected_provider):
    from bson import ObjectId
    connector_id = _connect_and_authorize(client, user)
    db.connector_credentials.delete_many({"connector_id": ObjectId(connector_id), "credential_type": "oauth2_refresh_token"})
    r = client.post(f"/v1/connectors/{connector_id}/oauth/refresh", headers=user["h"])
    assert r.status_code == 404, r.text
    assert r.json()["error"]["code"] == "not_found"


def test_refresh_genuine_provider_failure_still_returns_502(client, user, db, connected_provider):
    connector_id = _connect_and_authorize(client, user)
    existing = found.get_adapters("connected-test-provider")

    class _FailingRefresh:
        def refresh(self, config, refresh_token):
            raise RuntimeError("simulated provider outage")

    found.register_adapters("connected-test-provider", found.AdapterSet(
        existing.exchange, existing.persistence, _FailingRefresh(), existing.revocation))
    try:
        r = client.post(f"/v1/connectors/{connector_id}/oauth/refresh", headers=user["h"])
        assert r.status_code == 502, r.text
        assert r.json()["error"]["code"] == "provider_refresh_failed"
    finally:
        found.register_adapters("connected-test-provider", existing)


def test_refresh_409_response_contains_no_credential_or_token_material(client, user, db, connected_provider):
    from bson import ObjectId
    connector_id = _connect_and_authorize(client, user)
    access_doc = db.connector_credentials.find_one({"connector_id": ObjectId(connector_id), "credential_type": "oauth2_access_token"})
    ciphertext_fragment = access_doc["ciphertext"][:8]
    # Simulates the real post-revoke state: connector marked revoked, credential material gone (P3.1 SS11).
    db.connectors.update_one({"_id": ObjectId(connector_id)}, {"$set": {"status": "revoked"}})
    db.connector_credentials.delete_many({"connector_id": ObjectId(connector_id)})
    r = client.post(f"/v1/connectors/{connector_id}/oauth/refresh", headers=user["h"])
    assert ciphertext_fragment not in r.content
    assert b"AT-refreshed" not in r.content
    assert b"client-123" not in r.content


# ---------------------------------------------------------------------------------- Criterion 16: mutation-style authorization-check proof
#
# A plain "unauthenticated request returns 401" test does not prove the §8 connector-admin check is what's
# actually standing between a caller and the protected operation -- it only proves SOME check rejects an
# unauthenticated request, which could be true even if the admin-role check on an AUTHENTICATED-but-wrong
# caller were silently deleted. Each test below instead: (1) spies on the real protected downstream call
# (found.create_pending_authorization / found.refresh_credential / found.revoke_credential) to confirm it
# is never reached while the real `conn.get_connector_for_caller` check rejects a non-owner caller -- this
# assertion would already fail if the check were deleted from the router, since the caller would then
# reach the protected call; then (2) replaces `get_connector_for_caller` with a stub that unconditionally
# succeeds (simulating exactly that deletion) and shows the SAME caller's identical request now reaches
# the protected call -- a concrete, executed demonstration that "check present" and "check absent" are
# detectably different outcomes for this exact test, not merely an assumption.

from app.routers import oauth as oauth_router


def test_connect_mutation_style_proof_authorization_check_is_load_bearing(client, user, db, monkeypatch):
    import tests.conftest as conftest
    _register_test_provider()
    owner = conftest._register(client, email="connect-mutation-owner@example.com")
    connector_id = _create_connector(client, owner)   # owned by `owner`, not `user`

    calls = {"n": 0}
    real_fn = oauth_router.found.create_pending_authorization
    def spy(*a, **kw):
        calls["n"] += 1
        return real_fn(*a, **kw)
    monkeypatch.setattr(oauth_router.found, "create_pending_authorization", spy)

    # (1) Real check present: `user` does not own this connector -- must be rejected, protected call never reached.
    r1 = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=user["h"])
    assert r1.status_code == 404, r1.text
    assert calls["n"] == 0

    # (2) Simulate the check being removed/bypassed -- the SAME request now succeeds and reaches the protected call.
    from bson import ObjectId
    monkeypatch.setattr(oauth_router.conn, "get_connector_for_caller",
                         lambda db, uid, cid, role: {"_id": ObjectId(cid), "provider": "test-provider"})
    r2 = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=user["h"])
    assert r2.status_code == 201, r2.text
    assert calls["n"] == 1


def test_refresh_mutation_style_proof_authorization_check_is_load_bearing(client, user, db, monkeypatch, connected_provider):
    import tests.conftest as conftest
    owner = conftest._register(client, email="refresh-mutation-owner@example.com")
    connector_id = _connect_and_authorize(client, owner)   # owned by `owner`, not `user`

    calls = {"n": 0}
    real_fn = oauth_router.found.refresh_credential
    def spy(*a, **kw):
        calls["n"] += 1
        return real_fn(*a, **kw)
    monkeypatch.setattr(oauth_router.found, "refresh_credential", spy)

    r1 = client.post(f"/v1/connectors/{connector_id}/oauth/refresh", headers=user["h"])
    assert r1.status_code == 404, r1.text
    assert calls["n"] == 0

    from bson import ObjectId
    monkeypatch.setattr(oauth_router.conn, "get_connector_for_caller",
                         lambda db, uid, cid, role: {"_id": ObjectId(cid), "provider": "connected-test-provider"})
    r2 = client.post(f"/v1/connectors/{connector_id}/oauth/refresh", headers=user["h"])
    assert r2.status_code == 200, r2.text
    assert calls["n"] == 1


def test_revoke_mutation_style_proof_authorization_check_is_load_bearing(client, user, db, monkeypatch, connected_provider):
    import tests.conftest as conftest
    owner = conftest._register(client, email="revoke-mutation-owner@example.com")
    connector_id = _connect_and_authorize(client, owner)   # owned by `owner`, not `user`

    calls = {"n": 0}
    real_fn = oauth_router.found.revoke_credential
    def spy(*a, **kw):
        calls["n"] += 1
        return real_fn(*a, **kw)
    monkeypatch.setattr(oauth_router.found, "revoke_credential", spy)

    r1 = client.post(f"/v1/connectors/{connector_id}/oauth/revoke", headers=user["h"])
    assert r1.status_code == 404, r1.text
    assert calls["n"] == 0

    from bson import ObjectId
    monkeypatch.setattr(oauth_router.conn, "get_connector_for_caller",
                         lambda db, uid, cid, role: {"_id": ObjectId(cid), "provider": "connected-test-provider"})
    r2 = client.post(f"/v1/connectors/{connector_id}/oauth/revoke", headers=user["h"])
    assert r2.status_code == 200, r2.text
    assert calls["n"] == 1


# ---------------------------------------------------------------------------------- P3.2.6 Finding 1: real shared-workspace Member/Viewer vs. the 3 OAuth routes
#
# The mutation-style tests above (and test_connect_returns_404_for_a_connector_the_caller_does_not_own)
# already prove the §8 admin check is load-bearing using a caller who owns no connector at all. Distinct
# scenario covered here: a caller who IS a genuine member of the SAME workspace that owns the connector,
# with a real role below "admin" (member/viewer) -- confirming the SAME check correctly rejects a real,
# authenticated, in-workspace caller, not just a stranger.

from tests.test_connectors_api import _register_verified, _create_workspace, _add_member


def _create_workspace_connector_and_authorize(client, owner, provider="connected-test-provider"):
    workspace_id = _create_workspace(client, owner)
    r = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": provider}, headers=owner["h"])
    assert r.status_code == 201, r.text
    connector_id = r.json()["connector_id"]
    connect_r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": provider}, headers=owner["h"])
    state = connect_r.json()["state"]
    client.get("/v1/oauth/callback", params={"state": state, "code": "auth-code-xyz"})
    return workspace_id, connector_id


@pytest.mark.parametrize("role", ["member", "viewer"])
def test_shared_workspace_role_below_admin_cannot_call_connect(client, user, db, role, monkeypatch):
    _register_test_provider()
    workspace_id = _create_workspace(client, user)
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "test-provider"},
                                headers=user["h"]).json()["connector_id"]
    caller = _register_verified(client, f"oauth-connect-{role}@example.com")
    _add_member(client, user, workspace_id, f"oauth-connect-{role}@example.com", role)

    calls = {"n": 0}
    real_fn = oauth_router.found.create_pending_authorization
    def spy(*a, **kw):
        calls["n"] += 1
        return real_fn(*a, **kw)
    monkeypatch.setattr(oauth_router.found, "create_pending_authorization", spy)

    r = client.post(f"/v1/connectors/{connector_id}/oauth/connect", json={"provider": "test-provider"}, headers=caller["h"])
    assert r.status_code == 404, r.text
    assert calls["n"] == 0


@pytest.mark.parametrize("role", ["member", "viewer"])
def test_shared_workspace_role_below_admin_cannot_call_refresh(client, user, db, role, connected_provider, monkeypatch):
    workspace_id, connector_id = _create_workspace_connector_and_authorize(client, user)
    caller = _register_verified(client, f"oauth-refresh-{role}@example.com")
    _add_member(client, user, workspace_id, f"oauth-refresh-{role}@example.com", role)

    calls = {"n": 0}
    real_fn = oauth_router.found.refresh_credential
    def spy(*a, **kw):
        calls["n"] += 1
        return real_fn(*a, **kw)
    monkeypatch.setattr(oauth_router.found, "refresh_credential", spy)

    r = client.post(f"/v1/connectors/{connector_id}/oauth/refresh", headers=caller["h"])
    assert r.status_code == 404, r.text
    assert calls["n"] == 0


@pytest.mark.parametrize("role", ["member", "viewer"])
def test_shared_workspace_role_below_admin_cannot_call_revoke(client, user, db, role, connected_provider, monkeypatch):
    workspace_id, connector_id = _create_workspace_connector_and_authorize(client, user)
    caller = _register_verified(client, f"oauth-revoke-{role}@example.com")
    _add_member(client, user, workspace_id, f"oauth-revoke-{role}@example.com", role)

    calls = {"n": 0}
    real_fn = oauth_router.found.revoke_credential
    def spy(*a, **kw):
        calls["n"] += 1
        return real_fn(*a, **kw)
    monkeypatch.setattr(oauth_router.found, "revoke_credential", spy)

    r = client.post(f"/v1/connectors/{connector_id}/oauth/revoke", headers=caller["h"])
    assert r.status_code == 404, r.text
    assert calls["n"] == 0
