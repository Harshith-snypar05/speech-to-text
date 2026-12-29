"""P3.2.5 provider configuration (plan doc SS34 Stage 1; SS36 Stage 2). Pure configuration and
validation -- no network request is ever made from this module.

`client_secret` (added for Stage 2, plan doc SS36): Jira Cloud OAuth 2.0 (3LO) token-exchange and refresh
calls require it even when PKCE is also used -- PKCE is additive here, not a substitute for client
authentication, unlike a pure public-client flow. Typed `SecretStr` so it is never exposed by a default
repr/log/exception the way `app.oauth_lifecycle.OAuthCallbackRequest.code` was hardened against in Stage
1's own security review -- the same discipline, applied to the one new secret this stage introduces.
**This field is deliberately never populated by this module itself** -- it is supplied by whoever calls
`register_provider` at deployment time, expected to come from an environment variable or equivalent
secret store, never a source-code literal and never committed to the repository. It is also deliberately
kept OUT of the `ConnectorCredential` storage path entirely: the client secret is this ScriptLiv
deployment's own app-level identity with the provider, shared across every connector using that provider;
a `ConnectorCredential`'s encrypted access/refresh token is a per-connector, per-user secret. The two are
stored in structurally different places (this in-memory registry vs. the encrypted `connector_credentials`
collection) so neither can be confused for, or leak into, the other.

Ships with NO pre-registered provider. Registering a real provider (a real authorization/token endpoint,
a real client id, a real client secret) is a deployment-time configuration action, not something this
module invents or assumes -- consistent with every prior instruction in this project not to invent
provider endpoints or credentials."""
from __future__ import annotations

from pydantic import BaseModel, HttpUrl, SecretStr, field_validator


class ProviderConfig(BaseModel):
    provider: str
    authorization_endpoint: HttpUrl
    token_endpoint: HttpUrl
    client_id: str
    client_secret: SecretStr | None = None
    redirect_uri: HttpUrl
    scopes: list[str]
    pkce_required: bool = True
    revocation_endpoint: HttpUrl | None = None
    extra_authorize_params: dict[str, str] = {}
    """Provider-specific authorization-URL query parameters this generic module has no business knowing
    about (e.g. Atlassian's required `audience`/`prompt` -- confirmed via official docs, 2026-12-28
    verification). `build_authorization_url` always applies these FIRST, then overlays `response_type`,
    `client_id`, `redirect_uri`, `scope`, `state`, and the PKCE params on top, so an extra param can never
    shadow a protocol-critical one."""

    @field_validator("provider")
    @classmethod
    def _provider_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("provider identifier must not be blank")
        return v

    @field_validator("client_id")
    @classmethod
    def _client_id_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("client_id must not be blank")
        return v

    @field_validator("scopes")
    @classmethod
    def _scopes_not_empty(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("at least one scope must be requested")
        return v


class ProviderNotConfigured(Exception):
    pass


_REGISTRY: dict[str, ProviderConfig] = {}


def register_provider(config: ProviderConfig) -> None:
    """Deployment-time registration -- never called with invented values by this module itself. Last
    registration for a given `provider` id wins, same as any ordinary dict assignment; callers that care
    about immutability enforce that themselves."""
    _REGISTRY[config.provider] = config


def get_provider_config(provider: str) -> ProviderConfig:
    try:
        return _REGISTRY[provider]
    except KeyError:
        raise ProviderNotConfigured(f"no provider configuration registered for {provider!r}") from None


def clear_registry() -> None:
    """Test-only reset -- avoids one test's registered provider leaking into another's assertions."""
    _REGISTRY.clear()
