"""Minimal fake execution runner for verifying the remote-dispatch code path.

This does NOT execute code. It returns canned output so `flask runner-check`
can prove URL/secret/RPC handling without Docker.

Usage:
  python scripts/fake-runner.py --port 5099
"""

from __future__ import annotations

import argparse

from flask import Flask, jsonify, request

MARKERS = {
    "python": "PY_OK",
    "java": "JAVA_OK",
    "c": "C_OK",
    "cpp": "CPP_OK",
}


def create_app() -> Flask:
    app = Flask(__name__)

    @app.get("/healthz")
    def healthz():
        return jsonify({"ok": True, "mode": "remote", "reason": ""})

    @app.post("/execute")
    def execute():
        if request.headers.get("Authorization") != "Bearer fake-secret":
            return jsonify({"error": "unauthorized"}), 401
        body = request.get_json(silent=True) or {}
        language = body.get("language", "")
        return jsonify(
            {
                "stdout": f"{MARKERS.get(language, 'UNKNOWN')}\n",
                "stderr": "",
                "returncode": 0,
                "timed_out": False,
                "tool_missing": False,
                "error": {},
            }
        )

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5099)
    args = parser.parse_args()
    create_app().run(host="127.0.0.1", port=args.port)
