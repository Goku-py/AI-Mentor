"""HTTP/API smoke tests for a running local backend.

Usage:
  python scripts/smoke_backend.py --base-url http://127.0.0.1:5055 --languages python
"""

from __future__ import annotations

import argparse
import sys
import uuid
from urllib.parse import urljoin

import requests


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5055")
    parser.add_argument("--languages", default="python")
    args = parser.parse_args()
    base = args.base_url.rstrip("/") + "/"
    languages = [item.strip() for item in args.languages.split(",") if item.strip()]
    session = requests.Session()
    session.headers["User-Agent"] = "ai-mentor-smoke-test/1.0"

    health = session.get(urljoin(base, "api/v1/health"), timeout=10)
    require(health.ok, f"health returned {health.status_code}")
    health_json = health.json()
    require(health_json.get("status") == "healthy", f"health status {health_json.get('status')}")
    print(f"health: {health_json['status']} (db={health_json['db']['ok']}, sandbox={health_json['sandbox']['mode']})")

    tools = session.get(urljoin(base, "api/v1/tools"), timeout=10)
    require(tools.ok, f"tools returned {tools.status_code}")
    print(f"tools: {tools.json().get('available')}")

    metrics = session.get(urljoin(base, "api/v1/metrics"), timeout=10)
    require(metrics.status_code == 200, f"metrics returned {metrics.status_code}")
    require("ai_mentor_uptime_seconds" in metrics.text, "metrics payload missing uptime")
    print("metrics: ok")

    removed = session.get(urljoin(base, "api/v1/history"), timeout=10)
    require(removed.status_code == 404, f"removed /history returned {removed.status_code}")
    print("removed /history: 404")

    email = f"smoke-{uuid.uuid4().hex[:12]}@example.com"
    password = "SmokePass1!"
    register = session.post(
        urljoin(base, "api/v1/auth/register"),
        json={"email": email, "password": password},
        timeout=10,
    )
    require(register.status_code == 201, f"register returned {register.status_code}: {register.text[:200]}")
    register_json = register.json()
    require(register_json.get("access_token"), "register returned no access token")
    print("register: ok")

    login = session.post(
        urljoin(base, "api/v1/auth/login"),
        json={"email": email, "password": password},
        timeout=10,
    )
    require(login.status_code == 200, f"login returned {login.status_code}: {login.text[:200]}")
    print("login: ok")

    csrf = session.cookies.get("csrf_refresh_token")
    require(bool(csrf), "login did not set csrf_refresh_token")
    refresh = session.post(
        urljoin(base, "api/v1/auth/refresh"),
        headers={"X-CSRF-TOKEN": csrf},
        timeout=10,
    )
    require(refresh.status_code == 200, f"refresh returned {refresh.status_code}: {refresh.text[:200]}")
    new_access = refresh.json().get("access_token")
    require(bool(new_access), "refresh returned no access token")
    print("refresh rotation: ok")

    me = session.get(
        urljoin(base, "api/v1/auth/me"),
        headers={"Authorization": f"Bearer {new_access}"},
        timeout=10,
    )
    require(me.status_code == 200, f"me returned {me.status_code}")
    require(me.json()["user"]["email"] == email, "me returned the wrong user")
    print("me: ok")

    logout = session.post(
        urljoin(base, "api/v1/auth/logout"),
        headers={"Authorization": f"Bearer {new_access}"},
        timeout=10,
    )
    require(logout.status_code == 200, f"logout returned {logout.status_code}")
    after_logout = session.post(
        urljoin(base, "api/v1/auth/refresh"),
        headers={"X-CSRF-TOKEN": csrf},
        timeout=10,
    )
    require(after_logout.status_code == 401, "refresh after logout was not rejected")
    require(
        after_logout.json().get("error") == "Missing refresh token.",
        f"unexpected post-logout error: {after_logout.text[:200]}",
    )
    print("logout/cookie-clear: ok")

    # Prove the logout blacklists the refresh token, not just clears the cookie:
    # log in again, log out, then replay the captured cookie explicitly.
    login2 = session.post(
        urljoin(base, "api/v1/auth/login"),
        json={"email": email, "password": password},
        timeout=10,
    )
    require(login2.status_code == 200, f"second login returned {login2.status_code}")
    access2 = login2.json()["access_token"]
    refresh2 = session.cookies.get("refresh_token_cookie")
    csrf2 = session.cookies.get("csrf_refresh_token")
    require(bool(refresh2 and csrf2), "second login did not set refresh cookies")
    logout2 = session.post(
        urljoin(base, "api/v1/auth/logout"),
        headers={"Authorization": f"Bearer {access2}"},
        timeout=10,
    )
    require(logout2.status_code == 200, f"second logout returned {logout2.status_code}")
    replay = requests.post(
        urljoin(base, "api/v1/auth/refresh"),
        headers={"X-CSRF-TOKEN": csrf2},
        cookies={"refresh_token_cookie": refresh2, "csrf_refresh_token": csrf2},
        timeout=10,
    )
    require(replay.status_code == 401, "replayed revoked refresh token was accepted")
    require(
        replay.json().get("error") == "Refresh token has been revoked.",
        f"unexpected replay error: {replay.text[:200]}",
    )
    print("logout/revocation: ok")

    markers = {
        "python": ('print("PY_OK")', "PY_OK"),
        "java": (
            "public class Main { public static void main(String[] a) {"
            ' System.out.println("JAVA_OK"); } }',
            "JAVA_OK",
        ),
        "c": ('#include <stdio.h>\nint main(void) { printf("C_OK"); return 0; }', "C_OK"),
        "cpp": (
            '#include <iostream>\nint main() { std::cout << "CPP_OK"; return 0; }',
            "CPP_OK",
        ),
    }
    for language in languages:
        if language not in markers:
            raise AssertionError(f"unknown language {language}")
        code, marker = markers[language]
        response = session.post(
            urljoin(base, "api/v1/analyze"),
            json={"code": code, "language": language},
            timeout=60,
        )
        require(response.status_code == 200, f"{language} analyze returned {response.status_code}")
        payload = response.json()
        execution = (payload.get("meta") or {}).get("execution") or {}
        require(execution.get("returncode") == 0, f"{language} returncode={execution.get('returncode')}")
        require(marker in (execution.get("stdout") or ""), f"{language} stdout={execution.get('stdout')!r}")
        require(execution.get("error") in (None, {}), f"{language} error={execution.get('error')!r}")
        print(f"analyze {language}: {marker}")

    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - CLI boundary should print a clean failure
        print(f"SMOKE FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
