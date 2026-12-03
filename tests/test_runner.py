"""Tests for the sandbox execution runner's HTTP boundary.

These cover the trust boundary only: auth, input validation and error mapping.
Actual container execution needs a Docker daemon and is covered separately.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import analyzer
from app_pkg import create_app
from runner.server import create_runner_app

SECRET = "test-runner-secret"


@pytest.fixture
def runner_app(monkeypatch):
    monkeypatch.setenv("EXECUTION_RUNNER_SECRET", SECRET)
    app = create_runner_app()
    app.config.update(TESTING=True)
    return app


@pytest.fixture
def client(runner_app):
    return runner_app.test_client()


@pytest.fixture
def auth():
    return {"Authorization": f"Bearer {SECRET}"}


def test_runner_image_dependencies_do_not_import_app_pkg(tmp_path):
    """The runner image ships only analyzer/ + runner/ (see runner/Dockerfile).

    Regression: analyzer.mentorship imported app_pkg.security.middleware, so the
    deployed runner crashed on startup with ModuleNotFoundError: app_pkg.
    """
    repo_root = Path(__file__).resolve().parents[1]
    shutil.copytree(repo_root / "analyzer", tmp_path / "analyzer")
    shutil.copytree(repo_root / "runner", tmp_path / "runner")

    env = os.environ.copy()
    env["PYTHONPATH"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-c", "import runner.server; print('runner import OK')"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "runner import OK" in result.stdout


def test_runner_check_cli_executes_all_languages(monkeypatch):
    """The release-gate command must report success only for all four languages."""
    markers = {
        "python": "PY_OK",
        "java": "JAVA_OK",
        "c": "C_OK",
        "cpp": "CPP_OK",
    }

    async def fake_analyze(code, language):
        return {
            "execution": {
                "returncode": 0,
                "stdout": markers[language],
                "stderr": "",
                "error": {},
            }
        }

    monkeypatch.setattr(analyzer, "analyze_code", fake_analyze)
    monkeypatch.setattr(analyzer, "execution_is_remote", lambda: True)
    monkeypatch.setattr(analyzer, "sandbox_runtime_status", lambda: {"ok": True, "mode": "remote"})

    app = create_app("testing")
    result = app.test_cli_runner().invoke(args=["runner-check"])
    assert result.exit_code == 0, result.output
    assert "all languages executed successfully" in result.output


def test_refuses_to_start_without_secret(monkeypatch):
    monkeypatch.setenv("EXECUTION_RUNNER_SECRET", "")
    with pytest.raises(RuntimeError, match="EXECUTION_RUNNER_SECRET"):
        create_runner_app()


def test_healthz_reports_sandbox_status(client):
    response = client.get("/healthz")
    # 503 when no daemon is reachable; 200 only when the sandbox is usable.
    assert response.status_code in (200, 503)
    body = response.get_json()
    assert "ok" in body
    assert "reason" not in body or body["reason"] == "sandbox runtime unavailable"


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer wrong-secret"},
        {"Authorization": SECRET},
        {"Authorization": "Basic test-runner-secret"},
    ],
)
def test_execute_rejects_bad_credentials(client, headers):
    response = client.post(
        "/execute",
        json={"code": "print(1)", "language": "python", "image": "x", "cmd": ["python"]},
        headers=headers,
    )
    assert response.status_code == 401


def test_execute_rejects_empty_code(client, auth):
    response = client.post(
        "/execute",
        json={"code": "   ", "language": "python", "image": "x", "cmd": ["python"]},
        headers=auth,
    )
    assert response.status_code == 400


def test_execute_rejects_oversized_code(client, auth):
    response = client.post(
        "/execute",
        json={
            "code": "a" * (102_400 + 1),
            "language": "python",
            "image": "x",
            "cmd": ["python"],
        },
        headers=auth,
    )
    assert response.status_code == 400


def test_execute_rejects_non_list_cmd(client, auth):
    response = client.post(
        "/execute",
        json={"code": "print(1)", "language": "python", "image": "x", "cmd": "python x.py"},
        headers=auth,
    )
    assert response.status_code == 400


def test_execute_clamps_timeout(client, auth, monkeypatch):
    seen = {}

    def fake_run(code, language, image, cmd, timeout):
        seen["timeout"] = timeout
        return {"stdout": "", "stderr": "", "returncode": 0}

    monkeypatch.setattr("runner.server.run_in_sandbox_local", fake_run)
    response = client.post(
        "/execute",
        json={
            "code": "print(1)",
            "language": "python",
            "image": "x",
            "cmd": ["python"],
            "timeout": 9999,
        },
        headers=auth,
    )
    assert response.status_code == 200
    assert seen["timeout"] == 30


def test_execute_maps_unexpected_failure_to_500(client, auth, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("kaboom")

    monkeypatch.setattr("runner.server.run_in_sandbox_local", boom)
    response = client.post(
        "/execute",
        json={"code": "print(1)", "language": "python", "image": "x", "cmd": ["python"]},
        headers=auth,
    )
    assert response.status_code == 500
