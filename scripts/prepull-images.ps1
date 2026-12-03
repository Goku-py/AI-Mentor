# Pull every SHA256-pinned sandbox image referenced by app_pkg/config.py.
# Usage: pwsh -File scripts/prepull-images.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$dockerBinDir = "C:\Program Files\Docker\Docker\resources\bin"
if (Test-Path (Join-Path $dockerBinDir "docker.exe")) {
    $env:PATH = "$dockerBinDir;$env:PATH"
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI is not installed. Install Docker Desktop first."
}
docker version *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker daemon is not running. Start Docker Desktop (Linux containers)."
}

$text = Get-Content "app_pkg/config.py" -Raw
$images = [regex]::Matches($text, '"([a-z0-9./:-]+@sha256:[a-f0-9]{64})"') |
    ForEach-Object { $_.Groups[1].Value } |
    Sort-Object -Unique

if (-not $images) {
    throw "No pinned sandbox images found in app_pkg/config.py"
}

foreach ($image in $images) {
    Write-Host "Pulling $image"
    docker pull $image
    if ($LASTEXITCODE -ne 0) { throw "docker pull failed for $image" }
}
Write-Host "All sandbox images are pulled." -ForegroundColor Green
