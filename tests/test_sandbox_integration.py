"""Docker-backed execution tests for every supported language.

These run in CI (which has a Docker daemon and pre-pulled images) and skip
locally when Docker is unavailable. The mocked unit suite covers the parsing
and routing logic; this suite proves the sandbox actually executes code.
"""

import os

import pytest

from analyzer import analyze_code, sandbox_runtime_status
from app_pkg import create_app

pytestmark = pytest.mark.sandbox

CASES = [
    ("python", 'print("PY_OK")', "PY_OK"),
    (
        "java",
        (
            "public class Main {\n"
            "    public static void main(String[] args) {\n"
            '        System.out.println("JAVA_OK");\n'
            "    }\n"
            "}"
        ),
        "JAVA_OK",
    ),
    (
        "c",
        '#include <stdio.h>\nint main(void) { printf("C_OK"); return 0; }',
        "C_OK",
    ),
    (
        "cpp",
        '#include <iostream>\nint main() { std::cout << "CPP_OK"; return 0; }',
        "CPP_OK",
    ),
]


def _docker_ready() -> bool:
    try:
        status = sandbox_runtime_status()
    except Exception:  # noqa: BLE001 - a broken daemon should skip, not error
        return False
    return status.get("mode") == "docker" and bool(status.get("ok"))


@pytest.fixture(scope="module")
def app():
    application = create_app("testing")
    with application.app_context():
        yield application


@pytest.mark.asyncio
@pytest.mark.parametrize(("language", "code", "marker"), CASES)
async def test_language_executes_in_sandbox(app, language, code, marker):
    if not _docker_ready():
        if os.environ.get("CI"):
            pytest.fail("Docker sandbox is required in CI; refusing to skip silently")
        pytest.skip("Docker sandbox not available on this machine")

    with app.app_context():
        result = await analyze_code(code, language)

    execution = result["execution"]
    assert execution.get("error") in (None, {}), execution.get("error")
    assert execution.get("returncode") == 0, execution.get("stderr")
    assert marker in execution.get("stdout", "")
