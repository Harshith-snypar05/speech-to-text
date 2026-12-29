"""P3.2.5 OAuth foundation -- design and isolated-test preparation ONLY (plan doc SS32/SS13, hardened per
the SS33 prototype security review).

This module is intentionally NOT wired into app/main.py's router list and defines no FastAPI route. It
exists so P3.2.5's decoupled pieces (state/PKCE generation and validation, the token lifecycle state
machine, audit-event shape, refresh-due logic, and the connect/callback/revoke request/response contracts)
can be designed and unit-tested now, while P3.2.5 implementation itself remains NOT AUTHORIZED. Nothing
here persists a real token, calls a real provider, or touches Keychain/MongoDB -- it is pure, mockable
logic, same discipline as every P3.2.4 test already follows.

Builds on P3.2.4 only by reference (`app.credentials`'s own `create_credential`/`decrypt_credential_for_
internal_use` signatures) -- it does not import or modify that module.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass, field
from enum import Enum

from pydantic import BaseModel, SecretStr

OAUTH_STATE_TTL_SECONDS = 600   # bounded, short-lived -- a state value is single-use and expires quickly


def generate_oauth_state() -> str:
    return secrets.token_urlsafe(32)


def pkce_challenge_from_verifier(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def generate_pkce_pair() -> tuple[str, str]:
    """Returns (code_verifier, code_challenge) per RFC 7636 S256. The challenge is always derived via
    `pkce_challenge_from_verifier` -- one digest-and-encode implementation, not two."""
    verifier = secrets.token_urlsafe(64)
    return verifier, pkce_challenge_from_verifier(verifier)


@dataclass
class PendingOAuthState:
    """One pending connect attempt. `used` makes replay structurally impossible -- validation flips it
    exactly once, on the first successful check, never again."""
    state: str
    code_verifier: str
    connector_owner_canonical: str
    created_at: float
    used: bool = False

    def expires_at(self) -> float:
        return self.created_at + OAUTH_STATE_TTL_SECONDS


class OAuthStateError(Exception):
    """Raised for a forged, expired, replayed, malformed, or otherwise invalid `state` -- the caller
    always rejects the callback through this ONE exception type; it never guesses at which failure reason
    to treat as more lenient than another, and never leaks a raw TypeError/ValueError from a malformed
    input instead."""


def validate_oauth_state(pending: PendingOAuthState, received_state: object, now: float) -> None:
    """Raises OAuthStateError on any mismatch, expiry, replay, or malformed input -- never a raw
    TypeError/ValueError, even for None or a non-string value, since a real callback's query parameters
    are attacker-controlled and must never reach `secrets.compare_digest` un-type-checked.

    Expiry is inclusive of the exact boundary: `now == pending.expires_at()` is already expired, not the
    last valid instant -- a state is only ever valid strictly before its TTL elapses.

    Constant-time comparison for a well-formed received value -- a forged state must not be
    distinguishable by timing from a near-miss."""
    if pending.used:
        raise OAuthStateError("state already used (replay)")
    if now >= pending.expires_at():
        raise OAuthStateError("state expired")
    if not isinstance(received_state, str) or not received_state:
        raise OAuthStateError("state malformed (missing or not a string)")
    if not secrets.compare_digest(pending.state, received_state):
        raise OAuthStateError("state mismatch")
    pending.used = True


class CredentialLifecycleStatus(str, Enum):
    """Mirrors app.credentials's own status strings (`active`/`needs_reauth`) plus the two states that
    exist only before a credential row can be created at all."""
    PENDING_AUTHORIZATION = "pending_authorization"
    ACTIVE = "active"
    NEEDS_REAUTH = "needs_reauth"
    REVOKED = "revoked"


# Deliberately no PENDING_AUTHORIZATION -> REVOKED entry: cancelling mid-flow abandons the pending attempt
# before any credential row is ever persisted -- there is nothing to revoke yet. See
# `test_cancelled_authorization_requires_no_lifecycle_transition` for the documented, tested behavior this
# comment describes; a caller handling a user-cancelled connect flow simply discards the PendingOAuthState
# and never calls `transition()` at all.
#
# Deliberately no self-transitions (e.g. ACTIVE -> ACTIVE): a successful refresh that leaves status
# unchanged is NOT represented as a transition at all -- see `record_refresh_succeeded`, which builds its
# audit event directly, bypassing this graph entirely. The graph itself is never weakened to allow
# arbitrary no-op transitions.
_LEGAL_TRANSITIONS: dict[CredentialLifecycleStatus, set[CredentialLifecycleStatus]] = {
    CredentialLifecycleStatus.PENDING_AUTHORIZATION: {CredentialLifecycleStatus.ACTIVE, CredentialLifecycleStatus.NEEDS_REAUTH},
    CredentialLifecycleStatus.ACTIVE: {CredentialLifecycleStatus.NEEDS_REAUTH, CredentialLifecycleStatus.REVOKED},
    CredentialLifecycleStatus.NEEDS_REAUTH: {CredentialLifecycleStatus.ACTIVE, CredentialLifecycleStatus.REVOKED},
    CredentialLifecycleStatus.REVOKED: set(),   # terminal -- D6-equivalent: revocation is never reversed in place
}


class IllegalLifecycleTransition(Exception):
    pass


def transition(current: CredentialLifecycleStatus, target: CredentialLifecycleStatus) -> CredentialLifecycleStatus:
    if target not in _LEGAL_TRANSITIONS[current]:
        raise IllegalLifecycleTransition(f"{current.value!r} -> {target.value!r} is not a legal transition")
    return target


class OAuthAuditReason(str, Enum):
    """The ONLY reason codes an `OAuthAuditEvent` may carry -- never arbitrary exception text or
    free-form strings, so a raw token/code/verifier can never reach a log line through this field. Each
    code maps to exactly one of the legal transitions above, plus the one self-case
    (`REFRESH_SUCCEEDED`) that bypasses the transition graph entirely."""
    AUTHORIZED = "authorized"                   # PENDING_AUTHORIZATION -> ACTIVE
    AUTHORIZATION_FAILED = "authorization_failed"   # PENDING_AUTHORIZATION -> NEEDS_REAUTH
    REAUTHORIZED = "reauthorized"                # NEEDS_REAUTH -> ACTIVE
    REFRESH_FAILED = "refresh_failed"            # ACTIVE -> NEEDS_REAUTH
    REFRESH_SUCCEEDED = "refresh_succeeded"       # ACTIVE -> ACTIVE, no transition() call
    REVOKED_BY_USER = "revoked_by_user"          # *->REVOKED: the genuine first transition into REVOKED,
                                                  # from whatever the connector's real previous status was
    REVOCATION_REPEATED = "revocation_repeated"  # REVOKED -> REVOKED, no transition() call -- added (SS36
                                                  # gap fix, 2026-12-29) because REVOKED is terminal in
                                                  # _LEGAL_TRANSITIONS (empty outgoing set): a second revoke
                                                  # call on an already-revoked connector is a repeated
                                                  # request, never a real state change, and must never be
                                                  # recorded as one


@dataclass
class OAuthAuditEvent:
    """One row per lifecycle event. `reason` is always an `OAuthAuditReason` member, never a bare
    string -- enforced in `__post_init__`, not merely by the type hint -- so this can never carry a token,
    code, or verifier regardless of what a careless caller tries to pass."""
    connector_id: str
    previous_status: CredentialLifecycleStatus
    new_status: CredentialLifecycleStatus
    reason: OAuthAuditReason
    at: float = field(default_factory=lambda: 0.0)   # caller stamps the real time; never time.time() here

    def __post_init__(self) -> None:
        if not isinstance(self.reason, OAuthAuditReason):
            raise ValueError(f"reason must be an OAuthAuditReason member, got {self.reason!r}")


def record_refresh_succeeded(connector_id: str, at: float) -> OAuthAuditEvent:
    """A successful refresh that leaves the credential ACTIVE is recorded directly, WITHOUT calling
    `transition()` -- ACTIVE -> ACTIVE is not, and must never become, a legal entry in
    `_LEGAL_TRANSITIONS`."""
    return OAuthAuditEvent(connector_id=connector_id, previous_status=CredentialLifecycleStatus.ACTIVE,
                            new_status=CredentialLifecycleStatus.ACTIVE, reason=OAuthAuditReason.REFRESH_SUCCEEDED, at=at)


def needs_refresh(expires_at: float, now: float, skew_seconds: int = 60) -> bool:
    """D5-equivalent bounded-refresh check: due if within `skew_seconds` of expiry or already expired.
    Pure predicate only -- no scheduler, no retry loop, no background task lives here."""
    return now >= (expires_at - skew_seconds)


class OAuthConnectRequest(BaseModel):
    connector_owner_canonical: str
    provider: str


class OAuthConnectResponse(BaseModel):
    redirect_url: str
    state: str


class OAuthCallbackRequest(BaseModel):
    """`code` is `SecretStr`, not `str`: the raw authorization code must never appear in a default
    repr/str/log line or a `model_dump(mode="json")` payload. Trusted internal code that actually needs
    the raw value (e.g. to perform the real token exchange in a future P3.2.5 implementation) must call
    `.code.get_secret_value()` explicitly -- that explicit call is the one place the real value is ever
    exposed, never an incidental side effect of logging or serializing the request object itself."""
    state: str
    code: SecretStr | None = None
    error: str | None = None


class OAuthCallbackResult(BaseModel):
    status: CredentialLifecycleStatus
    connector_id: str | None = None
    reason: OAuthAuditReason | None = None


class OAuthRevokeRequest(BaseModel):
    connector_id: str


class OAuthRevokeResult(BaseModel):
    status: CredentialLifecycleStatus
