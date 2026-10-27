# setup.ps1 - prepare Wocai on this computer (copilot-local design section 6).
#
#   .\setup.ps1
#
# This script:
#   1. Finds Python 3.12 and Node.js. When one is missing, it stops and
#      tells you how to install it. It changes nothing before this check.
#   2. Makes the Python environment .venv (when it is not there).
#   3. Installs the Python packages of Wocai and of the document scripts
#      into .venv.
#   4. Installs the packages of the UI and builds the UI (frontend\dist).
#   5. Shows the version of GitHub Copilot CLI, or how to install it.
#
# You can run it again at any time (for example after you get a new version
# of Wocai). It needs no administrator rights. It does not touch the folders
# config\ and config-copilot\.

$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$venv = Join-Path $repo ".venv"
$python = Join-Path $venv "Scripts\python.exe"
$frontend = Join-Path $repo "frontend"

function Stop-Setup([string[]] $lines) {
    Write-Host ""
    foreach ($line in $lines) {
        Write-Host $line
    }
    Write-Host "Setup stopped. Nothing after this step was done."
    exit 1
}

# Run one native step. Under "Stop", Windows PowerShell 5.1 ends the script at
# the first line that a native program writes to stderr when the output is
# redirected (.\setup.ps1 *> setup.log), and pip and npm write notices there.
# So "Continue" applies during the step, and the exit code decides.
function Invoke-Step([string] $name, [scriptblock] $command) {
    Write-Host ""
    Write-Host "== $name"
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    # The exit code of an earlier step must not decide this step.
    $global:LASTEXITCODE = 0
    try {
        & $command
    } finally {
        $ErrorActionPreference = $old
    }
    if ($LASTEXITCODE -ne 0) {
        Stop-Setup @("This step failed (exit code $LASTEXITCODE): $name", "Read the messages above, correct the problem, and run setup.ps1 again.")
    }
}

# The "major.minor" version of a Python program, or "" when it does not
# answer. A failure is not an error here: the caller tells what to do.
function Get-PythonVersion([string[]] $command) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $program = $command[0]
        $rest = @()
        if ($command.Count -gt 1) {
            $rest = $command[1..($command.Count - 1)]
        }
        $out = & $program @rest -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -ne 0) {
            return ""
        }
        return [string]($out | Select-Object -First 1)
    } catch {
        return ""
    } finally {
        $ErrorActionPreference = $old
    }
}

$removeVenv = "    Remove-Item -Recurse -Force `"$venv`""

# -- 1. The prerequisites ------------------------------------------------------

Write-Host "== Check Python 3.12"
$makeVenv = $false
if (Test-Path -LiteralPath $venv) {
    $version = ""
    if (Test-Path -LiteralPath $python -PathType Leaf) {
        $version = Get-PythonVersion @($python)
    }
    if ($version -ne "3.12") {
        $found = "no working Python"
        if ($version) {
            $found = "Python $version"
        }
        Stop-Setup @(
            "The folder .venv has $found. Wocai needs Python 3.12 in .venv.",
            "Remove the folder, then run setup.ps1 again:",
            $removeVenv
        )
    }
    Write-Host "The folder .venv has Python 3.12."
} else {
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    $version = ""
    if ($launcher) {
        $version = Get-PythonVersion @("py", "-3.12")
    }
    if ($version -ne "3.12") {
        Stop-Setup @(
            "Python 3.12 was not found (the command 'py -3.12' did not answer).",
            "Install Python 3.12 for your user only (no administrator rights):",
            "    winget install --id Python.Python.3.12 --scope user",
            "or get it from https://www.python.org/downloads/ and select 'Install for me only'.",
            "Then open a new PowerShell window and run setup.ps1 again."
        )
    }
    Write-Host "Python 3.12 was found (py -3.12)."
    $makeVenv = $true
}

Write-Host ""
Write-Host "== Check Node.js"
$node = Get-Command node -ErrorAction SilentlyContinue
$npm = Get-Command npm -ErrorAction SilentlyContinue
if (-not $node -or -not $npm) {
    Stop-Setup @(
        "Node.js was not found (the commands 'node' and 'npm').",
        "Install Node.js 22 LTS from https://nodejs.org/ (or ask your IT team).",
        "Then open a new PowerShell window and run setup.ps1 again."
    )
}
$old = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $nodeVersion = [string](& node --version 2>$null | Select-Object -First 1)
} finally {
    $ErrorActionPreference = $old
}
$nodeOk = $false
if ($nodeVersion -match '^\s*v(\d+)\.(\d+)') {
    $major = [int]$Matches[1]
    $minor = [int]$Matches[2]
    $nodeOk = ($major -eq 20 -and $minor -ge 19) -or ($major -eq 22 -and $minor -ge 12) -or ($major -ge 23)
}
if (-not $nodeOk) {
    Stop-Setup @(
        "Node.js '$nodeVersion' cannot build the UI. The UI build needs Node.js 20.19 or later, or 22.12 or later.",
        "Install Node.js 22 LTS from https://nodejs.org/ (or ask your IT team).",
        "Then open a new PowerShell window and run setup.ps1 again."
    )
}
Write-Host "Node.js $nodeVersion was found."

# -- 2. The Python environment --------------------------------------------------

if ($makeVenv) {
    Invoke-Step "Make the Python environment .venv" { & py -3.12 -m venv $venv }
}

# -- 3. The Python packages ----------------------------------------------------

$requirements = Join-Path $repo "backend\requirements.txt"
$documents = Join-Path $repo "requirements-docs.txt"
Invoke-Step "pip install the packages of Wocai and of the document scripts" {
    & $python -m pip install -r $requirements -r $documents
}
Invoke-Step "pip install Wocai itself (backend, editable)" {
    & $python -m pip install -e (Join-Path $repo "backend") --no-deps
}

# -- 4. The UI -----------------------------------------------------------------

Push-Location -LiteralPath $frontend
try {
    Invoke-Step "npm ci (the packages of the UI)" { & npm ci }
    Invoke-Step "npm run build (the UI, into frontend\dist)" { & npm run build }
} finally {
    Pop-Location
}

# -- 5. GitHub Copilot CLI -------------------------------------------------------

Write-Host ""
Write-Host "== Check GitHub Copilot CLI"
$copilot = Get-Command copilot -ErrorAction SilentlyContinue
if ($copilot) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $said = & copilot --version 2>&1
        Write-Host "Copilot CLI: $($said | Select-Object -First 1) ($($copilot.Source))"
    } catch {
        Write-Host "Copilot CLI is at $($copilot.Source), but 'copilot --version' failed: $_"
    } finally {
        $ErrorActionPreference = $old
    }
    Write-Host "If you did not sign in to Copilot CLI on this computer: start 'copilot' one time and type /login."
} else {
    Write-Host "Copilot CLI was not found. Wocai needs it to run agents and the Assistant."
    Write-Host "Install it with one of these commands:"
    Write-Host "    winget install GitHub.Copilot"
    Write-Host "    npm install -g @github/copilot"
    Write-Host "Then start 'copilot' one time and type /login."
}

Write-Host ""
Write-Host "Setup is complete. Start Wocai with:  .\start.ps1"
