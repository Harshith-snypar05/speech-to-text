"""Milestone 1 acceptance fix (P0): the Gemini API key must never appear in a raised error's message, since
that message is what intelligence.py stores in generation.error and returns via the API. These tests use a
deliberately recognizable fake key and simulate httpx responses/exceptions directly -- no real network call."""
import httpx
import pytest

from app.config import Settings
from app.llm_provider import GeminiProvider, LLMGenerationError, get_llm_provider

FAKE_KEY = "AIzaSyFAKE-not-a-real-key-0123456789abcdef"


def _provider():
    return GeminiProvider(FAKE_KEY, "gemini-2.0-flash")


def test_api_key_travels_as_a_header_never_in_the_url(monkeypatch):
    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    _provider().generate_json("sys", "user", {})
    assert FAKE_KEY not in captured["url"]
    assert captured["headers"]["x-goog-api-key"] == FAKE_KEY


def test_auth_error_message_never_contains_the_key(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(401, request=httpx.Request("POST", url, headers=headers)))
    with pytest.raises(LLMGenerationError) as ei:
        _provider().generate_json("sys", "user", {})
    assert FAKE_KEY not in str(ei.value) and "auth_error" in str(ei.value)


def test_forbidden_is_also_an_auth_error(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(403, request=httpx.Request("POST", url, headers=headers)))
    with pytest.raises(LLMGenerationError, match="auth_error"):
        _provider().generate_json("sys", "user", {})


def test_rate_limit_message_is_safe_and_categorized(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(429, request=httpx.Request("POST", url, headers=headers)))
    with pytest.raises(LLMGenerationError) as ei:
        _provider().generate_json("sys", "user", {})
    assert FAKE_KEY not in str(ei.value) and "rate_limited" in str(ei.value)


def test_network_timeout_message_is_safe_and_categorized(monkeypatch):
    def raise_timeout(url, headers=None, json=None, timeout=None):
        raise httpx.ConnectTimeout(f"connect timeout for {url}?key={FAKE_KEY}")  # worst case: the lib's own message carries the key

    monkeypatch.setattr(httpx, "post", raise_timeout)
    with pytest.raises(LLMGenerationError) as ei:
        _provider().generate_json("sys", "user", {})
    assert FAKE_KEY not in str(ei.value) and "network_timeout" in str(ei.value)


def test_other_network_error_message_is_safe_and_categorized(monkeypatch):
    def raise_connect_error(url, headers=None, json=None, timeout=None):
        raise httpx.ConnectError(f"connection refused: {url}?key={FAKE_KEY}")

    monkeypatch.setattr(httpx, "post", raise_connect_error)
    with pytest.raises(LLMGenerationError) as ei:
        _provider().generate_json("sys", "user", {})
    assert FAKE_KEY not in str(ei.value) and "network_error" in str(ei.value)


def test_server_error_status_message_is_safe_and_categorized(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(503, request=httpx.Request("POST", url, headers=headers)))
    with pytest.raises(LLMGenerationError) as ei:
        _provider().generate_json("sys", "user", {})
    assert FAKE_KEY not in str(ei.value) and "provider_error" in str(ei.value) and "503" in str(ei.value)


def test_malformed_response_shape_message_is_safe_and_categorized(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(200, json={"unexpected": "shape"}, request=httpx.Request("POST", url, headers=headers)))
    with pytest.raises(LLMGenerationError) as ei:
        _provider().generate_json("sys", "user", {})
    assert FAKE_KEY not in str(ei.value) and "invalid_response" in str(ei.value)


def test_response_body_is_never_echoed_into_the_error_even_if_it_somehow_contained_the_key(monkeypatch):
    # Defence in depth: even if a provider's error body echoed back request details (it shouldn't), our error
    # message is built from fixed category strings only, never from the response body.
    monkeypatch.setattr(httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(401, json={"error": f"bad key {FAKE_KEY}"}, request=httpx.Request("POST", url, headers=headers)))
    with pytest.raises(LLMGenerationError) as ei:
        _provider().generate_json("sys", "user", {})
    assert FAKE_KEY not in str(ei.value)


# --- last_usage lifecycle (safety review fix): reset before every request, never stale across calls -----------
# Found during the Phase 2 evaluation-harness safety review: last_usage was only ever SET (on success), never
# RESET, so a failed call on a reused instance kept showing the previous successful call's numbers. All four
# tests below reuse the SAME provider instance across multiple generate_json calls, exactly the scenario that
# exposed the bug.

def test_successful_request_populates_last_usage(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(
        200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}], "usageMetadata": {"totalTokenCount": 10}},
        request=httpx.Request("POST", url)))
    p = _provider()
    p.generate_json("sys", "user", {})
    assert p.last_usage == {"totalTokenCount": 10}


def test_a_failed_request_after_a_success_clears_the_previous_usage(monkeypatch):
    calls = {"n": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}], "usageMetadata": {"totalTokenCount": 999}}, request=httpx.Request("POST", url))
        return httpx.Response(503, request=httpx.Request("POST", url, headers=headers))

    monkeypatch.setattr(httpx, "post", fake_post)
    p = _provider()
    p.generate_json("sys", "user", {})
    assert p.last_usage == {"totalTokenCount": 999}
    with pytest.raises(LLMGenerationError):
        p.generate_json("sys", "user", {})
    assert p.last_usage is None   # must NOT still show the first call's usage


def test_a_failure_on_the_first_request_leaves_usage_as_none(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, headers=None, json=None, timeout=None: httpx.Response(401, request=httpx.Request("POST", url, headers=headers)))
    p = _provider()
    with pytest.raises(LLMGenerationError):
        p.generate_json("sys", "user", {})
    assert p.last_usage is None


def test_a_later_successful_request_records_only_its_own_usage(monkeypatch):
    calls = {"n": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(401, request=httpx.Request("POST", url, headers=headers))
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}], "usageMetadata": {"totalTokenCount": 55}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    p = _provider()
    with pytest.raises(LLMGenerationError):
        p.generate_json("sys", "user", {})
    assert p.last_usage is None
    p.generate_json("sys", "user", {})
    assert p.last_usage == {"totalTokenCount": 55}   # only this call's usage, nothing carried over


# --- Default model configuration -----------------------------------------------------------------------------
# gemini-2.0-flash was retired for this account (confirmed via the provider's own 404 body); the default must
# point at a model that actually works, and an explicit GEMINI_MODEL must still override it.

def test_default_gemini_model_is_the_one_the_eval_harness_confirmed_working(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    assert Settings().gemini_model == "gemini-3.5-flash-lite"


def test_gemini_model_env_override_still_takes_precedence_over_the_default(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "some-other-model")
    assert Settings().gemini_model == "some-other-model"


def test_get_llm_provider_uses_the_configured_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    provider = get_llm_provider(Settings())
    assert isinstance(provider, GeminiProvider) and provider.model == "gemini-3.5-flash-lite"
