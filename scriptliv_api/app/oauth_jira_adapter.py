"""P3.2.5 Stage 2 -- Jira Cloud OAuth 2.0 (3LO) adapter implementations (plan doc SS36, OWNER AUTHORIZED
2026-12-28, Jira Cloud only). The ONLY provider with real adapters anywhere in this codebase -- every
other provider still resolves to `oauth_foundation.DisconnectedAdapter` by default.

VERIFIED against official Atlassian documentation (developer.atlassian.com, fetched 2026-12-28), not
assumed from general knowledge:
- Authorization endpoint `https://auth.atlassian.com/authorize` requires `audience=api.atlassian.com` and
  `prompt=consent` -- both documented as REQUIRED, not optional. Applied via `ProviderConfig.
  extra_authorize_params` in `configure_jira_from_env` below, never hardcoded into the generic,
  provider-agnostic `oauth_foundation.build_authorization_url`.
- Token endpoint `https://auth.atlassian.com/oauth/token` requires `client_id` + `client_secret` even when
  PKCE is also used (PKCE is additive here, not a substitute for client authentication). The docs do not
  mention PKCE at all -- sending `code_challenge`/`code_verifier` anyway is harmless defense-in-depth, not
  a documented requirement.
- `offline_access` must be included in the requested scope to receive a refresh token at all.
- Refresh tokens ROTATE on every use (documented, not "may or may not" as an earlier, unverified version
  of this module assumed) -- `JiraRefreshAdapter` below logs (never raises) if a refresh response omits a
  new refresh_token, since that would contradict documented behavior.
- `GET https://api.atlassian.com/oauth/token/accessible-resources` (Bearer token) returns, in one call,
  every site the token can reach, each with its own cloud `id` -- required to construct any later Jira
  REST API URL (`https://api.atlassian.com/ex/jira/{cloudid}/...`). Resolved once, best-effort, right
  after the first successful persist (see `JiraCredentialPersistenceAdapter`); never blocks credential
  persistence on failure, and never re-fetched on a refresh (the cloud id for an existing connector does
  not change).
- Atlassian does not document a programmatic token-revocation endpoint (grants are revoked through the
  Connected Apps UI only) -- `JiraRevocationAdapter` still does not guess at one; see its own docstring.
- UNRESOLVED, not independently verified by a live call: whether `offline_access` itself is echoed back in
  the token response's `scope` field. If it is not, `oauth_foundation.validate_granted_scopes` (which
  requires every requested scope to appear in the granted list) would reject a fully successful exchange
  that DID return a refresh token, as a false "narrowed scope" failure. This cannot be resolved without a
  real sandbox call (blocked, no real credentials exist); flagged for first verification once Phase F
  credentials are available, rather than guessed at here.

No real Jira client_id/client_secret/sandbox site is registered anywhere in this module or this
repository -- `register_jira_adapters`/`configure_jira_from_env` below must still be given real,
owner-provisioned values (the latter reads them from environment variables; neither function invents or
hardcodes one)."""
from __future__ import annotations

import logging
import time

import httpx

from . import credentials as creds
from . import oauth_foundation as found
from .oauth_providers import ProviderConfig

JIRA_PROVIDER = "jira"
HTTP_TIMEOUT_SECONDS = 10.0
log = logging.getLogger("scriptliv.oauth")

# Atlassian's own platform-wide OAuth 2.0 (3LO) endpoints -- the same for every Atlassian OAuth app, never
# deployment-specific, so these are fixed constants rather than environment-configurable (unlike
# client_id/client_secret/redirect_uri, which genuinely differ per deployment). Verified against official
# documentation, 2026-12-28.
AUTHORIZATION_ENDPOINT = "https://auth.atlassian.com/authorize"
TOKEN_ENDPOINT = "https://auth.atlassian.com/oauth/token"
ACCESSIBLE_RESOURCES_ENDPOINT = "https://api.atlassian.com/oauth/token/accessible-resources"


class JiraProviderError(Exception):
    """Raised for any invalid, malformed, or unexpected provider response -- never silently trusted."""


def _require_fields(payload: dict, *fields: str) -> None:
    missing = [f for f in fields if f not in payload or payload[f] in (None, "")]
    if missing:
        raise JiraProviderError(f"provider response missing required field(s): {missing}")


class JiraTokenExchangeAdapter:
    """Calls Atlassian's token endpoint directly -- no secret or token is ever logged; httpx's own
    exception types (timeout, connection error) propagate unchanged, never caught-and-hidden here."""

    def exchange_code(self, config: ProviderConfig, code: str, code_verifier: str) -> found.TokenExchangeResult:
        if config.client_secret is None:
            raise JiraProviderError("no client_secret configured for this provider")
        body = {
            "grant_type": "authorization_code",
            "client_id": config.client_id,
            "client_secret": config.client_secret.get_secret_value(),
            "code": code,
            "redirect_uri": str(config.redirect_uri),
        }
        if config.pkce_required:
            body["code_verifier"] = code_verifier
        response = httpx.post(str(config.token_endpoint), json=body, timeout=HTTP_TIMEOUT_SECONDS)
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


def fetch_accessible_resources(access_token: str) -> list[dict]:
    """GET the accessible-resources endpoint with the given access token. Raises `JiraProviderError` for
    an empty or malformed response; httpx's own exceptions (timeout, connection error, non-2xx status via
    `raise_for_status`) propagate unchanged, exactly like every other adapter call in this module."""
    response = httpx.get(ACCESSIBLE_RESOURCES_ENDPOINT, headers={"Authorization": f"Bearer {access_token}"},
                          timeout=HTTP_TIMEOUT_SECONDS)
    response.raise_for_status()
    resources = response.json()
    if not isinstance(resources, list) or not resources:
        raise JiraProviderError("accessible-resources returned no sites")
    for site in resources:
        _require_fields(site, "id", "url")
    return resources


class JiraCredentialPersistenceAdapter:
    """Writes under the existing, accepted D7 credential-type taxonomy -- `oauth2_access_token` always;
    `oauth2_refresh_token` only if the provider actually returned one (documented: Atlassian rotates the
    refresh token on every use, so a normal refresh always supplies a new one -- `JiraRefreshAdapter`
    below logs if one is unexpectedly missing; never invent a value here if none was given). Create-or-
    update: a connector's very first exchange creates both rows; any later call (refresh) updates the
    existing ones in place via `app.credentials.update_credential`, never a second, divergent write path."""

    def persist(self, db, store, connector_id, provider: str, result: found.TokenExchangeResult) -> dict:
        connector = {"_id": connector_id}
        access_doc = self._upsert(db, store, connector, "oauth2_access_token", result.access_token.encode("utf-8"))
        refresh_doc = None
        if result.refresh_token is not None:
            refresh_doc = self._upsert(db, store, connector, "oauth2_refresh_token", result.refresh_token.encode("utf-8"))
        self._resolve_cloud_id_once(db, connector_id, result.access_token)
        return {"access_token_credential_id": access_doc["_id"], "refresh_token_credential_id": refresh_doc["_id"] if refresh_doc else None}

    @staticmethod
    def _resolve_cloud_id_once(db, connector_id, access_token: str) -> None:
        """Best-effort, and only on the FIRST persist for a connector (a refresh calls `persist` again,
        but the cloud id for an existing site never changes, so re-fetching every refresh would be a
        pointless extra live call and a new failure mode on the refresh path). A failure here is logged,
        never raised -- the OAuth grant itself (the access/refresh tokens already written above) is still
        valid and usable even if this secondary lookup fails; a later caller can retry it."""
        existing = db.connectors.find_one({"_id": connector_id}, {"provider_metadata.jira_cloud_id": 1})
        if existing and existing.get("provider_metadata", {}).get("jira_cloud_id"):
            return
        try:
            resources = fetch_accessible_resources(access_token)
            site = resources[0]
            db.connectors.update_one({"_id": connector_id}, {"$set": {
                "provider_metadata": {"jira_cloud_id": site["id"], "jira_site_url": site["url"]}}})
        except Exception as e:
            log.error("oauth_jira_accessible_resources_failed connector_id=%s error_type=%s", connector_id, type(e).__name__)

    @staticmethod
    def _upsert(db, store, connector: dict, credential_type: str, plaintext: bytes) -> dict:
        existing = db.connector_credentials.find_one({"connector_id": connector["_id"], "credential_type": credential_type})
        if existing is None:
            return creds.create_credential(db, store, connector, credential_type, plaintext)
        return creds.update_credential(db, store, existing, plaintext)


class JiraRefreshAdapter:
    def refresh(self, config: ProviderConfig, refresh_token: str) -> found.TokenExchangeResult:
        if config.client_secret is None:
            raise JiraProviderError("no client_secret configured for this provider")
        body = {
            "grant_type": "refresh_token",
            "client_id": config.client_id,
            "client_secret": config.client_secret.get_secret_value(),
            "refresh_token": refresh_token,
        }
        response = httpx.post(str(config.token_endpoint), json=body, timeout=HTTP_TIMEOUT_SECONDS)
        response.raise_for_status()
        payload = response.json()
        _require_fields(payload, "access_token", "expires_in")
        granted_scope_str = payload.get("scope", "")
        new_refresh_token = payload.get("refresh_token")
        if new_refresh_token is None:
            # Documented Atlassian behavior is mandatory rotation on every refresh -- this is unexpected,
            # not normal, but not fatal: the caller's own persistence layer leaves the existing
            # refresh-token row untouched (never cleared to None) rather than this adapter inventing one.
            log.warning("oauth_jira_refresh_response_missing_rotated_refresh_token")
        return found.TokenExchangeResult(
            access_token=payload["access_token"],
            refresh_token=new_refresh_token,
            expires_at=time.time() + float(payload["expires_in"]),
            granted_scopes=granted_scope_str.split() if granted_scope_str else [],
        )


class JiraRevocationAdapter:
    """Only ever calls a revocation endpoint the deployment explicitly configured. Raises
    `JiraProviderError` (never silently succeeds) if none is configured -- this module does not guess at
    Atlassian's revocation mechanism, since none is confirmed via authoritative documentation at the time
    this was written."""

    def revoke(self, config: ProviderConfig, token: str) -> None:
        if config.revocation_endpoint is None:
            raise JiraProviderError(
                "no revocation_endpoint configured for this provider -- Atlassian's OAuth 2.0 (3LO) "
                "revocation mechanism was not confirmed via authoritative documentation; configure one "
                "explicitly once confirmed, rather than guessing at a URL here")
        if config.client_secret is None:
            raise JiraProviderError("no client_secret configured for this provider")
        body = {"client_id": config.client_id, "client_secret": config.client_secret.get_secret_value(), "token": token}
        response = httpx.post(str(config.revocation_endpoint), json=body, timeout=HTTP_TIMEOUT_SECONDS)
        response.raise_for_status()


def register_jira_adapters() -> None:
    """The one place Jira's real adapters are registered -- never called automatically on import, never
    called with real provider credentials by this module itself. A deployment-time caller, separately,
    still has to call `oauth_providers.register_provider` with a real, owner-provisioned `ProviderConfig`
    before anything here is actually reachable; registering adapters alone does not register credentials."""
    found.register_adapters(JIRA_PROVIDER, found.AdapterSet(
        exchange=JiraTokenExchangeAdapter(),
        persistence=JiraCredentialPersistenceAdapter(),
        refresh=JiraRefreshAdapter(),
        revocation=JiraRevocationAdapter(),
    ))


def configure_jira_from_env(settings) -> bool:
    """The one place Jira is actually activated from deployment configuration (`settings` is an
    `app.config.Settings` instance -- passed in rather than imported here, matching every other
    deployment-time caller's own convention of calling `get_settings()` itself). Requires
    JIRA_CLIENT_ID, JIRA_CLIENT_SECRET, JIRA_REDIRECT_URI, and JIRA_SCOPES to ALL be set -- never
    partially configures; if any is missing, this is a no-op and Jira stays on `DisconnectedAdapter`
    (the same safe default every other provider has). Returns True iff Jira was activated.

    `audience=api.atlassian.com` and `prompt=consent` are both applied unconditionally -- documented as
    REQUIRED authorization parameters (developer.atlassian.com, verified 2026-12-28), not something a
    deployment can opt out of. `revocation_endpoint` is left unset: Atlassian documents no programmatic
    revocation endpoint (see `JiraRevocationAdapter`'s own docstring) -- this function does not invent
    one just because it could technically be added to `JIRA_SCOPES`-style env config."""
    if not (settings.jira_client_id and settings.jira_client_secret and settings.jira_redirect_uri and settings.jira_scopes):
        return False
    from . import oauth_providers as providers
    register_jira_adapters()
    providers.register_provider(providers.ProviderConfig(
        provider=JIRA_PROVIDER,
        authorization_endpoint=AUTHORIZATION_ENDPOINT,
        token_endpoint=TOKEN_ENDPOINT,
        client_id=settings.jira_client_id,
        client_secret=settings.jira_client_secret,
        redirect_uri=settings.jira_redirect_uri,
        scopes=settings.jira_scopes.split(),
        pkce_required=True,
        revocation_endpoint=None,
        extra_authorize_params={"audience": "api.atlassian.com", "prompt": "consent"},
    ))
    return True
