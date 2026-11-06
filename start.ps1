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
# Wocai writes its log to stderr. Under "Stop", Windows PowerShell 5.1 ends
# this script at the first stderr line when the output is redirected
# (.\start.ps1 *> wocai.log). So "Continue" applies while Wocai runs, and the
# exit code decides.
# -ExecutionPolicy Bypass (start.cmd uses it) sets the variable
# PSExecutionPolicyPreference, and each child process gets that variable. So it
# goes while Wocai runs: else each PowerShell that Copilot or a script starts
# would have Bypass too. PowerShell reads the variable each time it loads a
# script, so the finally block gives it back: when you type .\start.ps1, this
# process is your PowerShell window.
$policy = $env:PSExecutionPolicyPreference
Push-Location -LiteralPath $repo
$ErrorActionPreference = "Continue"
try {
    Remove-Item Env:PSExecutionPolicyPreference -ErrorAction SilentlyContinue
    & $python -m wocai
    $code = $LASTEXITCODE
} finally {
    if ($policy) {
        $env:PSExecutionPolicyPreference = $policy
    }
    $ErrorActionPreference = "Stop"
    Pop-Location
}
if ($code -eq 0) {
    Write-Host "Wocai stopped."
} else {
    Write-Host "Wocai stopped with exit code $code."
}
exit $code
