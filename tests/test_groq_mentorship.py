"""Groq mentorship provider tests; every HTTP call is mocked."""

import json

import httpx
import pytest

import analyzer.mentorship as mentorship

_REAL_GET_AI_MENTORSHIP = mentorship._get_ai_mentorship  # noqa: SLF001
GROQ_OK = {"choices": [{"message": {"content": "groq hint"}}]}
EXECUTION = {"error": {"type": "ZeroDivisionError", "message": "division by zero", "line": 1}}


class _FakeResponse:
    def __init__(self, status_code=200, body=None, text=None):
        self.status_code = status_code
        self.text = text if text is not None else json.dumps(body)


class _FakeClient:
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
    for name in ("GROQ_API_KEY", "GROQ_MODEL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def quota(monkeypatch):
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
    monkeypatch.setenv("GROQ_API_KEY", '  "test-key"  ')
    assert mentorship._get_valid_groq_api_key() == "test-key"  # noqa: SLF001


def test_blank_and_placeholder_keys_are_rejected(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "   ")
    assert mentorship._get_valid_groq_api_key() is None  # noqa: SLF001
    monkeypatch.setenv("GROQ_API_KEY", "YOUR_API_KEY_HERE")
    assert mentorship._get_valid_groq_api_key() is None  # noqa: SLF001


@pytest.mark.asyncio
async def test_success_returns_content_and_caches(monkeypatch, quota):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    client = _use_client(monkeypatch, [_FakeResponse(body=GROQ_OK)])

    first = await _mentor()
    second = await _mentor()

    assert first == "groq hint"
    assert second == first
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer test-key"
    assert call["json"]["model"] == "llama-3.3-70b-versatile"
    assert call["json"]["messages"][0]["content"]
    assert len(quota) == 1


@pytest.mark.asyncio
async def test_configured_model_is_sent(monkeypatch, quota):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_MODEL", "llama-3.1-8b-instant")
    client = _use_client(monkeypatch, [_FakeResponse(body=GROQ_OK)])

    assert await _mentor() == "groq hint"
    assert client.calls[0]["json"]["model"] == "llama-3.1-8b-instant"


@pytest.mark.asyncio
async def test_429_retries_then_succeeds(monkeypatch, quota):
    async def _no_sleep(_delay):
        return None

    monkeypatch.setattr(mentorship.asyncio, "sleep", _no_sleep)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    client = _use_client(
        monkeypatch,
        [_FakeResponse(status_code=429, body={}), _FakeResponse(body=GROQ_OK)],
    )

    assert await _mentor() == "groq hint"
    assert len(client.calls) == 2


@pytest.mark.asyncio
async def test_429_exhausted_returns_quota(monkeypatch, quota):
    async def _no_sleep(_delay):
        return None

    monkeypatch.setattr(mentorship.asyncio, "sleep", _no_sleep)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    _use_client(monkeypatch, [_FakeResponse(status_code=429, body={})])

    assert await _mentor() == "AI_MENTOR_QUOTA_EXCEEDED"


@pytest.mark.asyncio
async def test_invalid_key_is_reported(monkeypatch, quota):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    _use_client(
        monkeypatch,
        [_FakeResponse(status_code=401, body={"error": {"message": "Invalid API key."}})],
    )

    assert await _mentor() == "AI_MENTOR_INVALID_KEY"


@pytest.mark.asyncio
async def test_malformed_response_is_bad_response(monkeypatch, quota):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    _use_client(monkeypatch, [_FakeResponse(text="not json at all")])

    assert await _mentor() == "AI_MENTOR_BAD_RESPONSE"


@pytest.mark.asyncio
async def test_5xx_is_api_error(monkeypatch, quota):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    _use_client(monkeypatch, [_FakeResponse(status_code=500, body={})])

    assert await _mentor() == "AI_MENTOR_API_ERROR"


@pytest.mark.asyncio
async def test_no_key_returns_disabled_without_calling(monkeypatch, quota):
    client = _use_client(monkeypatch, [_FakeResponse(body=GROQ_OK)])

    assert await _mentor() == "AI_MENTOR_DISABLED"
    assert client.calls == []
    assert quota == []


@pytest.mark.asyncio
async def test_network_error_returns_api_error(monkeypatch, quota):
    async def _no_sleep(_delay):
        return None

    monkeypatch.setattr(mentorship.asyncio, "sleep", _no_sleep)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    _use_client(monkeypatch, [httpx.ConnectError("connection refused")])

    assert await _mentor() == "AI_MENTOR_API_ERROR"
