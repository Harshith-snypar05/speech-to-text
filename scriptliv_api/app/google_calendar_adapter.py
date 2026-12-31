"""P3.3 Workstream A (OWNER AUTHORIZED 2026-12-29) -- Google Calendar OAuth 2.0 adapter, READ-ONLY. Mirrors
`app/oauth_jira_adapter.py`'s own structure exactly (same adapter classes, same registration pattern) --
the ONLY provider-specific pieces are Google's endpoints/scope/event-listing shape.

VERIFIED against official Google documentation (developers.google.com, fetched 2026-12-29), not assumed:
- Authorization endpoint `https://accounts.google.com/o/oauth2/v2/auth`, token endpoint
  `https://oauth2.googleapis.com/token`, revocation endpoint `https://oauth2.googleapis.com/revoke` (a
  REAL, documented endpoint -- unlike Jira's absent one, `GoogleCalendarRevocationAdapter` below calls it
  directly, no guessing required).
- Scope is fixed to `https://www.googleapis.com/auth/calendar.events.readonly` -- read-only, no write
  capability requested or possible through this scope. Not environment-configurable: this module never
  requests a broader scope than the one feature (meeting preparation) actually needs.
- A refresh token is only issued when `access_type=offline` AND `prompt=consent` are BOTH present as
  authorization URL parameters (not scopes, unlike Jira's `offline_access` scope) -- applied via
  `configure_google_calendar_from_env`'s `extra_authorize_params`.
- Google's refresh response does NOT normally include a new `refresh_token` (opposite of Jira's documented
  always-rotate behavior) -- `GoogleCalendarRefreshAdapter` below does NOT log a warning on its absence,
  deliberately differing from `JiraRefreshAdapter`'s own warning, since an absent refresh token here is the
  NORMAL case, not an anomaly.
- `GET https://www.googleapis.com/calendar/v3/calendars/{calendarId}/events` supports a `fields` partial-
  response parameter -- used here to request only `id, summary, start, end, status, attendees` (plus
  `nextPageToken`), never the full event resource (description, conference data, full attendee list,
  etc.) -- data minimization enforced at the wire level, not just by what this module's own dataclass
  happens to expose.
- V1 reads only the `primary` calendar -- no calendar-list UI or multi-calendar selection exists anywhere
  in this codebase yet; out of scope for this workstream.

No real Google OAuth client id/secret is registered anywhere in this module or this repository --
`register_google_calendar_adapters`/`configure_google_calendar_from_env` below must still be given real,
owner-provisioned values via environment variables; neither function invents or hardcodes one."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import httpx

from . import credentials as creds
from . import oauth_foundation as found
from .oauth_providers import ProviderConfig

GOOGLE_CALENDAR_PROVIDER = "google_calendar"
HTTP_TIMEOUT_SECONDS = 10.0
log = logging.getLogger("scriptliv.oauth")

# Google's own platform-wide OAuth 2.0 endpoints -- fixed constants, not deployment-specific (unlike
# client_id/client_secret/redirect_uri). Verified against official documentation, 2026-12-29.
AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
REVOCATION_ENDPOINT = "https://oauth2.googleapis.com/revoke"
EVENTS_ENDPOINT_TEMPLATE = "https://www.googleapis.com/calendar/v3/calendars/{calendar_id}/events"

READONLY_SCOPE = "https://www.googleapis.com/auth/calendar.events.readonly"
PRIMARY_CALENDAR_ID = "primary"
EVENTS_FIELDS_PARAM = "items(id,summary,start,end,status,attendees),nextPageToken"
DEFAULT_MAX_RESULTS = 250


class GoogleCalendarProviderError(Exception):
    """Raised for any invalid, malformed, or unexpected provider response -- never silently trusted."""


def _require_fields(payload: dict, *fields: str) -> None:
    missing = [f for f in fields if f not in payload or payload[f] in (None, "")]
    if missing:
        raise GoogleCalendarProviderError(f"provider response missing required field(s): {missing}")


class GoogleCalendarTokenExchangeAdapter:
    """Calls Google's token endpoint directly -- no secret or token is ever logged; httpx's own exception
    types (timeout, connection error) propagate unchanged, never caught-and-hidden here."""

    def exchange_code(self, config: ProviderConfig, code: str, code_verifier: str) -> found.TokenExchangeResult:
        if config.client_secret is None:
            raise GoogleCalendarProviderError("no client_secret configured for this provider")
        body = {
            "grant_type": "authorization_code",
            "client_id": config.client_id,
            "client_secret": config.client_secret.get_secret_value(),
            "code": code,
            "redirect_uri": str(config.redirect_uri),
        }
        if config.pkce_required:
            body["code_verifier"] = code_verifier
        response = httpx.post(str(config.token_endpoint), data=body,
                               headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=HTTP_TIMEOUT_SECONDS)
        response.raise_for_status()
        payload = response.json()
        _require_fields(payload, "access_token", "expires_in")
        granted_scope_str = payload.get("scope", "")
        return found.TokenExchangeResult(
            access_token=payload["access_token"],
            refresh_token=payload.get("refresh_token"),
            expires_at=time.time() + float(payload["expires_in"]),
            granted_scopes=granted_scope_str.split() if granted_scope_str else [],
        )


class GoogleCalendarCredentialPersistenceAdapter:
    """Writes under the existing, accepted D7 credential-type taxonomy -- `oauth2_access_token` always;
    `oauth2_refresh_token` only if the provider actually returned one (Google normally omits it on a
    refresh call -- see module docstring; never invent a value here if none was given). Create-or-update,
    same pattern as `JiraCredentialPersistenceAdapter`."""

    def persist(self, db, store, connector_id, provider: str, result: found.TokenExchangeResult) -> dict:
        connector = {"_id": connector_id}
        access_doc = self._upsert(db, store, connector, "oauth2_access_token", result.access_token.encode("utf-8"))
        refresh_doc = None
        if result.refresh_token is not None:
            refresh_doc = self._upsert(db, store, connector, "oauth2_refresh_token", result.refresh_token.encode("utf-8"))
        return {"access_token_credential_id": access_doc["_id"], "refresh_token_credential_id": refresh_doc["_id"] if refresh_doc else None}

    @staticmethod
    def _upsert(db, store, connector: dict, credential_type: str, plaintext: bytes) -> dict:
        existing = db.connector_credentials.find_one({"connector_id": connector["_id"], "credential_type": credential_type})
        if existing is None:
            return creds.create_credential(db, store, connector, credential_type, plaintext)
        return creds.update_credential(db, store, existing, plaintext)


class GoogleCalendarRefreshAdapter:
    def refresh(self, config: ProviderConfig, refresh_token: str) -> found.TokenExchangeResult:
        if config.client_secret is None:
            raise GoogleCalendarProviderError("no client_secret configured for this provider")
        body = {
            "grant_type": "refresh_token",
            "client_id": config.client_id,
            "client_secret": config.client_secret.get_secret_value(),
            "refresh_token": refresh_token,
        }
        response = httpx.post(str(config.token_endpoint), data=body,
                               headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=HTTP_TIMEOUT_SECONDS)
        response.raise_for_status()
        payload = response.json()
        _require_fields(payload, "access_token", "expires_in")
        granted_scope_str = payload.get("scope", "")
        # Unlike JiraRefreshAdapter: Google normally does NOT return a new refresh_token on refresh -- its
        # absence here is the documented, expected case, so no warning is logged (deliberately differing
        # from Jira's always-rotate behavior).
        return found.TokenExchangeResult(
            access_token=payload["access_token"],
            refresh_token=payload.get("refresh_token"),
            expires_at=time.time() + float(payload["expires_in"]),
            granted_scopes=granted_scope_str.split() if granted_scope_str else [],
        )


class GoogleCalendarRevocationAdapter:
    """Google documents a real revocation endpoint (unlike Jira) -- always calls it directly, no
    configuration-presence check needed."""

    def revoke(self, config: ProviderConfig, token: str) -> None:
        response = httpx.post(REVOCATION_ENDPOINT, data={"token": token},
                               headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=HTTP_TIMEOUT_SECONDS)
        response.raise_for_status()


@dataclass
class CalendarEvent:
    """Deliberately minimal -- no description, no conference-call URL, no full attendee list. Matches
    exactly what `EVENTS_FIELDS_PARAM` requests from Google; data minimization enforced at the wire level,
    not just by this dataclass's own shape."""
    external_event_id: str
    title: str
    start: str
    end: str
    all_day: bool
    time_zone: str | None
    status: str
    attendee_count: int


@dataclass
class CalendarEventsPage:
    events: list[CalendarEvent]
    next_page_token: str | None


def _parse_event(raw: dict) -> CalendarEvent:
    start_obj = raw.get("start") or {}
    end_obj = raw.get("end") or {}
    all_day = "date" in start_obj and "dateTime" not in start_obj
    if all_day:
        start, end, tz = start_obj.get("date", ""), end_obj.get("date", ""), None
    else:
        start, end, tz = start_obj.get("dateTime", ""), end_obj.get("dateTime", ""), start_obj.get("timeZone")
    return CalendarEvent(
        external_event_id=raw.get("id", ""),
        title=raw.get("summary") or "",
        start=start, end=end, all_day=all_day, time_zone=tz,
        status=raw.get("status", "confirmed"),
        attendee_count=len(raw.get("attendees") or []),   # the attendee objects themselves are discarded immediately
    )


def list_calendar_events(access_token: str, time_min: str, time_max: str,
                          page_token: str | None = None, max_results: int = DEFAULT_MAX_RESULTS) -> CalendarEventsPage:
    """GETs the `primary` calendar only (V1). `singleEvents=true` expands recurring events into concrete
    instances; `orderBy=startTime` requires that. httpx's own exceptions propagate unchanged, exactly like
    every other adapter call in this module."""
    params = {
        "timeMin": time_min, "timeMax": time_max, "singleEvents": "true", "orderBy": "startTime",
        "maxResults": str(max_results), "fields": EVENTS_FIELDS_PARAM,
    }
    if page_token:
        params["pageToken"] = page_token
    response = httpx.get(EVENTS_ENDPOINT_TEMPLATE.format(calendar_id=PRIMARY_CALENDAR_ID),
                          headers={"Authorization": f"Bearer {access_token}"}, params=params, timeout=HTTP_TIMEOUT_SECONDS)
    response.raise_for_status()
    payload = response.json()
    items = payload.get("items")
    if not isinstance(items, list):
        raise GoogleCalendarProviderError("events response missing 'items' list")
    events = [_parse_event(raw) for raw in items if isinstance(raw, dict)]
    return CalendarEventsPage(events=events, next_page_token=payload.get("nextPageToken"))


def register_google_calendar_adapters() -> None:
    """The one place Google Calendar's real adapters are registered -- never called automatically on
    import, never called with real provider credentials by this module itself."""
    found.register_adapters(GOOGLE_CALENDAR_PROVIDER, found.AdapterSet(
        exchange=GoogleCalendarTokenExchangeAdapter(),
        persistence=GoogleCalendarCredentialPersistenceAdapter(),
        refresh=GoogleCalendarRefreshAdapter(),
        revocation=GoogleCalendarRevocationAdapter(),
    ))


def configure_google_calendar_from_env(settings) -> bool:
    """Requires GOOGLE_CALENDAR_CLIENT_ID, GOOGLE_CALENDAR_CLIENT_SECRET, GOOGLE_CALENDAR_REDIRECT_URI to
    ALL be set -- never partially configures; if any is missing, this is a no-op and Google Calendar stays
    on `DisconnectedAdapter`. Returns True iff activated. Scope is NOT read from the environment -- it is
    the fixed `READONLY_SCOPE` constant, since this feature never needs anything broader.

    `access_type=offline` + `prompt=consent` are both applied unconditionally -- required to receive a
    refresh token at all (Google's documented behavior, not optional)."""
    if not (settings.google_calendar_client_id and settings.google_calendar_client_secret and settings.google_calendar_redirect_uri):
        return False
    from . import oauth_providers as providers
    register_google_calendar_adapters()
    providers.register_provider(providers.ProviderConfig(
        provider=GOOGLE_CALENDAR_PROVIDER,
        authorization_endpoint=AUTHORIZATION_ENDPOINT,
        token_endpoint=TOKEN_ENDPOINT,
        client_id=settings.google_calendar_client_id,
        client_secret=settings.google_calendar_client_secret,
        redirect_uri=settings.google_calendar_redirect_uri,
        scopes=[READONLY_SCOPE],
        pkce_required=True,
        revocation_endpoint=REVOCATION_ENDPOINT,
        extra_authorize_params={"access_type": "offline", "prompt": "consent"},
    ))
    return True
