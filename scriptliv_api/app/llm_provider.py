"""Text-generation provider abstraction for Phase 2 meeting intelligence. Today there is exactly one
implementation (Gemini); Groq and NVIDIA NIM are both OpenAI-compatible REST APIs and can be added later as
siblings of GeminiProvider behind the same `generate_json` call, selected by `LLM_PROVIDER`. No SDK dependency
is added -- httpx (already a dependency) is enough for a single JSON POST.
"""
import json

import httpx

from .config import Settings, get_settings


class LLMNotConfigured(Exception):
    """No API key is set for the configured provider."""


class LLMGenerationError(Exception):
    """The provider call failed (network, non-2xx, or a response that was not the requested JSON shape)."""


class LLMProvider:
    """A provider turns (system instructions, untrusted user content, a JSON schema) into a parsed dict matching
    that schema. The schema is enforced by the provider's own structured-output mode, not by trusting the model
    to format things correctly -- callers must still validate the content (see intelligence.py) since a schema
    only constrains shape, never truthfulness."""

    def generate_json(self, system_instruction: str, user_content: str, response_schema: dict) -> dict:
        raise NotImplementedError


class GeminiProvider(LLMProvider):
    """Credential handling (owner review, Milestone 1 acceptance fixes): the API key goes in the
    `x-goog-api-key` header, never in the URL/query string -- so it structurally cannot end up in a `str(url)`
    or in an httpx exception's message, which always include the URL but never headers. Every error path below
    also builds its own fixed, category-only message (auth/rate-limit/network/malformed-response); the raw
    exception object (which could carry request/response details) is never turned into a string anywhere, by
    construction, not by best-effort scrubbing."""

    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model
        # Populated by generate_json when the provider's response includes usageMetadata; None otherwise.
        # Nothing in production reads this -- it exists only for the eval harness (run_phase2_eval.py) to
        # report real, provider-reported token usage instead of fabricating an estimate. Does not change
        # generate_json's return value/contract, so production callers are unaffected.
        self.last_usage = None

    def generate_json(self, system_instruction: str, user_content: str, response_schema: dict) -> dict:
        # Reset first, before anything that can fail -- a stale usage figure from a PREVIOUS successful call
        # on this same instance must never survive a later failed call (safety review finding: confirmed by
        # reproduction that without this reset, last_usage kept showing the first call's numbers after a
        # second, failed call).
        self.last_usage = None
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        body = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": user_content}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseSchema": response_schema},
        }
        try:
            r = httpx.post(url, headers=headers, json=body, timeout=30.0)
        except httpx.TimeoutException:
            raise LLMGenerationError("network_timeout: the request to the LLM provider timed out")
        except httpx.RequestError:
            raise LLMGenerationError("network_error: could not reach the LLM provider")
        if r.status_code in (401, 403):
            raise LLMGenerationError("auth_error: the LLM provider rejected the request credentials")
        if r.status_code == 429:
            raise LLMGenerationError("rate_limited: the LLM provider is rate-limiting requests")
        if r.status_code >= 400:
            raise LLMGenerationError(f"provider_error: the LLM provider returned HTTP {r.status_code}")
        try:
            data = r.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(text)
        except Exception:
            raise LLMGenerationError("invalid_response: the LLM provider's response could not be parsed")
        self.last_usage = data.get("usageMetadata")
        return parsed


def get_llm_provider(settings: Settings | None = None) -> LLMProvider:
    s = settings or get_settings()
    if s.llm_provider == "gemini":
        if not s.gemini_api_key:
            raise LLMNotConfigured("GEMINI_API_KEY is not set")
        return GeminiProvider(s.gemini_api_key, s.gemini_model)
    raise LLMNotConfigured(f"Unknown LLM_PROVIDER: {s.llm_provider!r}")
