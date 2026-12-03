from analyzer import hosted


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_hosted_success(monkeypatch):
    monkeypatch.setenv("PAIZA_API_URL", "https://sandbox.test")
    monkeypatch.setattr(hosted.requests, "post", lambda *a, **k: _Response({"id": "run-1"}))
    monkeypatch.setattr(
        hosted.requests,
        "get",
        lambda url, **k: _Response({"status": "completed"})
        if url.endswith("/get_status")
        else _Response(
            {
                "status": "completed",
                "build_result": "success",
                "build_stderr": "",
                "stdout": "ok\n",
                "stderr": "",
                "exit_code": "0",
                "result": "success",
            }
        ),
    )

    result = hosted.run('print("ok")', "python", 3)

    assert result["stdout"] == "ok\n"
    assert result["returncode"] == 0
    assert result["error"] == {}


def test_hosted_compile_error(monkeypatch):
    monkeypatch.setenv("PAIZA_API_URL", "https://sandbox.test")
    monkeypatch.setattr(hosted.requests, "post", lambda *a, **k: _Response({"id": "run-2"}))
    monkeypatch.setattr(
        hosted.requests,
        "get",
        lambda url, **k: _Response({"status": "completed"})
        if url.endswith("/get_status")
        else _Response(
            {
                "status": "completed",
                "build_result": "failure",
                "build_stderr": "Main.c:2:1: error: expected ';'\n",
                "build_stdout": "",
                "stdout": "",
                "stderr": None,
                "exit_code": None,
                "result": None,
            }
        ),
    )

    result = hosted.run("int main() {}", "c", 3)

    assert result["returncode"] == 1
    assert result["error"]["type"] == "CompilationError"
    assert result["error"]["line"] == 2


def test_hosted_runtime_error(monkeypatch):
    monkeypatch.setenv("PAIZA_API_URL", "https://sandbox.test")
    monkeypatch.setattr(hosted.requests, "post", lambda *a, **k: _Response({"id": "run-3"}))
    monkeypatch.setattr(
        hosted.requests,
        "get",
        lambda url, **k: _Response({"status": "completed"})
        if url.endswith("/get_status")
        else _Response(
            {
                "status": "completed",
                "build_result": "success",
                "build_stderr": "",
                "stdout": "",
                "stderr": "Traceback: boom\n",
                "exit_code": "1",
                "result": "failure",
            }
        ),
    )

    result = hosted.run("raise ValueError", "python", 3)

    assert result["returncode"] == 1
    assert result["error"]["type"] == "RuntimeError"


def test_hosted_unconfigured(monkeypatch):
    monkeypatch.delenv("PAIZA_API_URL", raising=False)
    monkeypatch.setenv("FLASK_ENV", "testing")
    result = hosted.run("print(1)", "python", 3)
    assert result["error"]["type"] == "SandboxUnavailable"


def test_hosted_production_defaults_to_paiza(monkeypatch):
    monkeypatch.delenv("PAIZA_API_URL", raising=False)
    monkeypatch.setenv("FLASK_ENV", "production")
    assert hosted.api_url() == "https://api.paiza.io"


