"""NVIDIA Build (primary) and Gemini (fallback) mentorship provider tests.

Every HTTP call is mocked; no real API key or network is used.
"""

import json

import httpx
import pytest

import analyzer.mentorship as mentorship

# conftest's autouse mock_ai_mentorship replaces _get_ai_mentorship for every
# test, so bind the real coroutine at import (collection runs before fixtures).
_REAL_GET_AI_MENTORSHIP = mentorship._get_ai_mentorship  # noqa: SLF001

EXECUTION = {"error": {"type": "ZeroDivisionError", "message": "division by zero", "line": 1}}

NVIDIA_OK = {
    "choices": [{"message": {"role": "assistant", "content": "Line 1 divides by zero."}}],
}
GEMINI_OK = {"candidates": [{"content": {"parts": [{"text": "gemini hint"}]}}]}


class _FakeResponse:
    def __init__(self, status_code=200, body=None, text=None):
        self.status_code = status_code
        self.text = text if text is not None else json.dumps(body)


class _FakeClient:
    """Stands in for httpx.AsyncClient; returns queued responses in order."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def post(self, url, json=None, headers=None, **_kwargs):
        self.calls.append({"url": url, "json": json, "headers": headers})
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture(autouse=True)
def _isolate_keys(monkeypatch):
    for name in ("NVIDIA_API_KEY", "GEMINI_API_KEY", "NVIDIA_BASE_URL", "NVIDIA_MODEL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def quota(monkeypatch):
    """Disable the quota gate and count increments without touching Redis/metrics."""
    monkeypatch.setattr(mentorship, "_check_ai_quota", lambda: False)
    increments: list[int] = []
    monkeypatch.setattr(mentorship, "_increment_ai_quota", lambda: increments.append(1))
    cache = mentorship._AI_MENTOR_CACHE  # noqa: SLF001
    cache.clear()
    yield increments
    cache.clear()


def _use_client(monkeypatch, responses):
    client = _FakeClient(responses)
    monkeypatch.setattr(mentorship.httpx, "AsyncClient", lambda *a, **k: client)
    return client


async def _mentor():
    return await _REAL_GET_AI_MENTORSHIP("x = 1/0", "python", EXECUTION, [])


def test_key_is_stripped_of_whitespace_and_quotes(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", '  "nvapi-abc"  ')
    assert mentorship._get_valid_nvidia_api_key() == "nvapi-abc"  # noqa: SLF001


def test_blank_and_placeholder_keys_are_rejected(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "   ")
    assert mentorship._get_valid_nvidia_api_key() is None  # noqa: SLF001
    monkeypatch.setenv("NVIDIA_API_KEY", "YOUR_API_KEY_HERE")
    assert mentorship._get_valid_nvidia_api_key() is None  # noqa: SLF001


@pytest.mark.asyncio
async def test_nvidia_success_returns_content_and_caches(monkeypatch, quota):
    monkeypatch.setenv("NVIDIA_API_KEY", "  nvapi-test-key  ")
    client = _use_client(monkeypatch, [_FakeResponse(body=NVIDIA_OK)])

    first = await _mentor()
    second = await _mentor()

    assert first == "Line 1 divides by zero."
    assert second == first
    assert len(client.calls) == 1, "second identical call must be served from cache"
    call = client.calls[0]
    assert call["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer nvapi-test-key"
    assert call["headers"]["Content-Type"] == "application/json"
    assert call["json"]["model"] == "minimaxai/minimax-m3.1-flash"
    assert call["json"]["temperature"] == 0.2
    assert call["json"]["max_tokens"] == 1200
    assert call["json"]["messages"][0]["role"] == "user"
    assert "x = 1/0" in call["json"]["messages"][0]["content"]
    assert len(quota) == 1, "one quota increment per logical call"
    assert mentorship._get_valid_gemini_api_key() is None  # noqa: SLF001


@pytest.mark.asyncio
async def test_configured_base_url_and_model_are_used(monkeypatch, quota):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")
    monkeypatch.setenv("NVIDIA_BASE_URL", "https://example.test/v1/")
    monkeypatch.setenv("NVIDIA_MODEL", "meta/llama-3.1-8b-instruct")
    client = _use_client(monkeypatch, [_FakeResponse(body=NVIDIA_OK)])

    assert await _mentor() == "Line 1 divides by zero."
    assert client.calls[0]["url"] == "https://example.test/v1/chat/completions"
    assert client.calls[0]["json"]["model"] == "meta/llama-3.1-8b-instruct"


@pytest.mark.asyncio
async def test_retired_nvidia_model_falls_back_to_default(monkeypatch, quota):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")
    monkeypatch.setenv("NVIDIA_MODEL", "meta/llama-3.3-70b-instruct")
    client = _use_client(
        monkeypatch,
        [_FakeResponse(status_code=410, body={}), _FakeResponse(body=NVIDIA_OK)],
    )

    assert await _mentor() == "Line 1 divides by zero."
    assert client.calls[0]["json"]["model"] == "meta/llama-3.3-70b-instruct"
    assert client.calls[1]["json"]["model"] == "minimaxai/minimax-m3.1-flash"


@pytest.mark.asyncio
async def test_nvidia_api_error_falls_back_to_gemini(monkeypatch, quota):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")
    client = _use_client(
        monkeypatch,
        [_FakeResponse(status_code=500, body={"error": "boom"}), _FakeResponse(body=GEMINI_OK)],
    )

    assert await _mentor() == "gemini hint"
    assert len(client.calls) == 2
    assert client.calls[0]["url"].endswith("/chat/completions")
    assert "generateContent" in client.calls[1]["url"]
    assert len(quota) == 1, "fallback must not double-count the logical call"


@pytest.mark.asyncio
async def test_nvidia_network_error_falls_back_to_gemini(monkeypatch, quota):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")
    client = _use_client(
        monkeypatch,
        [httpx.ConnectError("connection refused"), _FakeResponse(body=GEMINI_OK)],
    )

    assert await _mentor() == "gemini hint"
    assert len(client.calls) == 2


@pytest.mark.asyncio
async def test_no_keys_returns_disabled_without_calling_any_provider(monkeypatch, quota):
    client = _use_client(monkeypatch, [_FakeResponse(body=NVIDIA_OK)])

    assert await _mentor() == "AI_MENTOR_DISABLED"
    assert client.calls == []
    assert quota == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        _FakeResponse(text="not json at all"),
        _FakeResponse(body={"choices": []}),
        _FakeResponse(body={"choices": [{"message": {"content": "   "}}]}),
    ],
)
async def test_malformed_nvidia_response_is_bad_response(monkeypatch, quota, response):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")
    _use_client(monkeypatch, [response])

    assert await _mentor() == "AI_MENTOR_BAD_RESPONSE"


@pytest.mark.asyncio
async def test_malformed_nvidia_response_falls_back_to_gemini(monkeypatch, quota):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")
    _use_client(
        monkeypatch,
        [_FakeResponse(text="not json at all"), _FakeResponse(body=GEMINI_OK)],
    )

    assert await _mentor() == "gemini hint"


@pytest.mark.asyncio
async def test_nvidia_quota_without_gemini_surfaces_quota(monkeypatch, quota):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")
    _use_client(monkeypatch, [_FakeResponse(status_code=429, body={})])

    assert await _mentor() == "AI_MENTOR_QUOTA_EXCEEDED"


@pytest.mark.asyncio
async def test_both_providers_quota_returns_quota(monkeypatch, quota):
    async def _no_sleep(_delay):
        return None

    monkeypatch.setattr(mentorship.asyncio, "sleep", _no_sleep)
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")
    _use_client(
        monkeypatch,
        [_FakeResponse(status_code=429, body={}), _FakeResponse(status_code=429, body={})],
    )

    assert await _mentor() == "AI_MENTOR_QUOTA_EXCEEDED"


@pytest.mark.asyncio
async def test_both_providers_failing_returns_api_error(monkeypatch, quota):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")
    _use_client(
        monkeypatch,
        [_FakeResponse(status_code=500, body={}), _FakeResponse(status_code=401, body={})],
    )

    assert await _mentor() == "AI_MENTOR_API_ERROR"
