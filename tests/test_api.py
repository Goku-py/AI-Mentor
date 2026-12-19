"""
Integration tests for the Flask backend API.

Run with: python -m pytest tests/test_api.py -v
"""

import contextlib
import json

import pytest

from app_pkg import create_app
from app_pkg.blueprints.api import routes as api_routes
from app_pkg.config import TestingConfig
from app_pkg.extensions import limiter

# client and auth_headers fixtures are provided by tests/conftest.py


class TestHealthEndpoint:
    """Test server health check endpoint."""

    def test_health_endpoint_exists(self, client):
        """Health endpoint should return 200."""
        response = client.get("/api/v1/health")
        assert response.status_code == 200

    def test_health_response_structure(self, client):
        """Health response should include status, db, sandbox, tools, metrics, version."""
        response = client.get("/api/v1/health")
        data = response.get_json()
        assert "status" in data
        assert "version" in data
        assert "uptime_seconds" in data
        assert "available_tools" in data
        assert "ai_mentor_enabled" in data
        assert "db" in data
        assert "ok" in data["db"]
        assert "sandbox" in data
        assert "ok" in data["sandbox"]
        assert "metrics" not in data  # metrics are only available via /metrics

    def test_health_endpoint_is_exempt_from_rate_limits(self):
        """Health must never 429: it is Render's healthCheckPath and the
        keepalive target, and a throttled ping can let the free service
        spin down (the opposite of what the keepalive is for)."""

        class _RateLimitedConfig(TestingConfig):
            RATELIMIT_ENABLED = True
            RATELIMIT_DEFAULT = "3 per minute"

        app = create_app(_RateLimitedConfig)
        with app.app_context():
            with contextlib.suppress(Exception):
                limiter.reset()
            with app.test_client() as c:
                # Control: a normal route does hit the default limit...
                control = [c.get("/api/v1/tools").status_code for _ in range(4)]
                assert 429 in control
                # ...but /health is exempt and never does.
                health = [c.get("/api/v1/health").status_code for _ in range(6)]
                assert health == [200] * 6


class TestToolsEndpoint:
    """Test tools availability endpoint."""

    def test_tools_endpoint_exists(self, client):
        """Tools endpoint should return 200."""
        response = client.get("/api/v1/tools")
        assert response.status_code == 200

    def test_tools_response_structure(self, client):
        """Tools response should list available tools."""
        response = client.get("/api/v1/tools")
        data = json.loads(response.data)
        assert "available" in data
        assert "message" in data


class TestAnalyzeEndpoint:
    """Test code analysis endpoint."""

    def test_analyze_endpoint_requires_post(self, client):
        """GET request to POST-only endpoint should not succeed."""
        response = client.get("/api/v1/analyze")
        # Flask returns 404 (caught by static catch-all) or 405 depending on
        # routing order; either way it must not return 200.
        assert response.status_code in (404, 405)

    def test_analyze_requires_code(self, client):
        """Analyze should reject missing code."""
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({}),
            content_type="application/json",
        )
        assert response.status_code == 400
        data = response.get_json()
        assert data is not None, "Expected JSON body in 400 response"
        assert "error" in data

    def test_analyze_requires_non_empty_code(self, client):
        """Analyze should reject empty/whitespace-only code."""
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": "   ", "language": "python"}),
            content_type="application/json",
        )
        assert response.status_code == 400

    def test_analyze_python_success(self, client):
        """Analyze should process valid Python code."""
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": 'print("hello")', "language": "python"}),
            content_type="application/json",
        )
        assert response.status_code == 200
        data = json.loads(response.data)
        # Success depends on sandbox availability
        assert isinstance(data["success"], bool)
        assert data["meta"]["language"] == "python"

    def test_analyze_includes_execution_result(self, client):
        """Analyze response should include execution output."""
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": 'print("test output")', "language": "python"}),
            content_type="application/json",
        )
        assert response.status_code == 200
        data = response.get_json()
        assert "execution" in data["meta"]
        if data["meta"]["execution"].get("error", {}).get("type") == "SandboxUnavailable":
            assert data["meta"]["execution"]["returncode"] == -1
        else:
            assert "test output" in data["meta"]["execution"]["stdout"]

    def test_analyze_includes_issues(self, client):
        """Analyze response should include detected issues."""
        # Code with a long line (> 79 chars)
        code = "x = " + "y" * 100
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": code, "language": "python"}),
            content_type="application/json",
        )
        data = json.loads(response.data)
        assert "issues" in data["meta"]
        assert isinstance(data["meta"]["issues"], list)

    def test_analyze_includes_ai_feedback(self, client):
        """Analyze response should include AI mentor feedback."""
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": "x = 10\nprint(x)", "language": "python"}),
            content_type="application/json",
        )
        data = json.loads(response.data)
        assert "ai_mentor_feedback" in data["meta"]
        assert data["meta"]["ai_mentor_status"] == "ok"

    def test_github_repo_analysis_endpoint_removed(self, client):
        """Repository analysis is not part of the public API."""
        response = client.post(
            "/api/v1/analyze/github",
            data=json.dumps({"repo_url": "https://github.com/example/repo"}),
            content_type="application/json",
        )
        assert response.status_code in (404, 405)

    def test_analyze_with_syntax_error(self, client):
        """Analyze should handle syntax errors gracefully."""
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": 'print("missing paren', "language": "python"}),
            content_type="application/json",
        )
        assert response.status_code == 200
        data = json.loads(response.data)
        assert isinstance(data["success"], bool)
        # Should have detected syntax error
        assert any(i["code"] == "SYNTAX_ERROR" for i in data["meta"]["issues"])

    def test_analyze_default_language_is_python(self, client):
        """Language should default to Python if not specified."""
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": 'print("hello")'}),
            content_type="application/json",
        )
        data = json.loads(response.data)
        assert data["meta"]["language"] == "python"

    def test_analyze_with_invalid_json(self, client):
        """Malformed JSON should be handled gracefully."""
        response = client.post(
            "/api/v1/analyze",
            data="invalid json",
            content_type="application/json",
        )
        assert response.status_code == 400

    def test_analyze_allows_anonymous_callers(self, client):
        """The X-API-Key gate was dropped: signed-out browser users can analyze."""
        client.application.config["ANALYZE_API_KEY"] = "test-api-key"
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": 'print("hello")', "language": "python"}),
            content_type="application/json",
        )
        assert response.status_code == 200

    def test_analyze_ignores_wrong_api_key_when_anonymous(self, client):
        """A stale/incorrect X-API-Key must not lock an anonymous caller out."""
        client.application.config["ANALYZE_API_KEY"] = "test-api-key"
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": 'print("hello")', "language": "python"}),
            content_type="application/json",
            headers={"X-API-Key": "wrong-key"},
        )
        assert response.status_code == 200

    def test_analyze_allows_authenticated_without_api_key(self, client, auth_headers, monkeypatch):
        """A valid JWT satisfies /analyze auth without any X-API-Key."""
        client.application.config["ANALYZE_API_KEY"] = "test-api-key"
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": 'print("hello")', "language": "python"}),
            content_type="application/json",
            headers=auth_headers,
        )
        assert response.status_code == 200

    def test_analyze_allows_authenticated_with_wrong_api_key(
        self, client, auth_headers, monkeypatch
    ):
        """Authenticated callers never need to know the server-side API key."""
        client.application.config["ANALYZE_API_KEY"] = "test-api-key"
        headers = {**auth_headers, "X-API-Key": "wrong-key"}
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": 'print("hello")', "language": "python"}),
            content_type="application/json",
            headers=headers,
        )
        assert response.status_code == 200

    def test_analyze_rejects_invalid_jwt(self, client, monkeypatch):
        """A malformed Authorization header is still rejected, not silently downgraded."""
        client.application.config["ANALYZE_API_KEY"] = "test-api-key"
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": 'print("hello")', "language": "python"}),
            content_type="application/json",
            headers={"Authorization": "Bearer invalid-token"},
        )
        assert response.status_code in (401, 422)

    def test_analyze_blocks_abuse_pattern(self, client):
        """Analyze endpoint should block obviously dangerous payload patterns."""
        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": 'print("x")\n# rm -rf /', "language": "python"}),
            content_type="application/json",
            environ_overrides={"REMOTE_ADDR": "10.9.9.9"},
        )
        assert response.status_code == 400
        data = json.loads(response.data)
        assert "security policy" in data.get("error", "").lower()


class TestLanguageAvailability:
    """The API host has no toolchains when execution runs on the runner VM."""

    @pytest.fixture(autouse=True)
    def _restore_tools(self):
        original = api_routes.AVAILABLE_TOOLS
        yield
        api_routes.AVAILABLE_TOOLS = original

    @pytest.mark.parametrize("language", ["java", "c", "cpp"])
    def test_remote_runner_does_not_422_missing_tools(self, client, monkeypatch, language):
        """On Render only python exists locally; the gate must not fire."""
        monkeypatch.setenv("EXECUTION_RUNNER_URL", "http://runner:5001")
        api_routes._refresh_tools()  # noqa: SLF001
        assert api_routes.AVAILABLE_TOOLS[language] is True

        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": "int x = 1;", "language": language}),
            content_type="application/json",
        )
        assert response.status_code != 422

    def test_local_mode_still_422_missing_tools(self, client, monkeypatch):
        """Without a runner, a missing toolchain is still an explicit 422."""
        monkeypatch.delenv("EXECUTION_RUNNER_URL", raising=False)
        # Docker may be running on the dev machine; this test covers the
        # no-sandbox path, so force the runtime probe to report unavailable.
        monkeypatch.setattr(
            api_routes,
            "sandbox_runtime_status",
            lambda: {"ok": False, "mode": "unavailable"},
        )
        monkeypatch.setattr(
            api_routes,
            "verify_tools",
            lambda: dict.fromkeys(["python", "java", "c", "cpp"], False),
        )
        api_routes._refresh_tools()  # noqa: SLF001
        assert api_routes.AVAILABLE_TOOLS["java"] is False

        response = client.post(
            "/api/v1/analyze",
            data=json.dumps({"code": "public class Main {}", "language": "java"}),
            content_type="application/json",
        )
        assert response.status_code == 422
        assert "not installed" in json.loads(response.data)["error"]


class TestRootEndpoint:
    """Test root endpoint (serves the frontend SPA)."""

    def test_root_endpoint_serves_index(self, client, tmp_path):
        """Root serves index.html from the configured static folder.

        The test does not depend on a committed dist/ build: CI runs the backend
        suite before (or without) building the frontend.
        """
        (tmp_path / "index.html").write_text(
            "<!doctype html><title>spa-test</title>", encoding="utf-8"
        )
        client.application.static_folder = str(tmp_path)
        response = client.get("/")
        assert response.status_code == 200
        assert b"spa-test" in response.data

        # Unknown client-side route boots the SPA; unknown API path stays 404.
        spa = client.get("/some-client-route")
        assert spa.status_code == 200
        assert b"spa-test" in spa.data
        assert client.get("/api/v1/nope").status_code == 404
        assert client.get("/missing.js").status_code == 404


class TestCORSHeaders:
    """Test CORS configuration."""

    def test_cors_headers_present(self, client):
        """Preflight response must echo the allowed origin and list the methods."""
        response = client.options(
            "/api/v1/analyze",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "X-CSRF-TOKEN",
            },
        )
        assert response.status_code == 200
        assert response.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"
        assert "POST" in response.headers.get("Access-Control-Allow-Methods", "")
        assert "X-CSRF-TOKEN" in response.headers.get("Access-Control-Allow-Headers", "")


class TestDebugSecurityEndpoints:
    """Test debug security/status endpoints."""

    def test_debug_sandbox_status_exists(self, client):
        response = client.get("/api/v1/debug/sandbox-status")
        assert response.status_code == 200
        data = json.loads(response.data)
        assert "status" in data
        assert "mode" in data


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
