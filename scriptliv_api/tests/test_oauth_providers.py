"""P3.2.5 provider configuration tests (plan doc SS34) -- pure validation, no network request, no real
provider endpoint or credential invented anywhere in this file."""
import pytest
from pydantic import ValidationError

from app import oauth_providers as providers


@pytest.fixture(autouse=True)
def _clear_registry():
    providers.clear_registry()
    yield
    providers.clear_registry()


def _config(**overrides):
    base = dict(provider="test-provider", authorization_endpoint="https://example.test/authorize",
                token_endpoint="https://example.test/token", client_id="client-123",
                redirect_uri="https://scriptliv.test/callback", scopes=["read"])
    base.update(overrides)
    return providers.ProviderConfig(**base)


def test_valid_config_round_trips():
    config = _config()
    assert config.provider == "test-provider"
    assert config.pkce_required is True


def test_config_has_an_optional_secret_typed_client_secret_field():
    """Stage 2 (plan doc SS36) added this field -- Jira Cloud OAuth 2.0 (3LO) requires client_secret for
    token exchange even when PKCE is also used. Optional/defaults to None so providers that never need
    one (none exist yet) don't have to supply a dummy value; SecretStr so it can never leak through a
    default repr/log line the way `app.oauth_lifecycle.OAuthCallbackRequest.code` was hardened in Stage 1."""
    assert "client_secret" in providers.ProviderConfig.model_fields
    config = _config()
    assert config.client_secret is None
    from pydantic import SecretStr
    config_with_secret = _config(client_secret="s3cr3t")
    assert isinstance(config_with_secret.client_secret, SecretStr)
    assert "s3cr3t" not in repr(config_with_secret)
    assert config_with_secret.client_secret.get_secret_value() == "s3cr3t"


def test_blank_provider_rejected():
    with pytest.raises(ValidationError):
        _config(provider="  ")


def test_blank_client_id_rejected():
    with pytest.raises(ValidationError):
        _config(client_id="")


def test_empty_scopes_rejected():
    with pytest.raises(ValidationError):
        _config(scopes=[])


def test_invalid_url_rejected():
    with pytest.raises(ValidationError):
        _config(authorization_endpoint="not-a-url")


def test_register_and_get_provider_config():
    providers.register_provider(_config())
    found = providers.get_provider_config("test-provider")
    assert found.client_id == "client-123"


def test_get_unregistered_provider_raises():
    with pytest.raises(providers.ProviderNotConfigured):
        providers.get_provider_config("never-registered")


def test_registry_starts_empty_no_real_provider_preregistered():
    with pytest.raises(providers.ProviderNotConfigured):
        providers.get_provider_config("jira")
    with pytest.raises(providers.ProviderNotConfigured):
        providers.get_provider_config("google")
