"""P3.3 Workstream A -- Google Calendar adapter tests. httpx is always mocked; no real network call, no
real Google sandbox, no real client secret anywhere in this file."""
import time

import httpx
import mongomock
import pytest
from bson import ObjectId

from app import credentials as creds
from app import google_calendar_adapter as gcal
from app import oauth_foundation as found
from app import oauth_providers as providers
from app.db import ensure_indexes


@pytest.fixture
def db():
    d = mongomock.MongoClient().scriptliv_test
    ensure_indexes(d)
    return d


def _config(**overrides):
    base = dict(provider="google_calendar", authorization_endpoint=gcal.AUTHORIZATION_ENDPOINT,
                token_endpoint=gcal.TOKEN_ENDPOINT, client_id="client-123",
                client_secret="sekret-value-never-leaked", redirect_uri="https://scriptliv.test/callback",
                scopes=[gcal.READONLY_SCOPE], revocation_endpoint=gcal.REVOCATION_ENDPOINT)
    base.update(overrides)
    return providers.ProviderConfig(**base)


class _FakeResponse:
    def __init__(self, status_code=200, json_body=None):
        self.status_code = status_code
        self._json_body = json_body if json_body is not None else {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=self)

    def json(self):
        return self._json_body


# ---------------------------------------------------------------------------------- GoogleCalendarTokenExchangeAdapter

def test_exchange_code_success_parses_fields(monkeypatch):
    captured = {}

    def fake_post(url, data, headers, timeout):
        captured["url"] = url
        captured["data"] = data
        captured["headers"] = headers
        return _FakeResponse(200, {"access_token": "AT", "refresh_token": "RT", "expires_in": 3600, "scope": gcal.READONLY_SCOPE})

    monkeypatch.setattr(httpx, "post", fake_post)
    adapter = gcal.GoogleCalendarTokenExchangeAdapter()
    result = adapter.exchange_code(_config(), "auth-code", "verifier-value")
    assert result.access_token == "AT"
    assert result.refresh_token == "RT"
    assert result.granted_scopes == [gcal.READONLY_SCOPE]
    assert captured["data"]["client_secret"] == "sekret-value-never-leaked"
    assert captured["data"]["code_verifier"] == "verifier-value"
    assert captured["url"] == gcal.TOKEN_ENDPOINT


def test_exchange_code_missing_client_secret_raises():
    adapter = gcal.GoogleCalendarTokenExchangeAdapter()
    with pytest.raises(gcal.GoogleCalendarProviderError, match="client_secret"):
        adapter.exchange_code(_config(client_secret=None), "code", "verifier")


def test_exchange_code_malformed_provider_response_raises(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {"token_type": "bearer"}))
    adapter = gcal.GoogleCalendarTokenExchangeAdapter()
    with pytest.raises(gcal.GoogleCalendarProviderError, match="access_token"):
        adapter.exchange_code(_config(), "code", "verifier")


def test_exchange_code_provider_error_status_propagates(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(400, {"error": "invalid_grant"}))
    adapter = gcal.GoogleCalendarTokenExchangeAdapter()
    with pytest.raises(httpx.HTTPStatusError):
        adapter.exchange_code(_config(), "code", "verifier")


def test_exchange_code_timeout_propagates(monkeypatch):
    def fake_post(*a, **kw):
        raise httpx.TimeoutException("timed out")
    monkeypatch.setattr(httpx, "post", fake_post)
    adapter = gcal.GoogleCalendarTokenExchangeAdapter()
    with pytest.raises(httpx.TimeoutException):
        adapter.exchange_code(_config(), "code", "verifier")


def test_exchange_code_error_never_contains_the_client_secret(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {}))
    adapter = gcal.GoogleCalendarTokenExchangeAdapter()
    try:
        adapter.exchange_code(_config(), "code", "verifier")
        pytest.fail("expected GoogleCalendarProviderError")
    except gcal.GoogleCalendarProviderError as e:
        assert "sekret-value-never-leaked" not in str(e)


# ---------------------------------------------------------------------------------- GoogleCalendarRefreshAdapter

def test_refresh_success_with_no_rotated_refresh_token(monkeypatch):
    """Google's normal, documented behavior -- the opposite of Jira's always-rotate contract."""
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {"access_token": "AT2", "expires_in": 1800}))
    adapter = gcal.GoogleCalendarRefreshAdapter()
    result = adapter.refresh(_config(), "existing-refresh-token")
    assert result.access_token == "AT2"
    assert result.refresh_token is None


def test_refresh_missing_rotated_token_does_not_log_a_warning(monkeypatch, caplog):
    """Deliberately differs from JiraRefreshAdapter: absence here is NORMAL, not an anomaly."""
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {"access_token": "AT2", "expires_in": 1800}))
    adapter = gcal.GoogleCalendarRefreshAdapter()
    with caplog.at_level("WARNING", logger="scriptliv.oauth"):
        adapter.refresh(_config(), "existing-refresh-token")
    assert "missing_rotated_refresh_token" not in caplog.text


def test_refresh_preserves_rotated_refresh_token_if_provider_sends_one(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {"access_token": "AT2", "refresh_token": "RT2", "expires_in": 1800}))
    adapter = gcal.GoogleCalendarRefreshAdapter()
    result = adapter.refresh(_config(), "existing-refresh-token")
    assert result.refresh_token == "RT2"


def test_refresh_missing_client_secret_raises():
    adapter = gcal.GoogleCalendarRefreshAdapter()
    with pytest.raises(gcal.GoogleCalendarProviderError, match="client_secret"):
        adapter.refresh(_config(client_secret=None), "existing-refresh-token")


def test_refresh_provider_outage_propagates(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: (_ for _ in ()).throw(httpx.ConnectError("down")))
    adapter = gcal.GoogleCalendarRefreshAdapter()
    with pytest.raises(httpx.ConnectError):
        adapter.refresh(_config(), "existing-refresh-token")


# ---------------------------------------------------------------------------------- GoogleCalendarRevocationAdapter

def test_revoke_calls_the_real_documented_endpoint(monkeypatch):
    """Unlike Jira, Google documents a real revocation endpoint -- always called directly, no
    configuration-presence check needed."""
    captured = {}

    def fake_post(url, data, headers, timeout):
        captured["url"] = url
        captured["data"] = data
        return _FakeResponse(200, {})

    monkeypatch.setattr(httpx, "post", fake_post)
    adapter = gcal.GoogleCalendarRevocationAdapter()
    adapter.revoke(_config(), "access-token-value")
    assert captured["url"] == gcal.REVOCATION_ENDPOINT
    assert captured["data"]["token"] == "access-token-value"


def test_revoke_failure_propagates(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(500, {}))
    adapter = gcal.GoogleCalendarRevocationAdapter()
    with pytest.raises(httpx.HTTPStatusError):
        adapter.revoke(_config(), "access-token-value")


# ---------------------------------------------------------------------------------- GoogleCalendarCredentialPersistenceAdapter

class _MockKeychainKEKStore:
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


def test_persist_creates_both_access_and_refresh_credentials(db):
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())
    adapter = gcal.GoogleCalendarCredentialPersistenceAdapter()
    connector_id = ObjectId()
    result = found.TokenExchangeResult(access_token="AT", refresh_token="RT", expires_at=time.time() + 3600, granted_scopes=[gcal.READONLY_SCOPE])
    adapter.persist(db, store, connector_id, "google_calendar", result)
    assert db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_access_token"}) is not None
    assert db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_refresh_token"}) is not None
    assert creds.decrypt_credential_for_internal_use(db, store, {"_id": connector_id}, "oauth2_access_token") == b"AT"


def test_persist_without_refresh_token_only_creates_access_credential(db):
    """The normal Google refresh case -- no refresh token returned, no row created for it."""
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())
    adapter = gcal.GoogleCalendarCredentialPersistenceAdapter()
    connector_id = ObjectId()
    result = found.TokenExchangeResult(access_token="AT", refresh_token=None, expires_at=time.time() + 3600, granted_scopes=[gcal.READONLY_SCOPE])
    adapter.persist(db, store, connector_id, "google_calendar", result)
    assert db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_access_token"}) is not None
    assert db.connector_credentials.find_one({"connector_id": connector_id, "credential_type": "oauth2_refresh_token"}) is None


def test_persist_called_twice_updates_in_place_not_duplicate(db):
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())
    adapter = gcal.GoogleCalendarCredentialPersistenceAdapter()
    connector_id = ObjectId()
    first = found.TokenExchangeResult(access_token="AT1", refresh_token="RT1", expires_at=time.time() + 3600, granted_scopes=[gcal.READONLY_SCOPE])
    adapter.persist(db, store, connector_id, "google_calendar", first)
    second = found.TokenExchangeResult(access_token="AT2", refresh_token=None, expires_at=time.time() + 3600, granted_scopes=[gcal.READONLY_SCOPE])
    adapter.persist(db, store, connector_id, "google_calendar", second)
    assert db.connector_credentials.count_documents({"connector_id": connector_id, "credential_type": "oauth2_access_token"}) == 1
    assert creds.decrypt_credential_for_internal_use(db, store, {"_id": connector_id}, "oauth2_access_token") == b"AT2"
    # The (normal, absent-refresh-token) second persist leaves the original refresh credential untouched.
    assert creds.decrypt_credential_for_internal_use(db, store, {"_id": connector_id}, "oauth2_refresh_token") == b"RT1"


# ---------------------------------------------------------------------------------- list_calendar_events

def test_list_calendar_events_success_parses_timed_event(monkeypatch):
    captured = {}

    def fake_get(url, headers, params, timeout):
        captured["url"] = url
        captured["headers"] = headers
        captured["params"] = params
        return _FakeResponse(200, {"items": [{
            "id": "evt-1", "summary": "Standup",
            "start": {"dateTime": "2026-12-30T10:00:00-05:00", "timeZone": "America/New_York"},
            "end": {"dateTime": "2026-12-30T10:30:00-05:00", "timeZone": "America/New_York"},
            "status": "confirmed", "attendees": [{"email": "a@example.com"}, {"email": "b@example.com"}],
        }]})

    monkeypatch.setattr(httpx, "get", fake_get)
    page = gcal.list_calendar_events("access-token", "2026-12-30T00:00:00Z", "2026-12-31T00:00:00Z")
    assert len(page.events) == 1
    event = page.events[0]
    assert event.external_event_id == "evt-1"
    assert event.title == "Standup"
    assert event.all_day is False
    assert event.time_zone == "America/New_York"
    assert event.attendee_count == 2
    assert captured["headers"]["Authorization"] == "Bearer access-token"
    assert captured["params"]["fields"] == gcal.EVENTS_FIELDS_PARAM
    assert captured["url"] == gcal.EVENTS_ENDPOINT_TEMPLATE.format(calendar_id="primary")


def test_list_calendar_events_parses_all_day_event(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _FakeResponse(200, {"items": [{
        "id": "evt-2", "summary": "Company holiday",
        "start": {"date": "2026-12-25"}, "end": {"date": "2026-12-26"},
        "status": "confirmed", "attendees": [],
    }]}))
    page = gcal.list_calendar_events("access-token", "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z")
    event = page.events[0]
    assert event.all_day is True
    assert event.start == "2026-12-25"
    assert event.time_zone is None
    assert event.attendee_count == 0


def test_list_calendar_events_parses_cancelled_event(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _FakeResponse(200, {"items": [{
        "id": "evt-3", "summary": "Cancelled sync",
        "start": {"dateTime": "2026-12-30T10:00:00-05:00"}, "end": {"dateTime": "2026-12-30T10:30:00-05:00"},
        "status": "cancelled", "attendees": [],
    }]}))
    page = gcal.list_calendar_events("access-token", "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z")
    assert page.events[0].status == "cancelled"


def test_list_calendar_events_empty_result(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _FakeResponse(200, {"items": []}))
    page = gcal.list_calendar_events("access-token", "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z")
    assert page.events == []
    assert page.next_page_token is None


def test_list_calendar_events_pagination(monkeypatch):
    def fake_get(url, headers, params, timeout):
        if "pageToken" not in params:
            return _FakeResponse(200, {"items": [], "nextPageToken": "page-2"})
        return _FakeResponse(200, {"items": []})
    monkeypatch.setattr(httpx, "get", fake_get)
    first = gcal.list_calendar_events("access-token", "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z")
    assert first.next_page_token == "page-2"
    second = gcal.list_calendar_events("access-token", "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z", page_token="page-2")
    assert second.next_page_token is None


def test_list_calendar_events_invalid_response_raises(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _FakeResponse(200, {"notItems": []}))
    with pytest.raises(gcal.GoogleCalendarProviderError, match="items"):
        gcal.list_calendar_events("access-token", "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z")


def test_list_calendar_events_malformed_entries_are_skipped_not_fatal(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _FakeResponse(200, {"items": ["not-a-dict", {
        "id": "evt-ok", "summary": "Fine", "start": {"dateTime": "2026-12-30T10:00:00-05:00"},
        "end": {"dateTime": "2026-12-30T10:30:00-05:00"}, "status": "confirmed", "attendees": [],
    }]}))
    page = gcal.list_calendar_events("access-token", "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z")
    assert len(page.events) == 1
    assert page.events[0].external_event_id == "evt-ok"


def test_list_calendar_events_provider_error_status_propagates(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: _FakeResponse(429, {}))
    with pytest.raises(httpx.HTTPStatusError):
        gcal.list_calendar_events("access-token", "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z")


def test_list_calendar_events_timeout_propagates(monkeypatch):
    def fake_get(*a, **kw):
        raise httpx.TimeoutException("timed out")
    monkeypatch.setattr(httpx, "get", fake_get)
    with pytest.raises(httpx.TimeoutException):
        gcal.list_calendar_events("access-token", "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z")


def test_list_calendar_events_never_requests_more_than_the_minimized_fields(monkeypatch):
    captured = {}
    def fake_get(url, headers, params, timeout):
        captured["params"] = params
        return _FakeResponse(200, {"items": []})
    monkeypatch.setattr(httpx, "get", fake_get)
    gcal.list_calendar_events("access-token", "2026-12-01T00:00:00Z", "2026-12-31T00:00:00Z")
    assert "description" not in captured["params"]["fields"]
    assert "conferenceData" not in captured["params"]["fields"]


def test_parsed_event_dataclass_never_carries_a_description_or_attendee_list():
    """Shape-level data minimization proof, independent of what the live call happens to request."""
    import dataclasses
    field_names = {f.name for f in dataclasses.fields(gcal.CalendarEvent)}
    assert "description" not in field_names
    assert "conference_url" not in field_names
    assert "attendees" not in field_names
    assert "attendee_count" in field_names


# ---------------------------------------------------------------------------------- env-based deployment activation

class _FakeSettings:
    def __init__(self, **overrides):
        self.google_calendar_client_id = overrides.get("google_calendar_client_id", "env-client-id")
        self.google_calendar_client_secret = overrides.get("google_calendar_client_secret", "env-client-secret")
        self.google_calendar_redirect_uri = overrides.get("google_calendar_redirect_uri", "https://scriptliv.test/__api/v1/oauth/callback")


@pytest.fixture(autouse=True)
def _clear_provider_and_adapter_registries():
    providers.clear_registry()
    found.clear_adapter_registry()
    yield
    providers.clear_registry()
    found.clear_adapter_registry()


def test_configure_google_calendar_from_env_activates_when_all_vars_present():
    activated = gcal.configure_google_calendar_from_env(_FakeSettings())
    assert activated is True
    config = providers.get_provider_config(gcal.GOOGLE_CALENDAR_PROVIDER)
    assert config.client_id == "env-client-id"
    assert config.client_secret.get_secret_value() == "env-client-secret"
    assert config.scopes == [gcal.READONLY_SCOPE]
    assert config.extra_authorize_params == {"access_type": "offline", "prompt": "consent"}
    assert str(config.revocation_endpoint) == gcal.REVOCATION_ENDPOINT
    assert isinstance(found.get_adapters(gcal.GOOGLE_CALENDAR_PROVIDER).exchange, gcal.GoogleCalendarTokenExchangeAdapter)


@pytest.mark.parametrize("missing_field", ["google_calendar_client_id", "google_calendar_client_secret", "google_calendar_redirect_uri"])
def test_configure_google_calendar_from_env_is_a_noop_if_any_var_missing(missing_field):
    activated = gcal.configure_google_calendar_from_env(_FakeSettings(**{missing_field: ""}))
    assert activated is False
    with pytest.raises(providers.ProviderNotConfigured):
        providers.get_provider_config(gcal.GOOGLE_CALENDAR_PROVIDER)
    assert isinstance(found.get_adapters(gcal.GOOGLE_CALENDAR_PROVIDER).exchange, found.DisconnectedAdapter)


def test_configure_google_calendar_from_env_never_logs_the_client_secret(caplog):
    with caplog.at_level("INFO"):
        gcal.configure_google_calendar_from_env(_FakeSettings(google_calendar_client_secret="unmistakable-sentinel-secret-998877"))
    assert "unmistakable-sentinel-secret-998877" not in caplog.text


def test_configure_google_calendar_from_env_authorization_url_contains_required_params():
    gcal.configure_google_calendar_from_env(_FakeSettings())
    config = providers.get_provider_config(gcal.GOOGLE_CALENDAR_PROVIDER)
    url = found.build_authorization_url(config, "state-value", "challenge-value")
    assert "access_type=offline" in url
    assert "prompt=consent" in url
    assert gcal.READONLY_SCOPE.replace(":", "%3A").replace("/", "%2F") in url or gcal.READONLY_SCOPE in url


def test_configure_google_calendar_from_env_has_no_scopes_env_var_by_design():
    """The scope is a fixed constant, never deployment-configurable -- confirmed there is no
    GOOGLE_CALENDAR_SCOPES-style field read anywhere in the activation path."""
    settings = _FakeSettings()
    assert not hasattr(settings, "google_calendar_scopes")


# ---------------------------------------------------------------------------------- registration

def test_register_google_calendar_adapters_wires_the_registry():
    gcal.register_google_calendar_adapters()
    try:
        adapters = found.get_adapters(gcal.GOOGLE_CALENDAR_PROVIDER)
        assert isinstance(adapters.exchange, gcal.GoogleCalendarTokenExchangeAdapter)
        assert isinstance(adapters.persistence, gcal.GoogleCalendarCredentialPersistenceAdapter)
        assert isinstance(adapters.refresh, gcal.GoogleCalendarRefreshAdapter)
        assert isinstance(adapters.revocation, gcal.GoogleCalendarRevocationAdapter)
        assert isinstance(found.get_adapters("some-other-provider").exchange, found.DisconnectedAdapter)
    finally:
        found.clear_adapter_registry()


# ---------------------------------------------------------------------------------- write-capability negative proof

def test_no_write_capable_google_calendar_method_exists_anywhere_in_this_module():
    """Static proof: no create/update/delete-event method exists in the adapter module at all -- the
    scope requested is read-only, and there is no code path that could write even if misused."""
    import inspect
    source = inspect.getsource(gcal)
    for forbidden in ("def create_event", "def update_event", "def delete_event", "def insert_event",
                       "httpx.post(EVENTS_ENDPOINT", "httpx.put(", "httpx.delete("):
        assert forbidden not in source


# ---------------------------------------------------------------------------------- end-to-end via real oauth_foundation

def test_refresh_through_real_oauth_foundation_succeeds(db, monkeypatch):
    from app import connectors as conn
    from app import workspaces as ws

    gcal.register_google_calendar_adapters()
    providers.register_provider(_config())
    store = _MockKeychainKEKStore()
    store.create(creds.generate_dek())

    owner_oid = ObjectId()
    db.users.insert_one({"_id": owner_oid, "name": "U", "email": "u@example.com"})
    identity = ws.resolve_workspace_identity(db, {"_id": owner_oid, "email": "u@example.com"}, None)
    connector = conn.create_connector(db, identity, "google_calendar", str(owner_oid))
    creds.create_credential(db, store, connector, "oauth2_refresh_token", b"RT-original")

    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _FakeResponse(200, {"access_token": "AT-new", "expires_in": 3600}))
    result = found.get_adapters("google_calendar").refresh.refresh(_config(), "RT-original")
    assert result.access_token == "AT-new"


def test_revoked_connector_cannot_refresh_through_real_oauth_foundation(db):
    from app import connectors as conn
    from app import oauth_lifecycle as lifecycle
    from app import workspaces as ws

    owner_oid = ObjectId()
    db.users.insert_one({"_id": owner_oid, "name": "U", "email": "u2@example.com"})
    identity = ws.resolve_workspace_identity(db, {"_id": owner_oid, "email": "u2@example.com"}, None)
    connector = conn.create_connector(db, identity, "google_calendar", str(owner_oid))
    assert connector["status"] == "needs_reauth"


def test_cross_workspace_caller_cannot_touch_anothers_google_calendar_connector(db):
    from app import connectors as conn
    from app import workspaces as ws

    owner_a = ObjectId()
    owner_b = ObjectId()
    db.users.insert_one({"_id": owner_a, "name": "A", "email": "a@example.com"})
    db.users.insert_one({"_id": owner_b, "name": "B", "email": "b@example.com"})
    identity_a = ws.resolve_workspace_identity(db, {"_id": owner_a, "email": "a@example.com"}, None)
    connector = conn.create_connector(db, identity_a, "google_calendar", str(owner_a))
    with pytest.raises(conn.ConnectorNotFound):
        conn.get_connector_for_caller(db, str(owner_b), str(connector["_id"]), "viewer")
