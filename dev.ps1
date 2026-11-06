# dev.ps1 - start the Wocai backend for development (copilot-local design
# section 6).
#
# Starts the backend as start.ps1 does, but without the built UI: the Vite
# dev server of frontend\ serves the UI, with live reload. Run setup.ps1 one
# time before you use this script.
#
#   .\dev.ps1
#   (then, in a second PowerShell window)  cd frontend; npm run dev
#
# The port is 8700. To use a different port, set WOCAI_PORT first, and set
# WOCAI_BACKEND for Vite in the second window to the same port.
#
# Push Ctrl+C to stop the backend. The backend does not reload when the code
# changes: stop it and start it again (uvicorn reload cannot start the
# Copilot and script processes on Windows).

$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$python = Join-Path $repo ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-Host "The Python environment is missing ($python)."
    Write-Host "Run setup.ps1 first."
    exit 1
}

$port = "8700"
if ($env:WOCAI_PORT) {
    $port = $env:WOCAI_PORT
}

Write-Host "The Wocai backend starts on http://127.0.0.1:$port (API only, no UI)."
Write-Host "In a second PowerShell window, start the UI:"
Write-Host "    cd `"$(Join-Path $repo 'frontend')`""
if ($port -ne "8700") {
    Write-Host "    `$env:WOCAI_BACKEND = `"http://localhost:$port`""
}
Write-Host "    npm run dev"
Write-Host "Then open http://localhost:5173"
Write-Host "Push Ctrl+C to stop the backend."

# WOCAI_STATIC_ROOT must be an empty text: then the backend serves no UI.
# PowerShell cannot give an empty variable to a program ($env:X = "" removes
# X), so Python sets it before Wocai reads its settings.
# Wocai writes its log to stderr. Under "Stop", Windows PowerShell 5.1 ends
# this script at the first stderr line when the output is redirected
# (.\dev.ps1 *> wocai.log). So "Continue" applies while Wocai runs, and the
# exit code decides.
# -ExecutionPolicy Bypass (start.cmd uses it) sets the variable
# PSExecutionPolicyPreference, and each child process gets that variable. So it
# goes while Wocai runs: else each PowerShell that Copilot or a script starts
# would have Bypass too. PowerShell reads the variable each time it loads a
# script, so the finally block gives it back: when you type .\dev.ps1, this
# process is your PowerShell window.
$policy = $env:PSExecutionPolicyPreference
Push-Location -LiteralPath $repo
$ErrorActionPreference = "Continue"
try {
    Remove-Item Env:PSExecutionPolicyPreference -ErrorAction SilentlyContinue
    & $python -c "import os; os.environ['WOCAI_STATIC_ROOT'] = ''; from wocai.__main__ import main; main()"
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
