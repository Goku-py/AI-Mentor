"""Tests for scripts/keepalive.py, the Render cron keepalive ping."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "keepalive.py"


@pytest.fixture
def keepalive(monkeypatch):
    """Load scripts/keepalive.py as a module without sleeping between retries."""
    spec = importlib.util.spec_from_file_location("keepalive", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    return module


class FakeResponse:
    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class TestPing:
    def test_success_on_first_attempt(self, keepalive, monkeypatch):
        calls = []

        def fake_urlopen(url, timeout):
            calls.append((url, timeout))
            return FakeResponse()

        monkeypatch.setattr(keepalive.urllib.request, "urlopen", fake_urlopen)
        assert keepalive.ping("https://example.com/health", 3, 1, 0) is True
        assert calls == [("https://example.com/health", 1)]

    def test_retries_then_succeeds(self, keepalive, monkeypatch):
        outcomes = [OSError("connection refused"), OSError("timed out"), FakeResponse()]

        def fake_urlopen(_url, timeout):
            _ = timeout
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(keepalive.urllib.request, "urlopen", fake_urlopen)
        assert keepalive.ping("https://example.com/health", 3, 1, 0) is True
        assert outcomes == []

    def test_gives_up_after_all_attempts(self, keepalive, monkeypatch):
        def fake_urlopen(_url, timeout):
            _ = timeout
            raise OSError

        monkeypatch.setattr(keepalive.urllib.request, "urlopen", fake_urlopen)
        assert keepalive.ping("https://example.com/health", 2, 1, 0) is False

    def test_rate_limit_counts_as_delivered(self, keepalive, monkeypatch):
        """A 429 from Render's edge is still an inbound request, so it keeps
        the service awake and must not fail the keepalive run."""

        def fake_urlopen(url, timeout):
            _ = timeout
            raise keepalive.urllib.error.HTTPError(
                url, 429, "Too Many Requests", {}, None
            )

        monkeypatch.setattr(keepalive.urllib.request, "urlopen", fake_urlopen)
        assert keepalive.ping("https://example.com/health", 3, 1, 0) is True


class TestMain:
    def test_exit_code_reflects_ping_result(self, keepalive, monkeypatch):
        monkeypatch.setattr(keepalive, "ping", lambda *_args: False)
        assert keepalive.main(["--url", "https://example.com/health"]) == 1
        monkeypatch.setattr(keepalive, "ping", lambda *_args: True)
        assert keepalive.main(["--url", "https://example.com/health"]) == 0
