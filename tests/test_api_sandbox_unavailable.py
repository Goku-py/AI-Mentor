import analyzer


def test_analyze_sandbox_unavailable(client, monkeypatch):
    """When Docker is not available the analyze endpoint should return
    an `execution` dict with an error of type `SandboxUnavailable`.
    """
    # Simulate Docker SDK not installed (core reads analyzer.core.docker).
    monkeypatch.setattr(analyzer.core, "docker", None)
    # Keep the host fallback from masking the sandbox failure.
    client.application.config["ALLOW_HOST_EXECUTION"] = False

    resp = client.post(
        "/api/v1/analyze",
        json={"code": 'print("hi")', "language": "python"},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert isinstance(data, dict)
    # API should include an execution dict
    assert "execution" in data["meta"]
    assert isinstance(data["meta"]["execution"], dict)
    err = data["meta"]["execution"].get("error")
    assert isinstance(err, dict)
    assert err.get("type") == "SandboxUnavailable"
