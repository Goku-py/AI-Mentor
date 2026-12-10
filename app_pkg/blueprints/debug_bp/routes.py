"""Debug/diagnostics endpoints; only registered outside production."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from http import HTTPStatus

from flask import Blueprint, jsonify

from analyzer import sandbox_runtime_status
from analyzer.mentorship import groq_model_name
from app_pkg.extensions import limiter

debug_bp = Blueprint("debug", __name__, url_prefix="/api/v1")


@debug_bp.route("/debug/groq-status", methods=["GET"])
@debug_bp.route("/debug/gemini-status", methods=["GET"])  # legacy path
@limiter.limit("3 per minute; 20 per day")
def debug_groq_status():  # noqa: PLR0911
    """Check Groq credentials and model availability without returning the key."""
    api_key = (os.environ.get("GROQ_API_KEY") or "").strip().strip("\"'").strip()
    if not api_key or api_key in {"YOUR_API_KEY_HERE", "your_key_here"}:
        return jsonify({
            "status": "key_missing",
            "message": "GROQ_API_KEY is not configured in the environment.",
            "resolution": "Set a Groq API key in .env and restart the server.",
        }), 200

    payload = {
        "model": groq_model_name(),
        "messages": [{"role": "user", "content": "Reply with the single word test."}],
        "temperature": 0,
    }
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as response:  # nosec B310  # noqa: S310
            parsed = json.loads(response.read().decode("utf-8", errors="replace"))
        if parsed.get("choices"):
            return jsonify({
                "status": "enabled",
                "message": "Groq API is active and responding correctly.",
                "model": groq_model_name(),
            }), 200
        return jsonify({
            "status": "bad_response",
            "message": "Groq returned an unexpected response.",
        }), 200
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads((exc.read() or b"").decode("utf-8", errors="replace"))
            message = body.get("error", {}).get("message", "")
        except (json.JSONDecodeError, AttributeError, TypeError):
            message = ""
        if exc.code == HTTPStatus.UNAUTHORIZED:
            return jsonify({
                "status": "invalid_key",
                "message": "Groq rejected the API key.",
                "resolution": "Check GROQ_API_KEY in .env and restart the server.",
            }), 200
        if exc.code == HTTPStatus.TOO_MANY_REQUESTS:
            return jsonify({
                "status": "quota_exceeded",
                "message": "Groq rate limit or quota was reached.",
                "resolution": "Wait and retry, or check Groq usage limits.",
            }), 200
        return jsonify({
            "status": "api_error",
            "message": f"Groq returned HTTP {exc.code}: {message or 'request failed'}",
            "resolution": "Check the model name, Groq service status, and server logs.",
        }), 200
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return jsonify({
            "status": "network_error",
            "message": f"Groq check failed: {exc!s}",
            "resolution": "Check network access and server logs.",
        }), 200


@debug_bp.route("/debug/sandbox-status", methods=["GET"])
@limiter.limit("5 per minute; 50 per day")
def debug_sandbox_status():
    status = sandbox_runtime_status()
    return jsonify(
        {
            "status": "ready" if status.get("ok") else "unavailable",
            "mode": status.get("mode"),
            "docker_sdk_installed": status.get("docker_sdk_installed"),
            "docker_daemon_available": status.get("docker_daemon_available"),
            "host_fallback_allowed": status.get("host_fallback_allowed"),
            "reason": status.get("reason"),
        }
    ), 200
