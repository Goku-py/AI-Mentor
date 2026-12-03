# Tests Directory

## Structure

- `test_analyzer.py` — analyzer, error parsing, sandbox routing
- `test_api.py` — Flask API, CORS, SPA fallback
- `test_auth.py` — register/login/refresh/logout/lockout
- `test_security.py` — abuse patterns, headers, host-execution gate
- `test_runner.py` — runner HTTP boundary, import isolation, `runner-check`
- `test_sandbox_integration.py` — Docker execution for all five languages
- `test_migrations.py` — real Alembic upgrade/downgrade on temp SQLite
- `e2e/` — Playwright specs (mocked API, real backend, production CSP)

## Run

```powershell
pip install -r requirements-dev.txt
.venv311\Scripts\python.exe -m pytest
```

See [docs/LOCAL_VERIFICATION.md](../docs/LOCAL_VERIFICATION.md) for the full
automated suite, browser setup, Docker mode and reports.
