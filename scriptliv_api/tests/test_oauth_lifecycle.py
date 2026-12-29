"""P3.2.5 design/test-prep only (plan doc SS32/SS33) -- pure, mockable unit tests. No real provider, no
real Keychain, no real MongoDB; nothing here exercises a live HTTP route since app.oauth_lifecycle defines
none. All time values are passed explicitly -- no real-time sleeps anywhere in this file."""
import hashlib
import base64

import pytest
from pydantic import ValidationError

from app import oauth_lifecycle as oauth


# ---------------------------------------------------------------- state generation/validation

def test_generate_oauth_state_is_unique_and_url_safe():
    a, b = oauth.generate_oauth_state(), oauth.generate_oauth_state()
    assert a != b
    assert all(c.isalnum() or c in "-_" for c in a)


def _pending(now, state="s", used=False):
    return oauth.PendingOAuthState(state=state, code_verifier="v", connector_owner_canonical="personal:1",
                                    created_at=now, used=used)


def test_validate_oauth_state_accepts_correct_state():
    pending = _pending(now=1000.0)
    oauth.validate_oauth_state(pending, "s", now=1001.0)
    assert pending.used is True


def test_validate_oauth_state_rejects_forged_state():
    pending = _pending(now=1000.0)
    with pytest.raises(oauth.OAuthStateError, match="mismatch"):
        oauth.validate_oauth_state(pending, "forged", now=1001.0)
    assert pending.used is False


def test_validate_oauth_state_rejects_replay():
    pending = _pending(now=1000.0, used=True)
    with pytest.raises(oauth.OAuthStateError, match="replay"):
        oauth.validate_oauth_state(pending, "s", now=1001.0)


@pytest.mark.parametrize("bad_state", [None, "", 123, 1.5, [], {}])
def test_validate_oauth_state_rejects_malformed_input_as_oauth_state_error(bad_state):
    """Never a raw TypeError/ValueError -- always the module's own OAuthStateError, even for attacker-
    controlled garbage that would otherwise reach `secrets.compare_digest` untyped."""
    pending = _pending(now=1000.0)
    with pytest.raises(oauth.OAuthStateError, match="malformed"):
        oauth.validate_oauth_state(pending, bad_state, now=1001.0)
    assert pending.used is False


# ---------------------------------------------------------------- expiry boundary (deterministic, no sleeps)

def test_validate_oauth_state_just_before_expiration_is_accepted():
    pending = _pending(now=1000.0)
    just_before = pending.expires_at() - 0.001
    oauth.validate_oauth_state(pending, "s", now=just_before)
    assert pending.used is True


def test_validate_oauth_state_exact_boundary_is_expired():
    pending = _pending(now=1000.0)
    exact_boundary = pending.expires_at()
    with pytest.raises(oauth.OAuthStateError, match="expired"):
        oauth.validate_oauth_state(pending, "s", now=exact_boundary)
    assert pending.used is False


def test_validate_oauth_state_just_after_expiration_is_rejected():
    pending = _pending(now=1000.0)
    just_after = pending.expires_at() + 0.001
    with pytest.raises(oauth.OAuthStateError, match="expired"):
        oauth.validate_oauth_state(pending, "s", now=just_after)


# ---------------------------------------------------------------- PKCE

def test_pkce_pair_challenge_matches_verifier():
    verifier, challenge = oauth.generate_pkce_pair()
    assert oauth.pkce_challenge_from_verifier(verifier) == challenge


def test_pkce_pair_is_random_each_time():
    v1, _ = oauth.generate_pkce_pair()
    v2, _ = oauth.generate_pkce_pair()
    assert v1 != v2


def test_pkce_verifier_length_within_rfc7636_bounds():
    verifier, _ = oauth.generate_pkce_pair()
    assert 43 <= len(verifier) <= 128


def test_pkce_verifier_charset_is_rfc7636_unreserved():
    verifier, _ = oauth.generate_pkce_pair()
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
    assert set(verifier) <= allowed


def test_pkce_challenge_matches_independently_computed_sha256_base64url():
    verifier, challenge = oauth.generate_pkce_pair()
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    assert challenge == expected


@pytest.mark.parametrize("bad_verifier", ["not-ascii-é", None])
def test_pkce_challenge_from_verifier_rejects_invalid_input(bad_verifier):
    """An empty string is not an error here -- length validation (43-128 chars, RFC 7636) is
    `generate_pkce_pair`'s job via `token_urlsafe`'s own byte count, not this pure digest function's.
    Non-ASCII and non-string input are the actual error cases this function itself must reject."""
    with pytest.raises((AttributeError, UnicodeEncodeError, TypeError)):
        oauth.pkce_challenge_from_verifier(bad_verifier)


# ---------------------------------------------------------------- lifecycle transitions

def test_lifecycle_legal_transitions():
    S = oauth.CredentialLifecycleStatus
    assert oauth.transition(S.PENDING_AUTHORIZATION, S.ACTIVE) == S.ACTIVE
    assert oauth.transition(S.ACTIVE, S.NEEDS_REAUTH) == S.NEEDS_REAUTH
    assert oauth.transition(S.NEEDS_REAUTH, S.ACTIVE) == S.ACTIVE
    assert oauth.transition(S.ACTIVE, S.REVOKED) == S.REVOKED


def test_lifecycle_revoked_is_terminal():
    S = oauth.CredentialLifecycleStatus
    with pytest.raises(oauth.IllegalLifecycleTransition):
        oauth.transition(S.REVOKED, S.ACTIVE)


def test_lifecycle_rejects_illegal_transition():
    S = oauth.CredentialLifecycleStatus
    with pytest.raises(oauth.IllegalLifecycleTransition):
        oauth.transition(S.PENDING_AUTHORIZATION, S.REVOKED)


def test_lifecycle_rejects_self_transition():
    """The transition graph is never weakened to allow arbitrary no-op self-transitions -- successful
    refresh-while-active goes through `record_refresh_succeeded` instead, never through `transition()`."""
    S = oauth.CredentialLifecycleStatus
    with pytest.raises(oauth.IllegalLifecycleTransition):
        oauth.transition(S.ACTIVE, S.ACTIVE)


def test_cancelled_authorization_requires_no_lifecycle_transition():
    """Documented semantics: a cancelled PENDING_AUTHORIZATION flow is simply abandoned -- no credential
    row was ever persisted, so there is nothing to revoke, and PENDING_AUTHORIZATION -> REVOKED is
    deliberately absent from the legal-transition graph."""
    S = oauth.CredentialLifecycleStatus
    with pytest.raises(oauth.IllegalLifecycleTransition):
        oauth.transition(S.PENDING_AUTHORIZATION, S.REVOKED)


# ---------------------------------------------------------------- refresh-due predicate

def test_needs_refresh_true_when_within_skew():
    assert oauth.needs_refresh(expires_at=1000.0, now=950.0, skew_seconds=60) is True


def test_needs_refresh_false_when_well_before_expiry():
    assert oauth.needs_refresh(expires_at=1000.0, now=500.0, skew_seconds=60) is False


def test_needs_refresh_true_when_already_expired():
    assert oauth.needs_refresh(expires_at=1000.0, now=1001.0) is True


# ---------------------------------------------------------------- audit events / reason codes

def test_record_refresh_succeeded_bypasses_transition_graph():
    event = oauth.record_refresh_succeeded("c1", at=1234.0)
    assert event.previous_status == oauth.CredentialLifecycleStatus.ACTIVE
    assert event.new_status == oauth.CredentialLifecycleStatus.ACTIVE
    assert event.reason == oauth.OAuthAuditReason.REFRESH_SUCCEEDED


def test_audit_event_accepts_a_valid_reason_code():
    event = oauth.OAuthAuditEvent(connector_id="c1", previous_status=oauth.CredentialLifecycleStatus.ACTIVE,
                                   new_status=oauth.CredentialLifecycleStatus.NEEDS_REAUTH,
                                   reason=oauth.OAuthAuditReason.REFRESH_FAILED)
    assert event.reason is oauth.OAuthAuditReason.REFRESH_FAILED


@pytest.mark.parametrize("bad_reason", ["refresh_failed", "some arbitrary exception text: Bearer abc123", None, 123])
def test_audit_event_rejects_free_text_or_non_enum_reason(bad_reason):
    """A raw string (even one that happens to match a valid code's VALUE) is rejected -- only an actual
    OAuthAuditReason member is accepted, so free-form text (and anything it might contain) can never
    reach an audit event."""
    with pytest.raises(ValueError):
        oauth.OAuthAuditEvent(connector_id="c1", previous_status=oauth.CredentialLifecycleStatus.ACTIVE,
                               new_status=oauth.CredentialLifecycleStatus.NEEDS_REAUTH, reason=bad_reason)


def test_audit_event_never_carries_token_material():
    event = oauth.OAuthAuditEvent(connector_id="c1", previous_status=oauth.CredentialLifecycleStatus.ACTIVE,
                                   new_status=oauth.CredentialLifecycleStatus.NEEDS_REAUTH,
                                   reason=oauth.OAuthAuditReason.REFRESH_FAILED)
    for forbidden in ("token", "code", "verifier"):
        assert forbidden not in vars(event)


# ---------------------------------------------------------------- Pydantic contracts

def test_connect_request_response_contracts_round_trip():
    req = oauth.OAuthConnectRequest(connector_owner_canonical="personal:1", provider="jira")
    resp = oauth.OAuthConnectResponse(redirect_url="https://example.test/authorize", state=oauth.generate_oauth_state())
    assert req.provider == "jira"
    assert resp.state


def test_callback_contract_carries_expected_fields_only():
    assert set(oauth.OAuthCallbackRequest.model_fields) == {"state", "code", "error"}


def test_callback_code_is_secret_str_type():
    cb = oauth.OAuthCallbackRequest(state="s", code="SENSITIVE-AUTH-CODE-XYZ")
    assert type(cb.code).__name__ == "SecretStr"


def test_callback_code_repr_does_not_expose_raw_value():
    cb = oauth.OAuthCallbackRequest(state="s", code="SENSITIVE-AUTH-CODE-XYZ")
    assert "SENSITIVE-AUTH-CODE-XYZ" not in repr(cb)
    assert "SENSITIVE-AUTH-CODE-XYZ" not in str(cb)


def test_callback_code_model_dump_json_does_not_expose_raw_value():
    cb = oauth.OAuthCallbackRequest(state="s", code="SENSITIVE-AUTH-CODE-XYZ")
    dumped = cb.model_dump(mode="json")
    assert "SENSITIVE-AUTH-CODE-XYZ" not in str(dumped)
    assert dumped["code"] == "**********"


def test_callback_code_explicit_get_secret_value_retrieves_raw_code():
    """The one, explicit, documented way trusted internal code is meant to access the raw value."""
    cb = oauth.OAuthCallbackRequest(state="s", code="SENSITIVE-AUTH-CODE-XYZ")
    assert cb.code.get_secret_value() == "SENSITIVE-AUTH-CODE-XYZ"


def test_callback_code_none_is_allowed_for_error_callbacks():
    cb = oauth.OAuthCallbackRequest(state="s", error="access_denied")
    assert cb.code is None


def test_revoke_contract_round_trip():
    req = oauth.OAuthRevokeRequest(connector_id="c1")
    resp = oauth.OAuthRevokeResult(status=oauth.CredentialLifecycleStatus.REVOKED)
    assert req.connector_id == "c1"
    assert resp.status == oauth.CredentialLifecycleStatus.REVOKED


def test_callback_result_reason_must_be_a_valid_reason_code_or_none():
    result = oauth.OAuthCallbackResult(status=oauth.CredentialLifecycleStatus.NEEDS_REAUTH,
                                        reason=oauth.OAuthAuditReason.AUTHORIZATION_FAILED)
    assert result.reason == oauth.OAuthAuditReason.AUTHORIZATION_FAILED
    with pytest.raises(ValidationError):
        oauth.OAuthCallbackResult(status=oauth.CredentialLifecycleStatus.NEEDS_REAUTH, reason="not a real code")


# ---------------------------------------------------------------- isolation / status-string compatibility

def test_module_defines_no_fastapi_router():
    assert not hasattr(oauth, "router")
    assert not hasattr(oauth, "APIRouter")


def test_status_strings_match_app_credentials_literals():
    """Compatibility with app.credentials -- both literal strings it actually writes to `doc["status"]`."""
    assert oauth.CredentialLifecycleStatus.ACTIVE.value == "active"
    assert oauth.CredentialLifecycleStatus.NEEDS_REAUTH.value == "needs_reauth"
