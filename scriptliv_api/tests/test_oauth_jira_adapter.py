"""P3.2.5 Stage 2 -- Jira adapter tests (plan doc SS36). httpx is always mocked; no real network call, no
real Jira sandbox, no real client secret anywhere in this file."""
import time

import httpx
import mongomock
import pytest
from bson import ObjectId

from app import credentials as creds
from app import oauth_foundation as found
from app import oauth_jira_adapter as jira
from app import oauth_providers as providers
from app.db import ensure_indexes


@pytest.fixture
def db():
    d = mongomock.MongoClient().scriptliv_test
    ensure_indexes(d)
    return d


def _config(**overrides):
    base = dict(provider="jira", authorization_endpoint="https://auth.atlassian.com/authorize",
                token_endpoint="https://auth.atlassian.com/oauth/token", client_id="client-123",
                client_secret="sekret-value-never-leaked", redirect_uri="https://scriptliv.test/callback",
                scopes=["read:jira-work"])
    base.update(overrides)
    return providers.ProviderConfig(**base)


class _FakeResponse:
    def __init__(self, status_code=200, json_body=None):
        self.status_code = status_code
        self._json_body = json_body or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=self)

    def json(self):
        return self._json_body


# ---------------------------------------------------------------------------------- JiraTokenExchangeAdapter

def test_exchange_code_success_parses_fields(monkeypatch):
    captured = {}

    def fake_post(url, json, timeout):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return _FakeResponse(200, {"access_token": "AT", "refresh_token": "RT", "expires_in": 3600, "scope": "read:jira-work write:jira-work"})

    monkeypatch.setattr(httpx, "post", fake_post)
    adapter = jira.JiraTokenExchangeAdapter()
    result = adapter.exchange_code(_config(), "auth-code", "verifier-value")
    assert result.access_token == "AT"
    assert result.refresh_token == "RT"
    assert result.granted_scopes == ["read:jira-work", "write:jira-work"]
    assert captured["json"]["client_secret"] == "sekret-value-never-leaked"
    assert captured["json"]["code_verifier"] == "verifier-value"
    assert captured["timeout"] == jira.HTTP_TIMEOUT_SECONDS


def test_exchange_code_missing_client_secret_raises():
    adapter = jira.JiraTokenExchangeAdapter()
    with pytest.raises(jira.JiraProviderError, match="client_secret"):
        adapter.exchange_code(_config(client_secret=None), "code", "verifier")


def test_exchange_code_malformed_provider_response_raises(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {"token_type": "bearer"}))
    adapter = jira.JiraTokenExchangeAdapter()
    with pytest.raises(jira.JiraProviderError, match="access_token"):
        adapter.exchange_code(_config(), "code", "verifier")


def test_exchange_code_provider_error_status_propagates(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(400, {"error": "invalid_grant"}))
    adapter = jira.JiraTokenExchangeAdapter()
    with pytest.raises(httpx.HTTPStatusError):
        adapter.exchange_code(_config(), "code", "verifier")


def test_exchange_code_timeout_propagates(monkeypatch):
    def fake_post(*a, **kw):
        raise httpx.TimeoutException("timed out")
    monkeypatch.setattr(httpx, "post", fake_post)
    adapter = jira.JiraTokenExchangeAdapter()
    with pytest.raises(httpx.TimeoutException):
        adapter.exchange_code(_config(), "code", "verifier")


def test_exchange_code_error_never_contains_the_client_secret(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {}))
    adapter = jira.JiraTokenExchangeAdapter()
    try:
        adapter.exchange_code(_config(), "code", "verifier")
        pytest.fail("expected JiraProviderError")
    except jira.JiraProviderError as e:
        assert "sekret-value-never-leaked" not in str(e)


# ---------------------------------------------------------------------------------- JiraRefreshAdapter

def test_refresh_success(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {"access_token": "AT2", "expires_in": 1800}))
    adapter = jira.JiraRefreshAdapter()
    result = adapter.refresh(_config(), "existing-refresh-token")
    assert result.access_token == "AT2"
    assert result.refresh_token is None  # Atlassian did not rotate it in this response


def test_refresh_preserves_rotated_refresh_token_if_provider_sends_one(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {"access_token": "AT2", "refresh_token": "RT2", "expires_in": 1800}))
    adapter = jira.JiraRefreshAdapter()
    result = adapter.refresh(_config(), "existing-refresh-token")
    assert result.refresh_token == "RT2"


def test_refresh_provider_outage_propagates(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: (_ for _ in ()).throw(httpx.ConnectError("down")))
    adapter = jira.JiraRefreshAdapter()
    with pytest.raises(httpx.ConnectError):
        adapter.refresh(_config(), "existing-refresh-token")


# ---------------------------------------------------------------------------------- JiraRevocationAdapter

def test_revoke_without_configured_endpoint_raises_clearly():
    adapter = jira.JiraRevocationAdapter()
    with pytest.raises(jira.JiraProviderError, match="revocation_endpoint"):
        adapter.revoke(_config(revocation_endpoint=None), "access-token-value")


def test_revoke_with_configured_endpoint_succeeds(monkeypatch):
    captured = {}
    def fake_post(url, json, timeout):
        captured["url"] = url
        captured["json"] = json
        return _FakeResponse(200, {})
    monkeypatch.setattr(httpx, "post", fake_post)
    adapter = jira.JiraRevocationAdapter()
    adapter.revoke(_config(revocation_endpoint="https://auth.atlassian.com/oauth/revoke"), "access-token-value")
    assert captured["json"]["token"] == "access-token-value"


def test_revoke_failure_propagates(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(500, {}))
    adapter = jira.JiraRevocationAdapter()
    with pytest.raises(httpx.HTTPStatusError):
        adapter.revoke(_config(revocation_endpoint="https://auth.atlassian.com/oauth/revoke"), "access-token-value")


# ---------------------------------------------------------------------------------- JiraCredentialPersistenceAdapter

class _MockKeychainKEKStore:
    """Mirrors the project's own existing mocked-store test convention -- in-memory, never touches a
    real Keychain."""
    def __init__(self):
        self._kek = None

    def retrieve(self):
        if self._kek is None:
            raise creds.KEKNotFound("mock store: no key yet")
        return self._kek

    def create(self, key_bytes):
        self._kek = key_bytes

    def reference(self):
        return "mock-store"

    def verify_accessibility(self):
        return "mock-accessible"


def _mock_accessible_resources_get(*a, **kw):
    return _FakeResponse(200, [{"id": "cloud-id-abc123", "url": "https://example-site.atlassian.net", "scopes": ["read:jira-work"]}])


def test_persist_creates_both_access_and_refresh_credentials(db, monkeypatch):
    monkeypatch.setattr(httpx, "get", _mock_accessible_resources_get)
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())
    adapter = jira.JiraCredentialPersistenceAdapter()
    connector_id = ObjectId()
    result = found.TokenExchangeResult(access_token="AT", refresh_token="RT", expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])
    adapter.persist(db, store, connector_id, "jira", result)
    access_doc = db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_access_token"})
    refresh_doc = db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_refresh_token"})
    assert access_doc is not None
    assert refresh_doc is not None
    assert creds.decrypt_credential_for_internal_use(db, store, {"_id": connector_id}, "oauth2_access_token") == b"AT"


def test_persist_without_refresh_token_only_creates_access_credential(db, monkeypatch):
    monkeypatch.setattr(httpx, "get", _mock_accessible_resources_get)
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())
    adapter = jira.JiraCredentialPersistenceAdapter()
    connector_id = ObjectId()
    result = found.TokenExchangeResult(access_token="AT", refresh_token=None, expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])
    adapter.persist(db, store, connector_id, "jira", result)
    assert db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_access_token"}) is not None
    assert db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_refresh_token"}) is None


def test_persist_called_twice_updates_in_place_not_duplicate(db, monkeypatch):
    """The refresh case: a second persist for the same connector must UPDATE the existing credential
    rows, never hit the unique (connector_id, credential_type) index as a duplicate-key error."""
    monkeypatch.setattr(httpx, "get", _mock_accessible_resources_get)
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())
    adapter = jira.JiraCredentialPersistenceAdapter()
    connector_id = ObjectId()
    first = found.TokenExchangeResult(access_token="AT1", refresh_token="RT1", expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])
    adapter.persist(db, store, connector_id, "jira", first)
    second = found.TokenExchangeResult(access_token="AT2", refresh_token="RT2", expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])
    adapter.persist(db, store, connector_id, "jira", second)
    assert db.connector_credentials.count_documents({"connector_id": connector_id, "credential_type": "oauth2_access_token"}) == 1
    assert creds.decrypt_credential_for_internal_use(db, store, {"_id": connector_id}, "oauth2_access_token") == b"AT2"


def test_persist_on_refresh_without_a_new_refresh_token_leaves_the_existing_one_untouched(db, monkeypatch):
    """Investigation C (acceptance-gap closure, 2026-12-29): Atlassian's documented contract is that
    refresh tokens rotate on every use, but this must never be ASSUMED true for every real response --
    JiraRefreshAdapter already logs (never raises) if a response omits a new one (see
    test_refresh_missing_rotated_token_logs_warning). This test proves the PERSISTENCE layer's own half of
    that contract: when `TokenExchangeResult.refresh_token is None` on what is structurally a refresh call
    (a second persist for a connector that already has a refresh-token row), the existing row is left
    completely untouched -- same ciphertext, same version, same ability to decrypt to the ORIGINAL value --
    never silently cleared, never bumped, never overwritten with an invented value."""
    monkeypatch.setattr(httpx, "get", _mock_accessible_resources_get)
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())
    adapter = jira.JiraCredentialPersistenceAdapter()
    connector_id = ObjectId()
    first = found.TokenExchangeResult(access_token="AT1", refresh_token="RT-original", expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])
    adapter.persist(db, store, connector_id, "jira", first)
    refresh_doc_before = db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_refresh_token"})

    second = found.TokenExchangeResult(access_token="AT2", refresh_token=None, expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])
    adapter.persist(db, store, connector_id, "jira", second)
    refresh_doc_after = db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_refresh_token"})

    assert refresh_doc_after["version"] == refresh_doc_before["version"]
    assert refresh_doc_after["ciphertext"] == refresh_doc_before["ciphertext"]
    assert creds.decrypt_credential_for_internal_use(db, store, {"_id": connector_id}, "oauth2_refresh_token") == b"RT-original"
    # The access token row, by contrast, DOES change -- confirming this is a genuine refresh, not a no-op.
    access_doc = db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_access_token"})
    assert access_doc["version"] == 2


# ---------------------------------------------------------------------------------- accessible-resources / cloud id

def test_fetch_accessible_resources_success_parses_fields(monkeypatch):
    captured = {}
    def fake_get(url, headers, timeout):
        captured["url"] = url
        captured["headers"] = headers
        return _FakeResponse(200, [{"id": "cloud-id-abc123", "url": "https://example-site.atlassian.net", "scopes": ["read:jira-work"]}])
    monkeypatch.setattr(httpx, "get", fake_get)
    resources = jira.fetch_accessible_resources("access-token-value")
    assert resources[0]["id"] == "cloud-id-abc123"
    assert captured["headers"]["Authorization"] == "Bearer access-token-value"
    assert captured["url"] == jira.ACCESSIBLE_RESOURCES_ENDPOINT


def test_fetch_accessible_resources_empty_list_raises(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _FakeResponse(200, []))
    with pytest.raises(jira.JiraProviderError, match="no sites"):
        jira.fetch_accessible_resources("access-token-value")


def test_fetch_accessible_resources_malformed_site_raises(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _FakeResponse(200, [{"name": "no id or url field"}]))
    with pytest.raises(jira.JiraProviderError, match="id"):
        jira.fetch_accessible_resources("access-token-value")


def test_persist_stores_cloud_id_on_connector_on_first_persist(db, monkeypatch):
    monkeypatch.setattr(httpx, "get", _mock_accessible_resources_get)
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())
    adapter = jira.JiraCredentialPersistenceAdapter()
    connector_id = ObjectId()
    db.connectors.insert_one({"_id": connector_id, "provider": "jira"})
    result = found.TokenExchangeResult(access_token="AT", refresh_token="RT", expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])
    adapter.persist(db, store, connector_id, "jira", result)
    connector = db.connectors.find_one({"_id": connector_id})
    assert connector["provider_metadata"]["jira_cloud_id"] == "cloud-id-abc123"
    assert connector["provider_metadata"]["jira_site_url"] == "https://example-site.atlassian.net"


def test_persist_does_not_refetch_cloud_id_on_second_persist(db, monkeypatch):
    """A refresh calls `persist` again -- the cloud id must not be re-fetched (no extra live call, no new
    refresh-path failure mode) once it is already on file for this connector."""
    calls = {"n": 0}
    def counting_get(*a, **kw):
        calls["n"] += 1
        return _mock_accessible_resources_get(*a, **kw)
    monkeypatch.setattr(httpx, "get", counting_get)
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())
    adapter = jira.JiraCredentialPersistenceAdapter()
    connector_id = ObjectId()
    db.connectors.insert_one({"_id": connector_id, "provider": "jira"})
    first = found.TokenExchangeResult(access_token="AT1", refresh_token="RT1", expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])
    adapter.persist(db, store, connector_id, "jira", first)
    assert calls["n"] == 1
    second = found.TokenExchangeResult(access_token="AT2", refresh_token=None, expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])
    adapter.persist(db, store, connector_id, "jira", second)
    assert calls["n"] == 1


def test_persist_accessible_resources_failure_does_not_block_credential_persistence(db, monkeypatch):
    """The OAuth grant itself (access/refresh tokens) is still valid and usable even if this secondary
    lookup fails -- a failure here must never prevent the real credential write from succeeding."""
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: (_ for _ in ()).throw(httpx.ConnectError("down")))
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())
    adapter = jira.JiraCredentialPersistenceAdapter()
    connector_id = ObjectId()
    db.connectors.insert_one({"_id": connector_id, "provider": "jira"})
    result = found.TokenExchangeResult(access_token="AT", refresh_token="RT", expires_at=time.time() + 3600, granted_scopes=["read:jira-work"])
    adapter.persist(db, store, connector_id, "jira", result)  # must not raise
    assert db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_access_token"}) is not None
    connector = db.connectors.find_one({"_id": connector_id})
    assert "provider_metadata" not in connector


# ---------------------------------------------------------------------------------- refresh-token rotation logging

def test_refresh_missing_rotated_token_logs_warning(monkeypatch, caplog):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {"access_token": "AT2", "expires_in": 1800}))
    adapter = jira.JiraRefreshAdapter()
    with caplog.at_level("WARNING", logger="scriptliv.oauth"):
        result = adapter.refresh(_config(), "existing-refresh-token")
    assert result.refresh_token is None
    assert "missing_rotated_refresh_token" in caplog.text


def test_refresh_with_rotated_token_does_not_log_warning(monkeypatch, caplog):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {"access_token": "AT2", "refresh_token": "RT2", "expires_in": 1800}))
    adapter = jira.JiraRefreshAdapter()
    with caplog.at_level("WARNING", logger="scriptliv.oauth"):
        adapter.refresh(_config(), "existing-refresh-token")
    assert "missing_rotated_refresh_token" not in caplog.text


# ---------------------------------------------------------------------------------- env-based deployment activation

class _FakeSettings:
    def __init__(self, **overrides):
        self.jira_client_id = overrides.get("jira_client_id", "env-client-id")
        self.jira_client_secret = overrides.get("jira_client_secret", "env-client-secret")
        self.jira_redirect_uri = overrides.get("jira_redirect_uri", "https://scriptliv.test/__api/v1/oauth/callback")
        self.jira_scopes = overrides.get("jira_scopes", "offline_access read:jira-user")


@pytest.fixture(autouse=True)
def _clear_provider_and_adapter_registries():
    providers.clear_registry()
    found.clear_adapter_registry()
    yield
    providers.clear_registry()
    found.clear_adapter_registry()


def test_configure_jira_from_env_activates_when_all_vars_present():
    activated = jira.configure_jira_from_env(_FakeSettings())
    assert activated is True
    config = providers.get_provider_config(jira.JIRA_PROVIDER)
    assert config.client_id == "env-client-id"
    assert config.client_secret.get_secret_value() == "env-client-secret"
    assert config.extra_authorize_params == {"audience": "api.atlassian.com", "prompt": "consent"}
    assert config.revocation_endpoint is None
    assert isinstance(found.get_adapters(jira.JIRA_PROVIDER).exchange, jira.JiraTokenExchangeAdapter)


@pytest.mark.parametrize("missing_field", ["jira_client_id", "jira_client_secret", "jira_redirect_uri", "jira_scopes"])
def test_configure_jira_from_env_is_a_noop_if_any_var_missing(missing_field):
    activated = jira.configure_jira_from_env(_FakeSettings(**{missing_field: ""}))
    assert activated is False
    with pytest.raises(providers.ProviderNotConfigured):
        providers.get_provider_config(jira.JIRA_PROVIDER)
    assert isinstance(found.get_adapters(jira.JIRA_PROVIDER).exchange, found.DisconnectedAdapter)


def test_configure_jira_from_env_never_logs_the_client_secret(caplog):
    with caplog.at_level("INFO"):
        jira.configure_jira_from_env(_FakeSettings(jira_client_secret="unmistakable-sentinel-secret-998877"))
    assert "unmistakable-sentinel-secret-998877" not in caplog.text


def test_configure_jira_from_env_authorization_url_contains_required_atlassian_params():
    jira.configure_jira_from_env(_FakeSettings())
    config = providers.get_provider_config(jira.JIRA_PROVIDER)
    url = found.build_authorization_url(config, "state-value", "challenge-value")
    assert "audience=api.atlassian.com" in url
    assert "prompt=consent" in url


# ---------------------------------------------------------------------------------- registration

def test_register_jira_adapters_wires_the_registry():
    jira.register_jira_adapters()
    try:
        adapters = found.get_adapters(jira.JIRA_PROVIDER)
        assert isinstance(adapters.exchange, jira.JiraTokenExchangeAdapter)
        assert isinstance(adapters.persistence, jira.JiraCredentialPersistenceAdapter)
        assert isinstance(adapters.refresh, jira.JiraRefreshAdapter)
        assert isinstance(adapters.revocation, jira.JiraRevocationAdapter)
        assert isinstance(found.get_adapters("some-other-provider").exchange, found.DisconnectedAdapter)
    finally:
        found.clear_adapter_registry()
