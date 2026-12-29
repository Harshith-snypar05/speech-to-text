"""P3.2.5 OAuth HTTP surface -- Stage 1 (plan doc SS34) connect/callback validation + Stage 2 (plan doc
SS36, OWNER AUTHORIZED 2026-12-28, Jira Cloud only) real exchange/persistence/refresh/revocation. Reuses
`app.connectors.get_connector_for_caller` for authorization exactly as every other connector-scoped route
does -- never a separate or weaker check; the callback step additionally revalidates it via
`oauth_foundation.revalidate_connector_permission`, since permission can change in the window between
connect and callback.

The callback route is deliberately NOT behind `current_user`: a provider's redirect carries no ScriptLiv
session, by the nature of the OAuth flow. Its security comes entirely from `state`'s unguessability,
single-use enforcement, and TTL expiry (app.oauth_lifecycle.validate_oauth_state) -- not from a session
cookie that structurally cannot be present at this step.

For a provider with nothing registered (every provider except Jira, and Jira itself until a real
`ProviderConfig` with real credentials is registered at deployment time), the callback route's behavior is
UNCHANGED from Stage 1: validated-only, token exchange not attempted. Only once real adapters AND a real
config exist for a given `provider` string does this route actually call into `complete_authorization`."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .. import connectors as conn
from .. import oauth_foundation as found
from .. import oauth_lifecycle as lifecycle
from ..deps import current_user, db_dep, store_dep

router = APIRouter(prefix="/v1", tags=["oauth"])


def _err(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


def _is_connected(provider: str) -> bool:
    """True once a provider has real adapters registered -- never true for anything this task didn't
    explicitly authorize (today: Jira only, and only once a real ProviderConfig is also registered)."""
    adapters = found.get_adapters(provider)
    return not isinstance(adapters.exchange, found.DisconnectedAdapter)


class ConnectIn(BaseModel):
    provider: str


class ConnectOut(BaseModel):
    authorization_url: str
    state: str


@router.post("/connectors/{connector_id}/oauth/connect", status_code=201, response_model=ConnectOut)
def connect(connector_id: str, body: ConnectIn, user=Depends(current_user), db=Depends(db_dep)):
    try:
        connector = conn.get_connector_for_caller(db, str(user["_id"]), connector_id, "admin")
    except conn.ConnectorNotFound:
        _err(404, "not_found", "Connector not found.")
    try:
        url, state = found.create_pending_authorization(db, connector, body.provider, str(user["_id"]))
    except Exception as e:
        from ..oauth_providers import ProviderNotConfigured
        if isinstance(e, ProviderNotConfigured):
            _err(400, "provider_not_configured", str(e))
        raise
    return ConnectOut(authorization_url=url, state=state)


class CallbackOut(BaseModel):
    validated: bool
    connector_id: str | None = None
    provider: str | None = None
    status: str | None = None
    detail: str


@router.get("/oauth/callback", response_model=CallbackOut)
def callback(state: str = Query(...), code: str | None = Query(default=None), error: str | None = Query(default=None),
             db=Depends(db_dep), store=Depends(store_dep)):
    cb = lifecycle.OAuthCallbackRequest(state=state, code=code, error=error)
    try:
        result = found.validate_callback(db, cb)
    except lifecycle.OAuthStateError as e:
        _err(400, "invalid_state", str(e))
    except ValueError as e:
        _err(400, "invalid_callback", str(e))

    if not _is_connected(result.provider):
        return CallbackOut(validated=True, connector_id=str(result.connector_id), provider=result.provider,
                            detail="state and PKCE context validated; token exchange is not implemented for this provider")

    raw_code = cb.code.get_secret_value() if cb.code is not None else None
    try:
        found.complete_authorization(db, store, result.provider, result, raw_code)
    except found.ConnectorPermissionRevoked as e:
        _err(403, "permission_revoked", str(e))
    except found.GrantedScopeError as e:
        _err(400, "scope_narrowed", str(e))
    except Exception as e:
        _err(502, "provider_exchange_failed", f"{type(e).__name__}: authorization/token exchange failed")
    return CallbackOut(validated=True, connector_id=str(result.connector_id), provider=result.provider,
                        status="active", detail="authorization complete; credentials encrypted and persisted")


class RefreshOut(BaseModel):
    refreshed: bool
    detail: str


@router.post("/connectors/{connector_id}/oauth/refresh", response_model=RefreshOut)
def refresh(connector_id: str, user=Depends(current_user), db=Depends(db_dep), store=Depends(store_dep)):
    try:
        connector = conn.get_connector_for_caller(db, str(user["_id"]), connector_id, "admin")
    except conn.ConnectorNotFound:
        _err(404, "not_found", "Connector not found.")
    provider = connector.get("provider")
    if not _is_connected(provider):
        _err(400, "provider_not_configured", f"no refresh adapter registered for provider {provider!r}")
    try:
        doc = found.refresh_credential(db, store, provider, connector)
    except Exception as e:
        from .. import credentials as creds
        if isinstance(e, creds.CredentialNotFound):
            _err(404, "not_found", "No refresh token on file for this connector.")
        if isinstance(e, creds.CredentialNeedsReauth):
            # Raised by decrypt_credential_for_internal_use's own local status check, BEFORE any provider
            # adapter call is reached -- never a provider failure, so never the 502 bucket below.
            _err(409, "reauthorization_required", "This connector must be authorized again before it can refresh its token.")
        _err(502, "provider_refresh_failed", f"{type(e).__name__}: token refresh failed")
    if doc is None:
        return RefreshOut(refreshed=False, detail="a refresh for this connector was already in progress; not retried")
    return RefreshOut(refreshed=True, detail="token refreshed and persisted")


class RevokeOut(BaseModel):
    revoked: bool
    provider_confirmed: bool
    detail: str


@router.post("/connectors/{connector_id}/oauth/revoke", response_model=RevokeOut)
def revoke(connector_id: str, user=Depends(current_user), db=Depends(db_dep), store=Depends(store_dep)):
    try:
        connector = conn.get_connector_for_caller(db, str(user["_id"]), connector_id, "admin")
    except conn.ConnectorNotFound:
        _err(404, "not_found", "Connector not found.")
    provider = connector.get("provider")
    if not _is_connected(provider):
        _err(400, "provider_not_configured", f"no revocation adapter registered for provider {provider!r}")

    access_doc = db.connector_credentials.find_one({"connector_id": connector["_id"], "credential_type": "oauth2_access_token"})
    access_token_plaintext = ""
    if access_doc is not None:
        from .. import credentials as creds
        try:
            access_token_plaintext = creds.decrypt_credential_for_internal_use(db, store, connector, "oauth2_access_token").decode("utf-8")
        except Exception:
            access_token_plaintext = ""
    provider_confirmed = found.revoke_credential(db, provider, connector["_id"], access_token_plaintext)
    return RevokeOut(revoked=True, provider_confirmed=bool(provider_confirmed),
                      detail="local credential state is revoked and unusable regardless of provider-side confirmation")
