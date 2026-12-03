# Read-only environment check for local verification.
# Usage: pwsh -File scripts/preflight.ps1
param([switch]$Json)

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$dockerBinDir = "C:\Program Files\Docker\Docker\resources\bin"
if (Test-Path (Join-Path $dockerBinDir "docker.exe")) {
    $env:PATH = "$dockerBinDir;$env:PATH"
}

$checks = [System.Collections.Generic.List[object]]::new()

function Add-Check {
    param(
        [string]$Name,
        [bool]$Ok,
        [string]$Detail,
        [bool]$Required = $true
    )
    $checks.Add([pscustomobject]@{
        Name = $Name
        Ok = $Ok
        Required = $Required
        Detail = $Detail
    })
}

function Test-Command([string]$Name) {
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

$py311 = ".venv311\Scripts\python.exe"
$py = if (Test-Path $py311) { $py311 } else { ".venv\Scripts\python.exe" }

Add-Check "Python 3.11 venv" (Test-Path $py311) "expected $py311; create with: uv venv --python 3.11 .venv311"
Add-Check "Node.js" (Test-Command node) $(if (Test-Command node) { (node --version) } else { "missing" })
Add-Check "npm" (Test-Command npm) $(if (Test-Command npm) { (npm --version) } else { "missing" })
Add-Check "uv" (Test-Command uv) $(if (Test-Command uv) { (uv --version) } else { "missing (needed to create .venv311)" })

$pytestOk = $false
$ruffOk = $false
if (Test-Path $py) {
    & $py -m pytest --version *> $null
    $pytestOk = $LASTEXITCODE -eq 0
    & $py -m ruff --version *> $null
    $ruffOk = $LASTEXITCODE -eq 0
}
Add-Check "pytest" $pytestOk "install: pip install -r requirements-dev.txt"
Add-Check "ruff" $ruffOk "install: pip install -r requirements-dev.txt"

Add-Check "node_modules" (Test-Path "node_modules") "run npm install"
Add-Check ".env" (Test-Path ".env") "copy .env.example .env"

$keyOk = $false
$keyDetail = ".env missing"
if (Test-Path ".env") {
    $line = Get-Content ".env" | Where-Object { $_ -match "^\s*GEMINI_API_KEY\s*=" } | Select-Object -First 1
    if ($line) {
        $value = ($line -replace "^\s*GEMINI_API_KEY\s*=", "").Trim().Trim('"')
        $placeholders = @("YOUR_API_KEY_HERE", "YOUR_NEW_API_KEY_HERE", "your_google_ai_studio_api_key_here", "your_key_here", "")
        $keyOk = $value -and ($placeholders -notcontains $value)
        $keyDetail = if ($keyOk) { "set (value not printed)" } else { "placeholder/empty; replace in .env" }
    } else {
        $keyDetail = "GEMINI_API_KEY line missing"
    }
}
Add-Check "GEMINI_API_KEY" $keyOk $keyDetail $false

$playwrightOk = $false
$pwRoot = Join-Path $env:LOCALAPPDATA "ms-playwright"
if (Test-Path $pwRoot) {
    $playwrightOk = [bool](Get-ChildItem $pwRoot -Recurse -Filter "chrome.exe" -ErrorAction SilentlyContinue | Select-Object -First 1)
}
$chromeCandidates = @(
    "C:\Program Files\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    (Join-Path $env:LOCALAPPDATA "Google\Chrome\Application\chrome.exe")
)
$chromeOk = [bool]($chromeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1)
Add-Check "Playwright Chromium" $playwrightOk "npx playwright install chromium" $false
Add-Check "System Chrome (fallback)" $chromeOk "install Chrome or Playwright Chromium" $false

$dockerCli = Test-Command docker
Add-Check "Docker CLI" $dockerCli "install Docker Desktop" $false
$dockerDaemon = $false
if ($dockerCli) {
    docker version *> $null
    $dockerDaemon = $LASTEXITCODE -eq 0
}
Add-Check "Docker daemon" $dockerDaemon "start Docker Desktop (Linux containers)" $false

$portBusy = @()
foreach ($port in 5000, 5173, 5055, 5056, 5099) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        $portBusy += $port
    }
}
Add-Check "Test ports free" ($portBusy.Count -eq 0) $(if ($portBusy.Count) { "in use: $($portBusy -join ', ')" } else { "5000/5173/5055/5056/5099 free" })

if ($Json) {
    $checks | ConvertTo-Json -Depth 4
} else {
    $checks | Format-Table -AutoSize Name, Ok, Required, Detail
}

$failed = $checks | Where-Object { $_.Required -and -not $_.Ok }
if ($failed) { exit 1 }
exit 0
