# start.ps1 - start Wocai (copilot-local design section 6).
#
# Starts the Wocai app: one process on 127.0.0.1 that serves the API and the
# built UI. Run setup.ps1 one time before you use this script.
#
#   .\start.ps1
#
# The port is 8700. To use a different port, set WOCAI_PORT first:
#   $env:WOCAI_PORT = "8710"; .\start.ps1
#
# Push Ctrl+C to stop Wocai.

$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$python = Join-Path $repo ".venv\Scripts\python.exe"
$index = Join-Path $repo "frontend\dist\index.html"

if (-not (Test-Path -LiteralPath $index -PathType Leaf)) {
    Write-Host "The built UI is missing ($index)."
    Write-Host "Run setup.ps1 first."
    exit 1
}
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-Host "The Python environment is missing ($python)."
    Write-Host "Run setup.ps1 first."
    exit 1
}

$port = "8700"
if ($env:WOCAI_PORT) {
    $port = $env:WOCAI_PORT
}

Write-Host "Wocai starts. Open http://localhost:$port"
Write-Host "Push Ctrl+C to stop Wocai."
Push-Location -LiteralPath $repo
try {
    & $python -m wocai
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
