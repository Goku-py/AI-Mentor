# Local verification

## One command

```powershell
pwsh -NoProfile -File scripts/preflight.ps1
pwsh -NoProfile -File scripts/verify-all.ps1
```

`verify-all.ps1`:

1. creates/updates `.venv311` (Python 3.11),
2. runs Ruff, pytest, TypeScript, ESLint and the production build,
3. runs Playwright E2E (`tests/e2e`),
4. starts a backend on 5055 and runs API/auth/refresh/logout smoke tests,
5. builds and serves the SPA from Flask on 5056, then tests CSP/theme/upload/404,
6. runs `flask runner-check` against Docker, or a fake runner when Docker is unavailable,
7. writes `test-results/verification-report.md` and `.json`.

Flags:

```powershell
# system Chrome is installed, but Playwright Chromium is not
pwsh -File scripts/verify-all.ps1 -SkipBrowserInstall

# skip the browser suite only
pwsh -File scripts/verify-all.ps1 -SkipE2E

# do not pull the four sandbox images
pwsh -File scripts/verify-all.ps1 -SkipDockerPrep
```

## Docker / all four languages

Docker Desktop is installed, but Windows needs one reboot after enabling WSL2
and VirtualMachinePlatform.

After reboot:

```powershell
# 0. Finish WSL setup if Windows asks
wsl --update

# 1. Start Docker Desktop and wait for the engine
docker version

# 2. Pull the pinned images once
pwsh -NoProfile -File scripts/prepull-images.ps1

# 3. Run the full suite (now Docker is available)
pwsh -NoProfile -File scripts/verify-all.ps1

# 4. Or probe the runner path directly
.venv311\Scripts\python.exe -m flask runner-check
```

Without Docker, Python runs through the dev host fallback and Java/C/C++ are
skipped. Host execution is development-only.

## Reports

- `test-results/verification-report.md`
- `test-results/verification-report.json`
- `test-results/logs/` — backend/fake-runner output

## Notes

- The Playwright config runs `flask db upgrade` before starting the backend, so
  a fresh checkout has the `users` table.
- The generated folders (`.venv`, `.venv311`, `node_modules`, `dist`,
  `instance`, caches) are hidden from VS Code by `.vscode/settings.json`; they
  are intentionally not moved or committed.
- Preview/report files are gitignored.
