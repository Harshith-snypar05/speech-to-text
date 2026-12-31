"""Environment-driven settings. Secrets come from the environment only; nothing here is logged."""
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone


def _int(name, default):
    return int(os.environ.get(name, default))


def _promo_until(raw: str) -> float:
    """SCRIPTLIV_PROMO_UNLIMITED_UNTIL: an ISO date (2026-11-26, offer runs to the end of that day, UTC) or datetime.
    Empty or unreadable = no offer (0). Never raises: a typo must not stop the API from starting."""
    raw = (raw or "").strip()
    if not raw:
        return 0.0
    try:
        d = datetime.fromisoformat(raw)
    except ValueError:
        return 0.0
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
        if len(raw) <= 10:  # a bare date means "through that day"
            d = d.replace(hour=23, minute=59, second=59)
    return d.timestamp()


@dataclass
class Settings:
    mongodb_uri: str = field(default_factory=lambda: os.environ.get("MONGODB_URI", ""))
    mongodb_db: str = field(default_factory=lambda: os.environ.get("SCRIPTLIV_DB", "scriptliv_staging"))
    jwt_secret: str = field(default_factory=lambda: os.environ.get("SCRIPTLIV_JWT_SECRET", ""))
    token_ttl_seconds: int = field(default_factory=lambda: _int("SCRIPTLIV_TOKEN_TTL_SECONDS", 7 * 24 * 3600))
    # shared secret the speech relay presents on /internal/* calls
    relay_secret: str = field(default_factory=lambda: os.environ.get("SCRIPTLIV_RELAY_SECRET", ""))
    app_base_url: str = field(default_factory=lambda: os.environ.get("SCRIPTLIV_APP_URL", "http://localhost:3100"))
    # Mobile store links used by the web shared-link page when the app is not installed. Empty = hidden.
    android_store_url: str = field(default_factory=lambda: os.environ.get("SCRIPTLIV_ANDROID_STORE_URL", ""))
    ios_store_url: str = field(default_factory=lambda: os.environ.get("SCRIPTLIV_IOS_STORE_URL", ""))
    # Only for local/staging testing: return email-verification tokens in the API response instead of mailing them.
    dev_return_tokens: bool = field(default_factory=lambda: os.environ.get("SCRIPTLIV_DEV_RETURN_TOKENS") == "1")
    smtp_host: str = field(default_factory=lambda: os.environ.get("SMTP_HOST", ""))
    stripe_secret_key: str = field(default_factory=lambda: os.environ.get("STRIPE_SECRET_KEY", ""))
    stripe_webhook_secret: str = field(default_factory=lambda: os.environ.get("STRIPE_WEBHOOK_SECRET", ""))
    stripe_pro_price_id: str = field(default_factory=lambda: os.environ.get("STRIPE_PRO_PRICE_ID", ""))
    stripe_addon_price_id: str = field(default_factory=lambda: os.environ.get("STRIPE_ADDON_PRICE_ID", ""))
    # Cashfree (Orders + Subscriptions APIs). Test App ID/secret for now; CASHFREE_LIVE=1 switches the base
    # URL and should only be set once real (non-test-prefixed) keys are in place.
    cashfree_app_id: str = field(default_factory=lambda: os.environ.get("CASHFREE_TEST_APP_ID") or os.environ.get("CASHFREE_APP_ID", ""))
    cashfree_secret_key: str = field(default_factory=lambda: os.environ.get("CASHFREE_SECRET_KEY", ""))
    cashfree_live: bool = field(default_factory=lambda: os.environ.get("CASHFREE_LIVE") == "1")
    # Base id only -- payments_cashfree.py appends the GST-inclusive amount so a price change always
    # creates a fresh Cashfree plan instead of reusing one with a stale amount baked in.
    cashfree_pro_plan_id: str = field(default_factory=lambda: os.environ.get("CASHFREE_PRO_PLAN_ID", "scriptliv-pro-monthly"))
    # Payment failure policy (documented in docs/SCRIPTLIV_PLATFORM.md). All values are configurable.
    payment_max_retries: int = field(default_factory=lambda: _int("SCRIPTLIV_PAYMENT_MAX_RETRIES", 3))
    payment_retry_days: str = field(default_factory=lambda: os.environ.get("SCRIPTLIV_PAYMENT_RETRY_DAYS", "1,3,5"))
    payment_final_status: str = field(default_factory=lambda: os.environ.get("SCRIPTLIV_PAYMENT_FINAL_STATUS", "restricted"))
    payment_retry_cooldown: int = field(default_factory=lambda: _int("SCRIPTLIV_PAYMENT_RETRY_COOLDOWN", 60))
    # Email providers (shared verification logic in email_service.py; delivery in email_providers.py)
    gmail_client_id: str = field(default_factory=lambda: os.environ.get("GMAIL_CLIENT_ID", ""))
    gmail_client_secret: str = field(default_factory=lambda: os.environ.get("GMAIL_CLIENT_SECRET", ""))
    gmail_refresh_token: str = field(default_factory=lambda: os.environ.get("GMAIL_REFRESH_TOKEN", ""))
    gmail_sender: str = field(default_factory=lambda: os.environ.get("GMAIL_SENDER", ""))
    resend_api_key: str = field(default_factory=lambda: os.environ.get("RESEND_API_KEY", ""))
    resend_from: str = field(default_factory=lambda: os.environ.get("RESEND_FROM", ""))
    # recipient domains delivered through Resend (default: Microsoft consumer mail); everything else goes through Gmail
    resend_domains: str = field(default_factory=lambda: os.environ.get("EMAIL_RESEND_DOMAINS", "outlook.com,hotmail.com,live.com,msn.com"))
    # Inaugural offer: until this moment (epoch seconds, 0 = off) every account speaks without minute limits and nothing is
    # deducted. Per-session length caps still apply. Ends by itself; no payment is taken while it runs.
    promo_unlimited_until: float = field(default_factory=lambda: _promo_until(os.environ.get("SCRIPTLIV_PROMO_UNLIMITED_UNTIL", "")))
    cors_origins: list = field(default_factory=lambda: [o for o in os.environ.get("SCRIPTLIV_CORS_ORIGINS", "http://localhost:3100,http://127.0.0.1:3100").split(",") if o])
    # Meeting-intelligence generation (Phase 2). Provider is swappable (see app/llm_provider.py); only "gemini" exists
    # today. No key = intelligence endpoints return a clean "not configured" error instead of crashing.
    llm_provider: str = field(default_factory=lambda: os.environ.get("LLM_PROVIDER", "gemini"))
    gemini_api_key: str = field(default_factory=lambda: os.environ.get("GEMINI_API_KEY", ""))
    # gemini-2.0-flash was retired (confirmed via the provider's own 404 body: "no longer available to new
    # users") -- gemini-3.5-flash-lite is the replacement it names, and the one the Milestone 1 eval harness
    # ran all 13 cases against successfully (2026-12-08).
    gemini_model: str = field(default_factory=lambda: os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    # Jira Cloud OAuth 2.0 (3LO) connector (P3.2.5 Stage 2, OWNER AUTHORIZED 2026-12-28, sandbox-only).
    # Deployment-specific; this module never invents a value. All four must be set for
    # app.oauth_jira_adapter.configure_jira_from_env to activate Jira -- Jira stays on DisconnectedAdapter
    # (every oauth/connect call for it 400s with provider_not_configured) if any is missing. JIRA_SCOPES
    # is space-separated; must include "offline_access" to receive a refresh token at all (Atlassian
    # requirement, confirmed via official docs).
    jira_client_id: str = field(default_factory=lambda: os.environ.get("JIRA_CLIENT_ID", ""))
    jira_client_secret: str = field(default_factory=lambda: os.environ.get("JIRA_CLIENT_SECRET", ""))
    jira_redirect_uri: str = field(default_factory=lambda: os.environ.get("JIRA_REDIRECT_URI", ""))
    jira_scopes: str = field(default_factory=lambda: os.environ.get("JIRA_SCOPES", ""))
    # P3.3 Workstream A: no scopes env var by design -- the scope is the fixed, read-only
    # google_calendar_adapter.READONLY_SCOPE constant, never deployment-configurable.
    google_calendar_client_id: str = field(default_factory=lambda: os.environ.get("GOOGLE_CALENDAR_CLIENT_ID", ""))
    google_calendar_client_secret: str = field(default_factory=lambda: os.environ.get("GOOGLE_CALENDAR_CLIENT_SECRET", ""))
    google_calendar_redirect_uri: str = field(default_factory=lambda: os.environ.get("GOOGLE_CALENDAR_REDIRECT_URI", ""))


def get_settings() -> Settings:
    return Settings()


def promo_active(now: float | None = None, s: Settings | None = None) -> bool:
    until = (s or get_settings()).promo_unlimited_until
    return until > 0 and (now if now is not None else time.time()) < until


def production_problems(s: Settings | None = None, env: dict | None = None) -> list[str]:
    """Settings that must not reach a production deploy. Empty list = fine. Checked at startup when SCRIPTLIV_ENV=production."""
    s = s or get_settings()
    env = os.environ if env is None else env
    bad = []
    if not s.mongodb_uri:
        bad.append("MONGODB_URI is not set")
    if len(s.jwt_secret) < 32:
        bad.append("SCRIPTLIV_JWT_SECRET must be at least 32 characters")
    if len(s.relay_secret) < 16:
        bad.append("SCRIPTLIV_RELAY_SECRET must be at least 16 characters")
    if "localhost" in s.app_base_url or "127.0.0.1" in s.app_base_url or not s.app_base_url.startswith("https://"):
        bad.append("SCRIPTLIV_APP_URL must be the public https:// address of the web app")
    if not s.cors_origins or any("localhost" in o or "127.0.0.1" in o or not o.startswith("https://") for o in s.cors_origins):
        bad.append("SCRIPTLIV_CORS_ORIGINS must list only the public https:// origins")
    if s.dev_return_tokens:
        bad.append("SCRIPTLIV_DEV_RETURN_TOKENS must not be set (it returns verification tokens in API responses)")
    if str(env.get("SCRIPTLIV_ENABLE_DOCS", "")).lower() in ("1", "true", "yes"):
        bad.append("SCRIPTLIV_ENABLE_DOCS must not be set (it publishes every route, including /internal/*)")
    if s.cashfree_live and s.cashfree_app_id.upper().startswith("TEST"):
        bad.append("CASHFREE_LIVE=1 but the Cashfree App ID is a test key")
    return bad
