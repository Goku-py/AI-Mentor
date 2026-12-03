"""Hosted code execution fallback for hosts without a Docker daemon.

Paiza.IO is used only when EXECUTION_RUNNER_URL is not configured. The runner
VM remains the preferred backend because it keeps execution on infrastructure
we control; this fallback exists so the Render deployment can still run code.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any

import requests

_API_URL = "https://api.paiza.io"
_LANGUAGES = {"python": "python3", "java": "java", "c": "c", "cpp": "cpp"}


def api_url() -> str:
    url = (os.environ.get("PAIZA_API_URL") or "").strip().rstrip("/")
    if url:
        return url
    env = (os.environ.get("FLASK_ENV") or os.environ.get("APP_ENV") or "").strip().lower()
    return _API_URL if env in {"prod", "production"} else ""


def is_configured() -> bool:
    return bool(api_url())


def _empty() -> dict[str, Any]:
    return {
        "stdout": "",
        "stderr": "",
        "returncode": 0,
        "timed_out": False,
        "tool_missing": False,
        "error": {},
    }


def _line_number(text: str) -> int | None:
    match = re.search(r":(\d+):", text)
    return int(match.group(1)) if match else None


def _failure(message: str, error_type: str, explanation: str) -> dict[str, Any]:
    execution = _empty()
    execution["returncode"] = -1
    execution["tool_missing"] = True
    execution["stderr"] = message
    execution["error"] = {
        "type": error_type,
        "message": message,
        "line": _line_number(message),
        "explanation": explanation,
        "suggestions": ["Try again shortly or use the local Docker runner."],
    }
    return execution


def run(code: str, language: str, timeout: int = 10) -> dict[str, Any]:
    """Execute one snippet through Paiza.IO and return the standard result dict."""
    base = api_url()
    paiza_language = _LANGUAGES.get((language or "").strip().lower())
    if not base or not paiza_language:
        return _failure("Hosted sandbox is not configured.", "SandboxUnavailable", "Configure PAIZA_API_URL.")  # noqa: E501

    timeout_seconds = max(1, int(timeout))
    try:
        created = requests.post(
            f"{base}/runners/create",
            json={
                "source_code": code,
                "language": paiza_language,
                "api_key": os.environ.get("PAIZA_API_KEY", "guest"),
            },
            timeout=15,
        )
        created.raise_for_status()
        run_id = created.json().get("id")
        if not run_id:
            return _failure("Hosted sandbox did not return a run id.", "SandboxUnavailable", "Try again shortly.")  # noqa: E501

        deadline = time.monotonic() + timeout_seconds + 10
        while True:
            status = requests.get(
                f"{base}/runners/get_status",
                params={"id": run_id, "api_key": os.environ.get("PAIZA_API_KEY", "guest")},
                timeout=10,
            )
            status.raise_for_status()
            if status.json().get("status") == "completed":
                break
            if time.monotonic() > deadline:
                execution = _empty()
                execution["timed_out"] = True
                execution["returncode"] = -1
                execution["stderr"] = "Hosted sandbox timed out."
                execution["error"] = {
                    "type": "Timeout",
                    "message": execution["stderr"],
                    "line": None,
                    "explanation": "The hosted sandbox did not finish within the allowed time.",
                    "suggestions": ["Check for infinite loops or heavy computation."],
                }
                return execution
            time.sleep(0.4)

        details = requests.get(
            f"{base}/runners/get_details",
            params={"id": run_id, "api_key": os.environ.get("PAIZA_API_KEY", "guest")},
            timeout=10,
        )
        details.raise_for_status()
        payload = details.json()
    except Exception as exc:  # noqa: BLE001
        return _failure(f"Hosted sandbox unreachable: {exc}", "SandboxUnavailable", "Try again shortly.")  # noqa: E501

    execution = _empty()
    build_error = payload.get("build_stderr") or ""
    if payload.get("build_result") == "failure" or build_error:
        stdout = payload.get("build_stdout") or ""
        execution["stdout"] = stdout
        execution["stderr"] = build_error or stdout or "Compilation failed."
        execution["returncode"] = 1
        execution["error"] = {
            "type": "CompilationError",
            "message": execution["stderr"],
            "line": _line_number(execution["stderr"]),
            "explanation": "The hosted sandbox compiler rejected the program.",
            "suggestions": ["Fix the compiler error shown above and run again."],
        }
        return execution

    returncode = int(payload.get("exit_code") or 0)
    execution["stdout"] = payload.get("stdout") or ""
    execution["stderr"] = payload.get("stderr") or ""
    execution["returncode"] = returncode
    if returncode != 0 or payload.get("result") == "failure":
        execution["error"] = {
            "type": "RuntimeError",
            "message": execution["stderr"] or "Program exited with a non-zero status.",
            "line": _line_number(execution["stderr"]),
            "explanation": "The hosted sandbox returned a runtime error.",
            "suggestions": ["Review the stderr output for the failing line."],
        }
    return execution
