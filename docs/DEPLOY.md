# Deploying the execution runner

> **Database:** use a Neon PostgreSQL **direct** connection string (not the
> `-pooler` host) for this long-running Flask service. Copy the full URL from
> Neon, including `?sslmode=require`, and store it as Render's `DATABASE_URL`.
> Render's own `dpg-...-a` hostname is not used and must not remain in that
> environment variable.

The API host (Render — anything that is just a container) **cannot run a
Docker daemon**. So untrusted student code is executed on a
separate, cheap VM that owns Docker, and the API host calls it over private
HTTP with a shared secret.

```
  Browser ──HTTPS──> Vercel (static) ──/api/*──> Render (Flask API)
                                                    │
                                    private HTTP + bearer secret
                                                    ▼
                                          Hetzner VM (runner)
                                          owns Docker, executes code
```

Everything below happens **on the runner VM only**, except the two environment
variables on the API host.

---

## 1. Provision the VM

Any x86_64 VM with Docker works. Recommended: **Hetzner CX22** (~€4/mo,
2 vCPU / 4 GB) — enough RAM for the JVM when a Java snippet runs.

x86_64 is the tested target: the sandbox images are pinned by multi-arch
index digests, but CI and the documented images are validated on amd64. Use an
x86_64 VM unless you have re-tested every language on ARM.

```bash
ssh root@<runner-ip>
```

## 2. Install Docker

```bash
curl -fsSL https://get.docker.com | sh
systemctl enable --now docker
```

## 3. Pull the pinned images — do this first

The digests are parsed directly out of `app_pkg/config.py` by the script, so
they can never drift from what production validates.

```bash
git clone <your-repo-url> /opt/ai-mentor
cd /opt/ai-mentor
sh scripts/prepull-images.sh
```

Pull these **before** the first request. Otherwise the first user to run code
pays a multi-hundred-MB image download inside a 30-second sandbox timeout and
sees a spurious failure.

## 4. Set the secret, then build

The secret must be identical on both hosts. Generate one:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Store it in an environment file (mode 600):

```bash
sudo install -o root -g root -m 600 /dev/null /etc/ai-mentor-runner.env
sudo tee /etc/ai-mentor-runner.env >/dev/null <<'EOF'
EXECUTION_RUNNER_SECRET=paste-the-generated-value-here
RUN_BIND=0.0.0.0
RUN_PORT=5001
EOF
```

> **Do NOT put `EXECUTION_RUNNER_URL` in this file.** That variable is for the
> API host. If the runner sets it, the runner tries to call itself over the
> network instead of executing locally.

Build and run:

```bash
docker build -f runner/Dockerfile -t ai-mentor-runner .
docker run -d --name ai-mentor-runner \
  --restart unless-stopped \
  --env-file /etc/ai-mentor-runner.env \
  -p 5001:5001 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v /tmp:/tmp \
  ai-mentor-runner
```

> The socket mount is required: the runner container calls the host Docker
> daemon. The shared `/tmp` mount is also required because the runner writes
> each snippet there and the host daemon must see the same path. This makes the
> runner root-equivalent on the host, so keep port 5001 firewalled.

> **The published port must reach the API host.** The API host calls the runner
> over the network, so binding to `127.0.0.1` (or `--publish 127.0.0.1:5001:5001`)
> makes the runner permanently unreachable and every request fails with
> "The sandbox service is currently unavailable". The firewall rule in the next
> section is what restricts who may reach it — that is the control, not the bind
> address. Run the `curl` checks below against your runner's **public** IP, not
> `127.0.0.1`, to prove the network path actually works.

## 5. Restrict access at the firewall

Port 5001 accepts arbitrary code for execution. Treat it as privileged: only
the API host's IP may reach it.

With **ufw**:

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow from <render-api-ip> to any port 5001 proto tcp   # API host only
sudo ufw allow OpenSSH
sudo ufw enable
sudo ufw status numbered
```

Replace `<render-api-ip>` with the actual outbound IP of your Flask host
(`render.yaml` sets `TRUSTED_PROXY_COUNT=1`, so check Render's egress IP, not
the proxy's). Render egress IPs are not guaranteed static on every plan; if
yours rotates, use a private network instead of an IP allowlist.

If you want belt-and-braces beyond the firewall, put the two hosts on a
provider private network (Hetzner Cloud Networks, AWS VPC, GCP VPC) and keep
5001 off the public internet entirely.

## 6. Verify before pointing production at it

```bash
RUNNER_IP=$(curl -s ifconfig.me)   # or your Hetzner public IP

# Health: does the runner see a Docker daemon?
curl -s http://$RUNNER_IP:5001/healthz

# Authenticated execution. Expect stdout "hi" and returncode 0.
curl -s -X POST http://$RUNNER_IP:5001/execute \
  -H "Authorization: Bearer $EXECUTION_RUNNER_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"code":"print(\"hi\")","language":"python",
       "image":"python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34","cmd":["python","{source}"],"timeout":10}'
```

Use the **public IP** here, not `127.0.0.1`. A loopback `curl` succeeds even
when the runner is unreachable from the API host, which is the failure mode
this whole split is most likely to hit on day one.

`/healthz` must return **200** with `ok: true`. A **503** means the runner
cannot reach Docker; every execution will fail — this is the single most likely
first-run failure.

Confirm the unauthenticated path is actually closed:

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://$RUNNER_IP:5001/execute \
  -d '{"code":"print(1)","language":"python","image":"python:3.11-slim","cmd":["python","{source}"]}'
# expect 401
```

## 7. Point the API host at the runner

On **Render** (the API host), not the runner:

```dotenv
EXECUTION_RUNNER_URL=http://<runner-private-ip>:5001
EXECUTION_RUNNER_SECRET=<the same generated value>
```

If no runner VM is available, set `PAIZA_API_URL=https://api.paiza.io` instead.
That hosted fallback supports Python, Java, C and C++; a real runner URL takes
precedence when both are configured. Code sent to the hosted fallback leaves
your infrastructure, so use the runner for privacy-sensitive deployments.

Use the private IP if the hosts share a private network; otherwise use the
public IP and rely on the firewall rule from step 5.

Leave `HOST_EXECUTION_ENABLED` **unset**. It is refused at boot in production,
and it is no longer needed now that real containers are available.

## 8. Verify from the app

Run a Python snippet in the UI. In the response, `meta.execution.stdout` should
contain your output and `meta.execution.error` should be null.

On the API host, run the full four-language probe:

```bash
flask runner-check
```

It calls `/healthz`, then executes one Python, Java, C and C++ snippet through
the configured runner. It exits non-zero on the first failure,
so it is safe to use as a release gate.

If you instead see *"The sandbox service is currently unavailable"*, the API
host cannot reach the runner. Check in order: the URL is correct and has no
trailing slash, the firewall allows the API host's IP, and the secret matches
byte-for-byte.

---

## Running the runner under systemd instead of Docker

Only if you would rather not run the runner itself inside a container (the
nested-Docker setup is simpler to reason about, so this is the less common
choice). Install Docker as in step 2, then create the service user and venv:

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin runner
# REQUIRED: without this the service cannot reach the Docker socket and every
# execution fails with a permission error even though /healthz looks healthy.
sudo usermod -aG docker runner
sudo -u runner python3 -m venv /opt/ai-mentor/.venv
sudo -u runner /opt/ai-mentor/.venv/bin/pip install -r runner/requirements.txt
```

Then install and start the unit:

```bash
sudo install -o root -g root -m 644 runner/ai-mentor-runner.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ai-mentor-runner
sudo systemctl status ai-mentor-runner
sudo journalctl -u ai-mentor-runner -f
```

The unit file runs gunicorn against the factory `runner.server:create_runner_app()`
as an unprivileged `runner` user, reads its secret from the 600-mode env file,
and binds `0.0.0.0` so the API host can actually reach it, with step 5's
firewall rule as the control that restricts who may connect.

Note that `ProtectSystem=strict` makes `/opt` read-only. That is why the unit
sets `PYTHONDONTWRITEBYTECODE=1` and `TMPDIR=/var/tmp`: user code must be
written somewhere the host Docker daemon can see. A private `/tmp` is not
visible to the daemon.

## 9. Keeping the free Render service awake

Render's free web services spin down after **15 minutes without inbound
traffic**, and a sleeping service takes 2–3 minutes to wake. `render.yaml`
therefore defines a Render cron job, `ai-mentor-keepalive`, that runs
`scripts/keepalive.py` every 12 minutes (`*/12 * * * *`) against
`/api/v1/health`. That endpoint is rate-limit exempt, so the ping can never be
throttled into a spin-down.

Notes:

- Cron jobs have no free plan: Render charges a **$1/month minimum** per cron
  job service. Skip the cron job if that is not acceptable.
- Pinging is inbound traffic even when the service is waking, so a failed
  attempt still resets the idle timer; the script retries (3 attempts, 90 s
  timeout each) to give the cold start time to finish.
- `.github/workflows/keepalive.yml` does the same ping every 5 minutes from
  GitHub Actions (GitHub's minimum schedule interval) for a 10-minute safety
  margin under Render's 15-minute idle timeout. It sends the ping through the
  Vercel proxy (`/api/v1/health`) first because Render's free-tier edge can
  return 429 for shared GitHub runner IPs; direct Render is the fallback. If
  every attempt still receives 429, the workflow logs a warning and succeeds,
  because the inbound request was delivered and still resets the idle timer.
  Keep it as a fallback or disable it once the Render cron job is confirmed
  working; both pinging is harmless. GitHub disables scheduled workflows
  automatically after 60 days without repository activity — re-enable it from
  the Actions tab if the repo has been dormant. If a source repository is
  private, GitHub Actions minutes count against the account's monthly quota.

## 10. Go-live checklist

Run these once after the first deploy and after every runner image change:

- [ ] Render env has `SECRET_KEY`, `JWT_SECRET_KEY`, `WTF_CSRF_SECRET_KEY`,
      the Neon `DATABASE_URL`, `ALLOWED_ORIGINS`, `GROQ_API_KEY`, `REDIS_URL`,
      `EXECUTION_RUNNER_URL`, and the matching
      `EXECUTION_RUNNER_SECRET`.
- [ ] `vercel.json` proxies `/api/*` to the correct Render URL, and
      `/api/v1/health` returns 200 through the Vercel origin.
- [ ] `flask runner-check` passes Python, Java, C and C++.
- [ ] `/api/v1/health` reports `sandbox.ok: true` and `ai_mentor_enabled: true`.
- [ ] The `ai-mentor-keepalive` cron job's Runs page shows a successful ping
      (HTTP 200) within the last 15 minutes.
- [ ] Open the browser console and confirm no Content-Security-Policy errors.
- [ ] Theme toggle survives a reload (pre-paint script is not blocked).

## Rotating the secret

The secret is a shared bearer token with no expiry. To rotate: generate a new
one, update `/etc/ai-mentor-runner.env` **and** Render's environment, restart
both. There is no grace period where both values work — do it in one window,
and expect brief 401s while the two sides disagree.
