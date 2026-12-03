# Full local verification: dependencies, backend, frontend, E2E, API, auth,
# production-like CSP, and runner dispatch.
#
# Usage:
#   pwsh -File scripts/verify-all.ps1
#   pwsh -File scripts/verify-all.ps1 -SkipE2E
#
# Docker is optional. Without it, Python runs through the dev host
# fallback and Java/C/C++ checks are skipped. With Docker, all four languages
# and the Docker integration tests run.
param(
    [switch]$SkipE2E,
    [switch]$SkipDockerPrep,
    [switch]$SkipBrowserInstall
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# Docker Desktop's CLI is not always on PATH before the first shell reboot.
$dockerBinDir = "C:\Program Files\Docker\Docker\resources\bin"
if (Test-Path (Join-Path $dockerBinDir "docker.exe")) {
    $env:PATH = "$dockerBinDir;$env:PATH"
}

# Local smoke tests must not silently delegate to a configured remote runner.
# Empty values beat .env's load_dotenv(), which does not override existing vars.
$env:EXECUTION_RUNNER_URL = ""
$env:EXECUTION_RUNNER_SECRET = ""

# Playwright reuses an existing backend when not in CI; refuse stale servers.
foreach ($port in 5000, 5173) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $port is already in use; stop dev servers before running verify-all"
    }
}

$Results = [System.Collections.Generic.List[object]]::new()
$LogDir = Join-Path $Root "test-results\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Add-Result {
    param([string]$Name, [string]$Status, [string]$Detail = "", [double]$Seconds = 0)
    $Results.Add([pscustomobject]@{
        Name = $Name
        Status = $Status
        Detail = $Detail
        Seconds = [math]::Round($Seconds, 2)
    })
    $color = switch ($Status) { "PASS" { "Green" } "FAIL" { "Red" } default { "Yellow" } }
    Write-Host ("[{0}] {1} ({2:N1}s) {3}" -f $Status, $Name, $Seconds, $Detail) -ForegroundColor $color
}

function Run-Step {
    param(
        [string]$Name,
        [scriptblock]$Action,
        [switch]$Optional
    )
    $watch = [System.Diagnostics.Stopwatch]::StartNew()
    try {
        & $Action
        Add-Result $Name "PASS" "" $watch.Elapsed.TotalSeconds
    } catch {
        if ($Optional) {
            Add-Result $Name "SKIP" $_.Exception.Message $watch.Elapsed.TotalSeconds
        } else {
            Add-Result $Name "FAIL" $_.Exception.Message $watch.Elapsed.TotalSeconds
        }
    }
}

function Wait-Url {
    param([string]$Url, [int]$Seconds = 30)
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -eq 200) { return }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    throw "Timed out waiting for $Url"
}

function Start-Backend {
    param([int]$Port, [string]$HostFallback)
    if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $Port is already in use; stop the existing process before verifying"
    }
    # Playwright clears test-results/ at startup, so recreate the log dir.
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    $stdout = Join-Path $LogDir "backend-$Port.out.log"
    $stderr = Join-Path $LogDir "backend-$Port.err.log"
    Remove-Item $stdout, $stderr -Force -ErrorAction SilentlyContinue
    $env:FLASK_ENV = "development"
    $env:PORT = "$Port"
    $env:HOST_EXECUTION_ENABLED = $HostFallback
    & $script:Python -m flask db upgrade
    if ($LASTEXITCODE -ne 0) { throw "flask db upgrade failed for the smoke backend" }
    $process = Start-Process -FilePath $script:Python -ArgumentList "app.py" `
        -WorkingDirectory $Root -RedirectStandardOutput $stdout -RedirectStandardError $stderr `
        -PassThru -WindowStyle Hidden
    try {
        Wait-Url "http://127.0.0.1:$Port/api/v1/health" 45
    } catch {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        throw "Backend failed to start on port $Port. See $stderr"
    }
    return $process
}

function Stop-Backend {
    param($Process)
    if ($Process) {
        & taskkill /T /F /PID $Process.Id *> $null
    }
}

function Test-Docker {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { return $false }
    docker version *> $null
    return $LASTEXITCODE -eq 0
}

# ---------------------------------------------------------------------------
# 0. Python 3.11 environment and node deps
# ---------------------------------------------------------------------------
$Venv = Join-Path $Root ".venv311"
$script:Python = Join-Path $Venv "Scripts\python.exe"

Run-Step "Create/update Python 3.11 venv" {
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        throw "uv is required to create .venv311"
    }
    if (-not (Test-Path $script:Python)) {
        & uv venv --python 3.11 $Venv
        if ($LASTEXITCODE -ne 0) { throw "uv venv failed" }
    }
    & uv pip install --python $script:Python -r requirements.txt -r requirements-dev.txt
    if ($LASTEXITCODE -ne 0) { throw "dependency install failed" }
}

Run-Step "Install Node dependencies" {
    if (-not (Test-Path (Join-Path $Root "node_modules"))) {
        & npm install
        if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
    }
}

$docker = Test-Docker
$hostFallback = if ($docker) { "0" } else { "1" }
Add-Result "Docker daemon" $(if ($docker) { "PASS" } else { "SKIP" }) $(if ($docker) { "available" } else { "not running; Python host fallback, Java/C/C++ skipped" })

if ($docker -and -not $SkipDockerPrep) {
    Run-Step "Pre-pull sandbox images" {
        & pwsh -NoProfile -File (Join-Path $PSScriptRoot "prepull-images.ps1")
        if ($LASTEXITCODE -ne 0) { throw "image pre-pull failed" }
    }
}

# ---------------------------------------------------------------------------
# 1. Static checks
# ---------------------------------------------------------------------------
Run-Step "Ruff" {
    & $script:Python -m ruff check .
    if ($LASTEXITCODE -ne 0) { throw "ruff failed" }
}
Run-Step "Pytest" {
    & $script:Python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "pytest failed" }
}
Run-Step "TypeScript typecheck" {
    & npm run typecheck
    if ($LASTEXITCODE -ne 0) { throw "typecheck failed" }
}
Run-Step "ESLint" {
    & npm run lint
    if ($LASTEXITCODE -ne 0) { throw "eslint failed" }
}
Run-Step "Production build" {
    & npm run build
    if ($LASTEXITCODE -ne 0) { throw "build failed" }
}

# ---------------------------------------------------------------------------
# 2. Browser E2E
# ---------------------------------------------------------------------------
$chromium = $false
$pwRoot = Join-Path $env:LOCALAPPDATA "ms-playwright"
if (Test-Path $pwRoot) {
    $chromium = [bool](Get-ChildItem $pwRoot -Recurse -Filter "chrome.exe" -ErrorAction SilentlyContinue | Select-Object -First 1)
}
if (-not $chromium -and -not $SkipBrowserInstall) {
    Run-Step "Install Playwright Chromium" {
        & npx playwright install chromium
        if ($LASTEXITCODE -ne 0) { throw "playwright install failed" }
    } -Optional
    if (Test-Path $pwRoot) {
        $chromium = [bool](Get-ChildItem $pwRoot -Recurse -Filter "chrome.exe" -ErrorAction SilentlyContinue | Select-Object -First 1)
    }
}
$env:PYTHON_BIN = $script:Python
if (-not $chromium) {
    $chromeCandidates = @(
        "C:\Program Files\Google\Chrome\Application\chrome.exe",
        "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        (Join-Path $env:LOCALAPPDATA "Google\Chrome\Application\chrome.exe")
    )
    $chrome = $chromeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($chrome) {
        $env:PLAYWRIGHT_CHANNEL = "chrome"
        Add-Result "Playwright browser" "PASS" "using system Chrome fallback"
    } else {
        Add-Result "Playwright browser" "FAIL" "neither Playwright Chromium nor Chrome is installed"
    }
} else {
    Remove-Item Env:PLAYWRIGHT_CHANNEL -ErrorAction SilentlyContinue
}

if (-not $SkipE2E) {
    Run-Step "Playwright E2E" {
        $env:HOST_EXECUTION_ENABLED = $hostFallback
        & npx playwright test --reporter=line --output=test-results/e2e
        if ($LASTEXITCODE -ne 0) { throw "Playwright E2E failed" }
    }
} else {
    Add-Result "Playwright E2E" "SKIP" "-SkipE2E"
}

# ---------------------------------------------------------------------------
# 3. API / auth smoke
# ---------------------------------------------------------------------------
Run-Step "API/auth smoke" {
    $backend = Start-Backend -Port 5055 -HostFallback $hostFallback
    try {
        $languages = if ($docker) { "python,java,c,cpp" } else { "python" }
        & $script:Python scripts/smoke_backend.py --base-url "http://127.0.0.1:5055" --languages $languages
        if ($LASTEXITCODE -ne 0) { throw "backend smoke failed" }
    } finally {
        Stop-Backend $backend
    }
}

# ---------------------------------------------------------------------------
# 4. Production-like built SPA under Flask/Talisman CSP
# ---------------------------------------------------------------------------
Run-Step "Production-like SPA/CSP" {
    $backend = Start-Backend -Port 5056 -HostFallback $hostFallback
    try {
        & npx playwright test --config=playwright.live.config.ts --reporter=line --output=test-results/live
        if ($LASTEXITCODE -ne 0) { throw "live SPA test failed" }
    } finally {
        Stop-Backend $backend
    }
}

# ---------------------------------------------------------------------------
# 5. Runner dispatch
# ---------------------------------------------------------------------------
if ($docker) {
    Run-Step "Runner check (local Docker)" {
        $env:EXECUTION_RUNNER_URL = ""
        $env:EXECUTION_RUNNER_SECRET = ""
        $env:FLASK_ENV = "development"
        & $script:Python -m flask runner-check
        if ($LASTEXITCODE -ne 0) { throw "runner-check failed" }
    }
} else {
    Run-Step "Runner dispatch (fake runner)" {
        if (Get-NetTCPConnection -LocalPort 5099 -State Listen -ErrorAction SilentlyContinue) {
            throw "Port 5099 is already in use; stop the existing process"
        }
        New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
        $fakeOut = Join-Path $LogDir "fake-runner.out.log"
        $fakeErr = Join-Path $LogDir "fake-runner.err.log"
        $fake = Start-Process -FilePath $script:Python -ArgumentList "scripts/fake-runner.py --port 5099" `
            -WorkingDirectory $Root -RedirectStandardOutput $fakeOut -RedirectStandardError $fakeErr `
            -PassThru -WindowStyle Hidden
        try {
            Wait-Url "http://127.0.0.1:5099/healthz" 15
            $command = "set EXECUTION_RUNNER_URL=http://127.0.0.1:5099&& " +
                "set EXECUTION_RUNNER_SECRET=fake-secret&& " +
                "`"$script:Python`" -m flask runner-check"
            & cmd /c $command
            if ($LASTEXITCODE -ne 0) { throw "runner-check dispatch failed" }
        } finally {
            Stop-Process -Id $fake.Id -Force -ErrorAction SilentlyContinue
        }
    }
}

# ---------------------------------------------------------------------------
# 6. Report
# ---------------------------------------------------------------------------
$status = if ($Results.Status -contains "FAIL") { "FAIL" } elseif ($Results.Status -contains "SKIP") { "PARTIAL" } else { "PASS" }
$reportDir = Join-Path $Root "test-results"
New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
$Results | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $reportDir "verification-report.json") -Encoding utf8

$lines = @(
    "# AI Code Mentor — local verification",
    "",
    "- Generated: $(Get-Date -Format o)",
    "- Overall: **$status**",
    "- Docker: $(if ($docker) { 'available' } else { 'not available (Python host fallback)' })",
    "",
    "| Check | Status | Seconds | Detail |",
    "|---|---|---:|---|"
)
foreach ($result in $Results) {
    $lines += "| $($result.Name) | $($result.Status) | $($result.Seconds) | $($result.Detail) |"
}
$lines | Set-Content (Join-Path $reportDir "verification-report.md") -Encoding utf8

Write-Host ""
Write-Host "Report: $reportDir\verification-report.md" -ForegroundColor Cyan
if ($status -eq "FAIL") { exit 1 }
exit 0
