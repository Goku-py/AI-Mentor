# AI Code Mentor

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![Flask](https://img.shields.io/badge/Flask-3.x-000000?style=for-the-badge&logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![Gemini](https://img.shields.io/badge/Google%20Gemini-AI%20Powered-4285F4?style=for-the-badge&logo=google&logoColor=white)](https://ai.google.dev/)
[![Live Demo](https://img.shields.io/badge/Live%20Demo-ai--mentor--tech.vercel.app-brightgreen?style=for-the-badge)](https://ai-mentor-tech.vercel.app)

> AI Code Mentor is a coding practice tool for students. Write code, run it, and
> when something goes wrong the AI explains *what* went wrong and gives you a
> hint to fix it yourself. It does not hand you the answer.

## What it does

1. Runs your code in Python, Java, C, or C++.
2. Reads the compiler/runtime output, including logic mistakes that still run.
3. Gives a short explanation and one hint pointing at the failing line.

## Features

| Feature | Notes |
|---|---|
| 4 languages | Python, Java, C, C++ |
| AI hints | NVIDIA Build primary, Google Gemini fallback; quota/outage states surfaced |
| Light/dark mode | Persisted; first paint is pre-resolved to avoid a flash |
| Syntax highlighting | Prism, loaded per language |
| Accounts | Email/password registration and login, JWT access + rotating refresh cookie |
| Safe execution | Docker sandbox on a dedicated runner; host fallback is dev-only |
| Accessibility | Skip link, keyboard tab trap, focus return, live regions, reduced motion |

## Quick start

Requirements: Python 3.11+, Node.js 22+, and an NVIDIA Build API key from
<https://build.nvidia.com/> (Google Gemini is optional as a fallback).

```bash
git clone https://github.com/Goku-py/AI-Mentor.git
cd AI-Mentor
python -m venv .venv
# Windows: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
npm install
copy .env.example .env      # macOS/Linux: cp .env.example .env
```

`.env` is local and gitignored. Editing `.env.example` does **not** update an
existing `.env`; copy values manually after pulling config changes.

Put your key in `.env`:

```dotenv
NVIDIA_API_KEY=nvapi-your_key_here
NVIDIA_MODEL=minimaxai/minimax-m3.1-flash

# Optional fallback:
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
```

Create the database, then start both processes:

```bash
.venv\Scripts\python.exe -m flask db upgrade   # macOS/Linux: .venv/bin/python -m flask db upgrade
npm run dev:full
```

Open <http://localhost:5173>. `dev:full` also runs `flask db upgrade`, so a
fresh clone does not need a manual migration step.

### Code execution locally

- If Docker is installed and running, each run happens in a pinned, networkless
  container.
- If Docker is unavailable, Python can run on the host **only in development**,
  with `HOST_EXECUTION_ENABLED=1`. That fallback strips secrets
  from the environment and applies resource limits, but it has no network or
  filesystem isolation. Never enable it in production.
- Java and C/C++ need their compilers installed on the host when Docker is not
  used.

## Architecture

```
Browser ──HTTPS──> Vercel (static SPA) ──/api/*──> Render (Flask API)
                                                     │ shared secret
                                                     ▼
                                           Runner VM (Docker sandbox)
```

- **Frontend:** React + TypeScript + Vite.
- **API:** Flask, SQLAlchemy, Flask-JWT-Extended, Flask-Limiter, Flask-Talisman.
- **Database:** SQLite locally, PostgreSQL in production.
- **Execution:** `runner/server.py` owns Docker; the API never runs untrusted
  code directly in production.

## Project layout

```
app.py                     Flask entry point (gunicorn app:app)
app_pkg/                   Application factory, config, blueprints, security
  blueprints/api/          /health /tools /metrics /analyze
  blueprints/auth/         register, login, refresh, logout, me
  blueprints/static_files/ SPA serving and legacy redirects
  security/                bot filter, abuse patterns, rate-limit handler
analyzer/                  Static checks, sandbox execution, error parsing
  core.py                  Execution orchestration (Docker / host / runner)
  errors.py                Python error explanations
  mentorship.py            NVIDIA/Gemini prompt, quota, cache
  metrics.py               In-process counters (shared with the runner)
models_pkg/                User and AuditLog models
migrations/                Alembic revisions
runner/                    Docker execution host (separate deployment)
src/                       React app (components, hooks, services, types)
public/                    Static assets, manifest, pre-paint theme script
tests/                     pytest suite
  e2e/                     Playwright specs (mocked + real backend)
docs/                      Deployment and API contract
  DEPLOY.md
  api-contract/            OpenAPI description
scripts/                   Preflight, verify-all, smoke, fake runner
```

## Tests and checks

See [docs/LOCAL_VERIFICATION.md](docs/LOCAL_VERIFICATION.md) for the one-command
local suite and the post-reboot Docker step.


```bash
.venv\Scripts\python.exe -m pytest        # backend + coverage gate
npm run typecheck                          # tsc --noEmit
npm run lint                               # ESLint
.venv\Scripts\python.exe -m ruff check .   # Python lint (requirements-dev.txt)
npx playwright install chromium            # one-time browser download
npm run test:e2e
```

The Playwright suite boots Flask and Vite automatically. For the real-backend
spec locally, set `HOST_EXECUTION_ENABLED=1` if Docker is unavailable.

## Deployment

The deployed split is **Vercel (frontend) + Render (API) + a runner VM**.

1. `vercel.json` proxies `/api/*` to the Render backend URL. If that URL
   changes, update the proxy destination and CSP `connect-src` there.
2. Set `SECRET_KEY`, `JWT_SECRET_KEY`, `WTF_CSRF_SECRET_KEY`,
   `ALLOWED_ORIGINS`, `DATABASE_URL`, `NVIDIA_API_KEY`, optional `GEMINI_API_KEY`,
   and `REDIS_URL` on Render.
3. Set `EXECUTION_RUNNER_URL` and `EXECUTION_RUNNER_SECRET` on Render; the runner
   refuses to start without the secret.
4. Follow [docs/DEPLOY.md](docs/DEPLOY.md) for the runner VM, firewall, and
   pre-pull steps.
5. On the API host, run `flask runner-check` to execute one snippet in each of
   the four languages through the runner before declaring the deployment healthy.

`Dockerfile` can also serve the built SPA and API from one container; the
`flask db upgrade && gunicorn` command runs migrations at startup.

## Troubleshooting

| Symptom | Check |
|---|---|
| Blank page / connection refused | Is `npm run dev:full` still running? |
| "Sandbox unavailable" | Start Docker, or set `HOST_EXECUTION_ENABLED=1` for local dev only |
| Java/C/C++ says tool missing | Install the compiler or use the runner VM |
| No AI hint | `NVIDIA_API_KEY` is set with no extra spaces; check `/api/v1/debug/gemini-status` in development |
| Session lost after reload | Refresh cookies require the `/auth/refresh` route and matching CSRF cookie; do not block cookies in the browser |
| 502 from the API | The Render service is asleep, or the backend URL in `vercel.json` is stale |

## License

MIT — see [LICENSE](LICENSE).
