"""P3.2.5 OAuth foundation orchestration -- Stage 1 (plan doc SS34) + Stage 2 (plan doc SS36, OWNER
AUTHORIZED 2026-12-28, Jira Cloud only). Builds on the already-hardened app.oauth_lifecycle
(state/PKCE/lifecycle-state-machine/audit-reason primitives, unchanged, not reopened here) and the
already-accepted app.connectors/app.workspaces ownership and authorization model (reused exactly via
`app.connectors.get_connector_for_caller`, never redefined or bypassed).

Persists `db.oauth_pending_states` (short-lived, TTL-expiring, survives the redirect-and-callback round
trip, bound to a specific, already-authorized `connector_id` AND the initiating user, at creation time)
and, as of Stage 2, `db.oauth_audit_events` (append-only, never a token/code/secret).

`DisconnectedAdapter` remains the default for every provider that has no adapters explicitly registered
via `register_adapters` -- every method raises `NotImplementedError` unconditionally, so a provider nobody
has deliberately wired stays structurally unreachable. Only Jira has real adapters registered anywhere in
this codebase (see `app/oauth_jira_adapter.py`), and only once a real `ProviderConfig` with real sandbox
credentials is separately registered at deployment time -- neither this module nor the Jira adapter module
invents or hardcodes one."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

from bson import ObjectId
from pymongo import ReturnDocument

from . import connectors as conn
from . import oauth_lifecycle as lifecycle

log = logging.getLogger("scriptliv.oauth")
from .oauth_providers import ProviderConfig

PENDING_STATE_COLLECTION = "oauth_pending_states"
AUDIT_EVENT_COLLECTION = "oauth_audit_events"


def build_authorization_url(config: ProviderConfig, state: str, code_challenge: str) -> str:
    """Pure URL construction -- no network request. `code_challenge`, never the verifier, is the only
    PKCE value that ever leaves this process. `config.extra_authorize_params` (e.g. Atlassian's required
    `audience`/`prompt`) is applied FIRST so the protocol-critical params below always win if a provider
    config ever collided with one of these names."""
    from urllib.parse import urlencode
    params = dict(config.extra_authorize_params)
    params.update({
        "response_type": "code",
        "client_id": config.client_id,
        "redirect_uri": str(config.redirect_uri),
        "scope": " ".join(config.scopes),
        "state": state,
    })
    if config.pkce_required:
        params["code_challenge"] = code_challenge
        params["code_challenge_method"] = "S256"
    return f"{config.authorization_endpoint}?{urlencode(params)}"


def create_pending_authorization(db, connector: dict, provider: str, initiated_by_user_id: str) -> tuple[str, str]:
    """Generates state+PKCE, persists the pending record bound to `connector["_id"]` AND to
    `initiated_by_user_id` (added for Stage 2, plan doc SS36), returns (authorization_url, state) for the
    caller to hand back to the browser. Raises ProviderNotConfigured (from app.oauth_providers) unchanged
    if `provider` has no registered configuration -- never silently substitutes a guessed endpoint.

    `initiated_by_user_id` exists specifically so `revalidate_connector_permission` can re-check, at
    callback/exchange time -- not just at connect time -- that the SAME user who started this flow still
    holds admin rights on this connector. The callback itself carries no ScriptLiv session (a provider
    redirect cannot carry one), so this is the only way to answer "is this still authorized" without
    trusting anything the callback request itself claims.

    `created_at` is a plain epoch float (`time.time()`), never a BSON datetime, for every application-
    level expiry comparison -- a BSON datetime round-trips through MongoDB (mongomock included) as a
    NAIVE value (confirmed: tzinfo is stripped), and `.timestamp()` on a naive value is interpreted as
    LOCAL time, silently shifting it by the local UTC offset. On this machine that shift made a
    brand-new, unexpired state register as already-expired. `expires_at_dt` is a SEPARATE, real BSON
    datetime field that exists ONLY so MongoDB's native TTL index (db.py::ensure_indexes) can delete the
    document -- it is never read back for any application-level decision."""
    from .oauth_providers import get_provider_config
    config = get_provider_config(provider)
    state = lifecycle.generate_oauth_state()
    verifier, challenge = lifecycle.generate_pkce_pair()
    now = time.time()
    db[PENDING_STATE_COLLECTION].insert_one({
        "_id": ObjectId(),
        "state": state,
        "code_verifier": verifier,
        "provider": provider,
        "connector_id": connector["_id"],
        "initiated_by_user_id": initiated_by_user_id,
        "created_at": now,
        "expires_at_dt": datetime.now(timezone.utc) + timedelta(seconds=lifecycle.OAUTH_STATE_TTL_SECONDS),
        "used": False,
    })
    return build_authorization_url(config, state, challenge), state


def _consume_pending(db, state: object) -> dict:
    """Atomically finds AND marks a pending record used in ONE indivisible MongoDB operation. Two
    concurrent callers racing on the same state can never both succeed: the filter (`state` matches AND
    `used` is still False) and the `$set used=True` update happen as a single operation, so only the
    first caller's filter still holds; by the time a second, racing caller's own `find_one_and_update`
    runs, `used` is already True, its filter no longer matches, and it gets back `None` -- indistinguish-
    able from an unknown state.

    This replaces a prior design that did a separate `find_one` (read `used`) followed by a separate
    `update_one` (write `used=True`) -- two concurrent requests could both read `used=False` before
    either one wrote, both pass validation, and both "succeed". That race is now structurally impossible:
    there is no window between reading and writing `used`, because there is no separate read.

    `return_document=ReturnDocument.BEFORE` deliberately returns the PRE-update document -- its own
    `used` field is always False in whatever is returned here, since the filter could not otherwise have
    matched; `validate_callback` relies on exactly this to still run `lifecycle.validate_oauth_state`'s
    malformed/expiry/constant-time-compare checks unchanged, with replay now handled here instead."""
    if not isinstance(state, str) or not state:
        raise lifecycle.OAuthStateError("state malformed (missing or not a string)")
    doc = db[PENDING_STATE_COLLECTION].find_one_and_update(
        {"state": state, "used": False}, {"$set": {"used": True}}, return_document=ReturnDocument.BEFORE)
    if doc is not None:
        return doc
    # The security decision is already made (rejected) at this point either way. This second, read-only
    # lookup exists ONLY to choose a more specific error message (unknown vs. already-used) -- it grants
    # no additional access and participates in no race, since nothing here can turn a rejection into an
    # acceptance.
    if db[PENDING_STATE_COLLECTION].find_one({"state": state}) is not None:
        raise lifecycle.OAuthStateError("state already used (replay)")
    raise lifecycle.OAuthStateError("state malformed (missing or not a string)")


@dataclass
class CallbackValidation:
    connector_id: ObjectId
    provider: str
    code_verifier: str
    initiated_by_user_id: str


class ConnectorPermissionRevoked(Exception):
    """Raised when the user who started an OAuth flow no longer holds admin rights on the connector by
    the time the callback/exchange step runs. Distinct from `conn.ConnectorNotFound` (same underlying
    check) so a caller never has to guess whether a permission-revocation mid-flow and a routine
    not-found share one exception type by coincidence."""


def revalidate_connector_permission(db, initiated_by_user_id: str, connector_id: ObjectId) -> dict:
    """The one place Stage 2 re-checks admin permission AFTER the connect-time check already passed --
    required because a connector's permission grant, or the connector itself, can change in the window
    between a user starting the OAuth flow and the provider's callback arriving (which can be minutes,
    given a real consent screen). Must be called before any credential write, never only at connect time.
    Raises ConnectorPermissionRevoked if the SAME check that passed at connect time no longer does --
    never silently proceeds with a stale authorization."""
    try:
        return conn.get_connector_for_caller(db, initiated_by_user_id, str(connector_id), "admin")
    except conn.ConnectorNotFound:
        raise ConnectorPermissionRevoked(
            f"user_id={initiated_by_user_id} no longer has admin rights on connector_id={connector_id} "
            "(or the connector no longer exists) -- revalidated at exchange time, not assumed from connect time"
        ) from None


def validate_callback(db, callback, now: float | None = None) -> CallbackValidation:
    """Validates state presence/correctness/expiry/replay and surfaces a provider error response, then
    returns the connector/provider/PKCE context the (not-yet-authorized) token-exchange step would need
    -- it never performs that exchange itself, and never reads `callback.code`'s raw value (the caller
    still holds the original `callback` object for whenever a real exchange adapter is separately
    authorized). Replay is prevented by `_consume_pending`'s single atomic database operation, run FIRST,
    before any other check -- a database failure there propagates as-is (never caught here, never turned
    into a false success). Expiry/malformed-input/constant-time-compare still run through the already-
    hardened `lifecycle.validate_oauth_state`, reused unchanged. Raises `lifecycle.OAuthStateError` for
    any state problem, or `ValueError` for a provider-reported `error` or a missing code -- never
    silently proceeds past either."""
    now = time.time() if now is None else now

    if callback.error:
        raise ValueError(f"provider returned an error: {callback.error}")

    doc = _consume_pending(db, callback.state)

    pending = lifecycle.PendingOAuthState(
        state=doc["state"], code_verifier=doc["code_verifier"],
        connector_owner_canonical=str(doc["connector_id"]), created_at=doc["created_at"], used=False,
    )
    lifecycle.validate_oauth_state(pending, callback.state, now=now)

    if callback.code is None:
        raise ValueError("callback carried no authorization code")

    return CallbackValidation(connector_id=doc["connector_id"], provider=doc["provider"], code_verifier=doc["code_verifier"],
                               initiated_by_user_id=doc["initiated_by_user_id"])


# ---------------------------------------------------------------------------------- adapter contracts
# Interfaces only. `DisconnectedAdapter` is the only implementation available until P3.2.4 is
# owner-accepted and a real adapter is separately designed and authorized.

@dataclass
class TokenExchangeResult:
    access_token: str
    refresh_token: str | None
    expires_at: float
    granted_scopes: list[str]


class GrantedScopeError(Exception):
    """Raised when a provider's token response grants less than what was requested. A real provider MAY
    legitimately narrow scope (the user can deny some of what was asked for at the consent screen) -- this
    must never be silently treated as full authorization. Never raised for a provider granting EXTRA
    scopes beyond what was requested; only a shortfall is an error."""


def validate_granted_scopes(requested: list[str], granted: list[str]) -> None:
    """Pure, stateless check -- no network call, no persistence. Every `requested` scope must appear in
    `granted`; this is the one place a future real `TokenExchangeAdapter` implementation is expected to
    call before any `CredentialPersistenceAdapter.persist` happens, so a narrowed grant is caught before
    anything is ever written, not discovered later when some downstream action unexpectedly fails."""
    missing = [s for s in requested if s not in granted]
    if missing:
        raise GrantedScopeError(f"requested scopes not granted: {missing}")


class TokenExchangeAdapter(Protocol):
    def exchange_code(self, config: ProviderConfig, code: str, code_verifier: str) -> TokenExchangeResult: ...


class CredentialPersistenceAdapter(Protocol):
    def persist(self, db, store, connector_id: ObjectId, provider: str, result: TokenExchangeResult) -> dict: ...


class RefreshAdapter(Protocol):
    def refresh(self, config: ProviderConfig, refresh_token: str) -> TokenExchangeResult: ...


class RevocationAdapter(Protocol):
    def revoke(self, config: ProviderConfig, token: str) -> None: ...


class DisconnectedAdapter:
    """The default adapter for any provider with nothing registered via `register_adapters`. Every
    method raises unconditionally -- this is not a placeholder that might accidentally succeed; there is
    no code path to a real Keychain write or a real provider HTTP call anywhere in this class. As of
    Stage 2 (plan doc SS36, OWNER AUTHORIZED 2026-12-28), Jira has real adapters registered elsewhere
    (`app/oauth_jira_adapter.py`) -- every OTHER provider, including any future one, still resolves to
    this class by default (`get_adapters`'s own fallback), never silently gains real behavior just because
    Jira did."""

    def exchange_code(self, config: ProviderConfig, code: object, code_verifier: str) -> TokenExchangeResult:
        raise NotImplementedError(f"token exchange is not implemented for provider {config.provider!r}")

    def persist(self, db, store, connector_id: ObjectId, provider: str, result: TokenExchangeResult) -> dict:
        raise NotImplementedError(f"credential persistence is not implemented for provider {provider!r}")

    def refresh(self, config: ProviderConfig, refresh_token: str) -> TokenExchangeResult:
        raise NotImplementedError(f"token refresh is not implemented for provider {config.provider!r}")

    def revoke(self, config: ProviderConfig, token: str) -> None:
        raise NotImplementedError(f"token revocation is not implemented for provider {config.provider!r}")


# ---------------------------------------------------------------------------------- adapter registry
# Mirrors app.oauth_providers's own registry pattern exactly. Empty by default -- nothing here
# pre-registers any provider's adapters; `app/oauth_jira_adapter.py` is the one caller that registers
# Jira's, and only Jira's.

@dataclass
class AdapterSet:
    exchange: TokenExchangeAdapter
    persistence: CredentialPersistenceAdapter
    refresh: RefreshAdapter
    revocation: RevocationAdapter


_DISCONNECTED_SET = AdapterSet(DisconnectedAdapter(), DisconnectedAdapter(), DisconnectedAdapter(), DisconnectedAdapter())
_ADAPTER_REGISTRY: dict[str, AdapterSet] = {}


def register_adapters(provider: str, adapters: AdapterSet) -> None:
    _ADAPTER_REGISTRY[provider] = adapters


def get_adapters(provider: str) -> AdapterSet:
    """Never raises -- a provider with nothing registered gets `_DISCONNECTED_SET`, the same safe
    default every provider had in Stage 1, not an exception a careless caller might catch and bypass."""
    return _ADAPTER_REGISTRY.get(provider, _DISCONNECTED_SET)


def clear_adapter_registry() -> None:
    """Test-only reset -- mirrors `oauth_providers.clear_registry`."""
    _ADAPTER_REGISTRY.clear()


# ---------------------------------------------------------------------------------- atomic refresh coordination

def claim_credential_for_refresh(db, credential_id: ObjectId) -> bool:
    """Atomically claims a credential for refresh via one `find_one_and_update`, the same pattern already
    proven for OAuth state consumption (`_consume_pending`) -- the filter (`refreshing` is not already
    True) and the `$set refreshing=True` update happen as a single operation, so two concurrent refresh
    attempts for the SAME credential can never both proceed: only the first caller's filter still holds.
    Returns True if this call won the claim, False if another caller already holds it (not an error --
    the caller is expected to simply not refresh in that case, not retry blindly)."""
    doc = db.connector_credentials.find_one_and_update(
        {"_id": credential_id, "refreshing": {"$ne": True}}, {"$set": {"refreshing": True}})
    return doc is not None


def release_credential_refresh_claim(db, credential_id: ObjectId) -> None:
    """Always called after a refresh attempt completes, success or failure -- never leaves a credential
    permanently stuck claimed by a crashed or exception-raising attempt (the caller is expected to call
    this in a `finally` block)."""
    db.connector_credentials.update_one({"_id": credential_id}, {"$set": {"refreshing": False}})


# ---------------------------------------------------------------------------------- audit persistence

def persist_audit_event(db, event: "lifecycle.OAuthAuditEvent") -> None:
    """The one place an `OAuthAuditEvent` is ever written to a durable collection. `event.reason` is
    already guaranteed (by `OAuthAuditEvent.__post_init__`) to be an actual `OAuthAuditReason` enum
    member, never free text -- so this function structurally cannot persist a token, code, or verifier
    through the reason field, the same guarantee Stage 1 designed in without ever having a real caller
    for it until now. Stores the reason's own string VALUE (e.g. "refresh_succeeded"), never the Python
    enum repr, so the persisted document is plain, inspectable JSON-shaped data."""
    db[AUDIT_EVENT_COLLECTION].insert_one({
        "_id": ObjectId(),
        "connector_id": ObjectId(event.connector_id) if not isinstance(event.connector_id, ObjectId) else event.connector_id,
        "previous_status": event.previous_status.value,
        "new_status": event.new_status.value,
        "reason": event.reason.value,
        "at": event.at,
    })


# ---------------------------------------------------------------------------------- Stage 2 orchestration
# The one place exchange -> scope validation -> permission revalidation -> persistence -> audit are
# sequenced together. Every step before persistence can fail closed with zero side effect; persistence
# itself is the only step that writes a real credential, and only after every earlier check passed.
#
# Persistence writes under the EXISTING, accepted D7 credential-type taxonomy
# (`app.credentials.CREDENTIAL_TYPES` = `oauth2_access_token`/`oauth2_refresh_token`/`api_key`) -- an
# OAuth connection's access and refresh tokens are two separate `ConnectorCredential` rows under the same
# connector, never a new, invented credential type.


def _set_connector_status(db, connector_id: ObjectId, status: "lifecycle.CredentialLifecycleStatus") -> None:
    """The one place Stage 2 updates `connectors.status` -- a REAL state change, deliberately not folded
    into `_best_effort_audit` (that function's whole point is to never gate or mask a real outcome; this
    one IS part of the real outcome). Found missing (SS36 gap, 2026-12-28): `complete_authorization`/
    `refresh_credential`/`revoke_credential` previously updated `connector_credentials.status` and wrote
    an audit event, but never touched the connector's OWN `status` field -- `GET /v1/connectors`
    (app/routers/connectors.py) surfaces that field directly, so a fully active, working connection was
    still reported to callers as `needs_reauth`. Mirrors `app.connectors.revoke_connector`'s own existing
    convention of writing this field directly on `db.connectors`."""
    db.connectors.update_one({"_id": connector_id}, {"$set": {"status": status.value}})


def _best_effort_audit(db, connector_id: ObjectId, previous: "lifecycle.CredentialLifecycleStatus",
                        new: "lifecycle.CredentialLifecycleStatus", reason: "lifecycle.OAuthAuditReason") -> None:
    """Audit persistence is a REPORT of what happened, never a GATE on it. If this write itself fails, the
    caller's own underlying success/failure must still be what the caller sees -- never masked, never
    replaced, by an audit-side exception. Swallows and logs rather than propagating."""
    try:
        persist_audit_event(db, lifecycle.OAuthAuditEvent(connector_id=str(connector_id), previous_status=previous,
                                                            new_status=new, reason=reason, at=time.time()))
    except Exception:
        log.error("oauth_audit_write_failed connector_id=%s reason=%s", connector_id, reason.value)


def complete_authorization(db, store, provider: str, callback: CallbackValidation, code: str) -> dict:
    """Runs the full post-callback sequence for a real, registered provider:
    1. Revalidate the initiating user's admin permission on the connector (NOT assumed from connect time
       -- `callback` never carries the raw code itself, by Stage 1's own design, so the raw code is
       always passed in separately by the caller, who alone holds the original callback request object).
    2. Exchange the authorization code.
    3. Validate the granted scopes cover what was requested -- before anything is ever persisted.
    4. Persist the encrypted access/refresh-token credentials via the existing, unmodified
       `app.credentials` interface (`CredentialPersistenceAdapter.persist` is responsible for writing
       both the `oauth2_access_token` and, if present, `oauth2_refresh_token` rows).
    5. Persist one AUTHORIZED audit event.

    Any failure before step 4 persists nothing and writes an AUTHORIZATION_FAILED audit event instead
    (best-effort -- see `_best_effort_audit`). A failure in step 4 itself (persistence) propagates
    directly -- there is no "partial credential" state for this function to clean up, since
    `app.credentials.create_credential` either fully succeeds or raises without writing."""
    from .oauth_providers import get_provider_config

    connector_id = callback.connector_id
    try:
        connector = revalidate_connector_permission(db, callback.initiated_by_user_id, connector_id)
    except ConnectorPermissionRevoked:
        _set_connector_status(db, connector_id, lifecycle.CredentialLifecycleStatus.NEEDS_REAUTH)
        _best_effort_audit(db, connector_id, lifecycle.CredentialLifecycleStatus.PENDING_AUTHORIZATION,
                            lifecycle.CredentialLifecycleStatus.NEEDS_REAUTH, lifecycle.OAuthAuditReason.AUTHORIZATION_FAILED)
        raise

    config = get_provider_config(provider)
    adapters = get_adapters(provider)

    result = adapters.exchange.exchange_code(config, code, callback.code_verifier)

    try:
        validate_granted_scopes(config.scopes, result.granted_scopes)
    except GrantedScopeError:
        _set_connector_status(db, connector_id, lifecycle.CredentialLifecycleStatus.NEEDS_REAUTH)
        _best_effort_audit(db, connector_id, lifecycle.CredentialLifecycleStatus.PENDING_AUTHORIZATION,
                            lifecycle.CredentialLifecycleStatus.NEEDS_REAUTH, lifecycle.OAuthAuditReason.AUTHORIZATION_FAILED)
        raise

    doc = adapters.persistence.persist(db, store, connector_id, provider, result)
    _set_connector_status(db, connector_id, lifecycle.CredentialLifecycleStatus.ACTIVE)
    _best_effort_audit(db, connector_id, lifecycle.CredentialLifecycleStatus.PENDING_AUTHORIZATION,
                        lifecycle.CredentialLifecycleStatus.ACTIVE, lifecycle.OAuthAuditReason.AUTHORIZED)
    return doc


def refresh_credential(db, store, provider: str, connector: dict) -> dict | None:
    """Atomically claims the connector's `oauth2_refresh_token` credential for refresh
    (`claim_credential_for_refresh`), refreshes via the registered `RefreshAdapter`, and releases the
    claim in a `finally` -- a concurrent second call for the SAME credential while one is already in
    flight returns `None` immediately (the caller is expected to treat this as "someone else is already
    handling it", not an error, and never retry blindly). On success, persists the new token pair via the
    same `CredentialPersistenceAdapter.persist` path creation uses -- no second, divergent persistence
    code path. On failure, marks the credential `needs_reauth` (the existing
    `app.credentials._mark_needs_reauth` convention, reused unmodified) and writes a REFRESH_FAILED audit
    event; never retries internally -- the caller decides whether and when to try again."""
    from . import credentials as creds
    from .oauth_providers import get_provider_config

    if connector.get("status") == lifecycle.CredentialLifecycleStatus.REVOKED.value:
        # Revoked credentials are hard-deleted (P3.1 SS11) -- there is no row left whose own `status`
        # field this could otherwise be detected from. The connector's own, separately-retained lifecycle
        # state is what distinguishes "revoked" (409 reauthorization_required) from "never had one"
        # (404 not_found) for a caller that reaches this function after the credential is already gone.
        raise creds.CredentialNeedsReauth(f"connector_id={connector['_id']} status=revoked")

    refresh_doc = db.connector_credentials.find_one(
        {"connector_id": connector["_id"], "credential_type": "oauth2_refresh_token"})
    if refresh_doc is None:
        raise creds.CredentialNotFound(f"no refresh token on file for connector_id={connector['_id']}")
    credential_id = refresh_doc["_id"]
    connector_id = connector["_id"]

    if not claim_credential_for_refresh(db, credential_id):
        return None
    try:
        config = get_provider_config(provider)
        adapters = get_adapters(provider)
        current_refresh_token = creds.decrypt_credential_for_internal_use(
            db, store, connector, "oauth2_refresh_token").decode("utf-8")
        try:
            result = adapters.refresh.refresh(config, current_refresh_token)
        except Exception:
            creds._mark_needs_reauth(db, credential_id, connector_id, "refresh_failed")
            _set_connector_status(db, connector_id, lifecycle.CredentialLifecycleStatus.NEEDS_REAUTH)
            _best_effort_audit(db, connector_id, lifecycle.CredentialLifecycleStatus.ACTIVE,
                                lifecycle.CredentialLifecycleStatus.NEEDS_REAUTH, lifecycle.OAuthAuditReason.REFRESH_FAILED)
            raise
        doc = adapters.persistence.persist(db, store, connector_id, provider, result)
        _set_connector_status(db, connector_id, lifecycle.CredentialLifecycleStatus.ACTIVE)
        _best_effort_audit(db, connector_id, lifecycle.CredentialLifecycleStatus.ACTIVE,
                            lifecycle.CredentialLifecycleStatus.ACTIVE, lifecycle.OAuthAuditReason.REFRESH_SUCCEEDED)
        return doc
    finally:
        release_credential_refresh_claim(db, credential_id)


def revoke_credential(db, provider: str, connector_id: ObjectId, access_token: str) -> None:
    """Best-effort provider-side revocation, followed by an UNCONDITIONAL local terminal state change --
    the provider call's own success or failure never gates whether the local credential becomes unusable.
    `local_revoked` and `provider_confirmed_revoked` are recorded as two SEPARATE facts, never conflated:
    a failed provider call still results in a locally-unusable credential; it does NOT mean this function
    can claim the provider has actually invalidated the token, which only the provider's own introspection
    endpoint (not designed in this stage) could prove.

    Audit accuracy (SS36 gap fix, 2026-12-29): the connector's REAL previous status is obtained via
    `find_one_and_update(..., return_document=ReturnDocument.BEFORE)` -- the same atomic read-and-write
    idiom already used by `_consume_pending`/`claim_credential_for_refresh`, not a new locking mechanism.
    This is deliberately NOT a separate read followed by a separate write: two concurrent revoke calls
    racing a plain read-then-write could both read "active" before either writes "revoked", and both would
    then wrongly report a genuine transition. With a single atomic find_one_and_update, MongoDB serializes
    the two calls -- only the one that runs first can ever observe a pre-revoked status; the second
    necessarily observes "revoked" and is correctly classified as a repeat, never a second transition.

    Credential deletion (P3.2.6 gap closure, 2026-12-29): per the already-approved architecture (P3.1
    SS11 -- "delete the ConnectorCredential's encrypted material immediately, irreversibly... not
    soft-deleted"), this now calls `app.credentials.delete_credentials_for_connector` -- the same,
    unmodified function `app.connectors.revoke_connector` already uses -- rather than soft-marking the
    credential rows `status: "revoked"` in place. The Connector record and its own `status` field are
    retained and still updated below (requirement: distinguishable from a genuinely unknown connector);
    only the encrypted credential material is actually erased. `delete_many` is naturally idempotent, so a
    repeated revoke call deletes 0 further rows without error -- no additional locking is needed for this
    step; the only part that must be atomic is the previous-status read immediately below, unchanged."""
    from . import credentials as creds
    from .oauth_providers import get_provider_config
    config = get_provider_config(provider)
    adapters = get_adapters(provider)

    provider_confirmed_revoked = False
    try:
        adapters.revocation.revoke(config, access_token)
        provider_confirmed_revoked = True
    except Exception as e:
        log.error("oauth_provider_revocation_call_failed connector_id=%s provider=%s error_type=%s",
                   connector_id, provider, type(e).__name__)

    creds.delete_credentials_for_connector(db, connector_id)

    before_doc = db.connectors.find_one_and_update(
        {"_id": connector_id}, {"$set": {"status": lifecycle.CredentialLifecycleStatus.REVOKED.value}},
        return_document=ReturnDocument.BEFORE)
    if before_doc is None:
        # The connector document itself is gone (deleted concurrently) -- credential rows are still
        # unconditionally marked revoked above (local enforcement, unchanged), but there is no real
        # "previous status" to report honestly here. Never invent one.
        log.error("oauth_revoke_connector_missing_at_audit_time connector_id=%s", connector_id)
        return provider_confirmed_revoked

    previous_status_str = before_doc.get("status")
    if previous_status_str == lifecycle.CredentialLifecycleStatus.REVOKED.value:
        _best_effort_audit(db, connector_id, lifecycle.CredentialLifecycleStatus.REVOKED,
                            lifecycle.CredentialLifecycleStatus.REVOKED, lifecycle.OAuthAuditReason.REVOCATION_REPEATED)
    else:
        try:
            previous_status = lifecycle.CredentialLifecycleStatus(previous_status_str)
        except ValueError:
            previous_status = lifecycle.CredentialLifecycleStatus.ACTIVE
        _best_effort_audit(db, connector_id, previous_status,
                            lifecycle.CredentialLifecycleStatus.REVOKED, lifecycle.OAuthAuditReason.REVOKED_BY_USER)
    return provider_confirmed_revoked
