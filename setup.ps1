# setup.ps1 - prepare Wocai on this computer (copilot-local design section 6).
#
#   .\setup.ps1
#
# This script:
#   1. Finds Python 3.12 or later, and Node.js. A portable Node.js in the
#      folder .libs\node-v<version>-win-x64 comes before a Node.js on PATH.
#      When one is missing, it stops and tells you how to install it. It
#      changes nothing before this check.
#   2. Makes the Python environment .venv (when it is not there).
#   3. Installs the Python packages of Wocai and of the document scripts
#      into .venv.
#   4. Installs the packages of the UI and builds the UI (frontend\dist).
#   5. Shows the version of GitHub Copilot CLI, or how to install it.
#
# You can run it again at any time (for example after you get a new version
# of Wocai). It needs no administrator rights. It does not touch the folders
# config\ and config-copilot\. It does not change the PATH of your user or of
# the system.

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
# -ExecutionPolicy Bypass sets the variable PSExecutionPolicyPreference, and each
# child process gets that variable. So it goes during the step: pip, npm and the
# build scripts of the packages do not get Bypass. PowerShell reads the variable
# each time it loads a script, so a step starts no .ps1 file, and the finally
# block gives the variable back: when you type .\setup.ps1, this process is your
# PowerShell window.
function Invoke-Step([string] $name, [scriptblock] $command) {
    Write-Host ""
    Write-Host "== $name"
    $old = $ErrorActionPreference
    $policy = $env:PSExecutionPolicyPreference
    $ErrorActionPreference = "Continue"
    # The exit code of an earlier step must not decide this step.
    $global:LASTEXITCODE = 0
    try {
        Remove-Item Env:PSExecutionPolicyPreference -ErrorAction SilentlyContinue
        & $command
    } finally {
        if ($policy) {
            $env:PSExecutionPolicyPreference = $policy
        }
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

# True for a "major.minor" version of 3.12 or later. The parts are compared as
# numbers: 3.9 is under 3.12.
function Test-PythonVersion([string] $version) {
    return ($version -match '^\d+\.\d+$') -and ([version]$version -ge [version]"3.12")
}

# The folder of the portable Node.js with the highest version, or "" when there
# is none. The name of the folder gives the version, and the parts are compared
# as numbers: v24 is above v9. The caller checks the version of the node.exe.
function Find-PortableNode {
    $libs = Join-Path $repo ".libs"
    if (-not (Test-Path -LiteralPath $libs -PathType Container)) {
        return ""
    }
    $best = ""
    $bestVersion = $null
    foreach ($folder in Get-ChildItem -LiteralPath $libs -Directory -Filter "node-v*-win-x64") {
        $node = Join-Path $folder.FullName "node.exe"
        $npm = Join-Path $folder.FullName "npm.cmd"
        $complete = (Test-Path -LiteralPath $node -PathType Leaf) -and (Test-Path -LiteralPath $npm -PathType Leaf)
        if (-not $complete -or $folder.Name -notmatch '^node-v(\d{1,9}\.\d{1,9}\.\d{1,9})-win-x64$') {
            Write-Host "The folder .libs\$($folder.Name) is not used. It must have node.exe and npm.cmd, and a name of the form node-v<major>.<minor>.<patch>-win-x64."
            continue
        }
        $folderVersion = [version]$Matches[1]
        if (-not $best -or $folderVersion -gt $bestVersion) {
            $best = $folder.FullName
            $bestVersion = $folderVersion
        }
    }
    return $best
}

$removeVenv = "    Remove-Item -Recurse -Force `"$venv`""

# -- 1. The prerequisites ------------------------------------------------------

Write-Host "== Check Python 3.12 or later"
$makeVenv = $false
if (Test-Path -LiteralPath $venv) {
    $version = ""
    if (Test-Path -LiteralPath $python -PathType Leaf) {
        $version = Get-PythonVersion @($python)
    }
    if (-not (Test-PythonVersion $version)) {
        $found = "no working Python"
        if ($version) {
            $found = "Python $version"
        }
        Stop-Setup @(
            "The folder .venv has $found. Wocai needs Python 3.12 or later in .venv.",
            "Remove the folder, then run setup.ps1 again:",
            $removeVenv
        )
    }
    Write-Host "The folder .venv has Python $version."
} else {
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    $version = ""
    if ($launcher) {
        $version = Get-PythonVersion @("py", "-3")
    }
    if (-not (Test-PythonVersion $version)) {
        $found = "did not answer"
        if ($version) {
            $found = "gave Python $version"
        }
        Stop-Setup @(
            "Python 3.12 or later was not found (the command 'py -3' $found).",
            "Install Python 3.12 or later for your user only (no administrator rights):",
            "    winget install --id Python.Python.3.12 --scope user",
            "or get it from https://www.python.org/downloads/ and select 'Install for me only'.",
            "Then open a new PowerShell window and run setup.ps1 again."
        )
    }
    Write-Host "Python $version was found (py -3)."
    $makeVenv = $true
}

Write-Host ""
Write-Host "== Check Node.js"
$portableNode = Find-PortableNode
$nodeProgram = "node"
# npm.cmd, not npm: PowerShell runs an npm.ps1 before an npm.cmd, and Invoke-Step
# starts no .ps1 file. A portable npm.cmd is named in full below.
$npmProgram = "npm.cmd"
if ($portableNode) {
    $nodeProgram = Join-Path $portableNode "node.exe"
    $npmProgram = Join-Path $portableNode "npm.cmd"
} else {
    $node = Get-Command node -ErrorAction SilentlyContinue
    $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $node -or -not $npm) {
        Stop-Setup @(
            "Node.js was not found (the commands 'node' and 'npm').",
            "Install Node.js 22 LTS from https://nodejs.org/ (or ask your IT team).",
            "You can also put a portable Node.js in the folder .libs\node-v<version>-win-x64.",
            "Then open a new PowerShell window and run setup.ps1 again."
        )
    }
}
$old = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $nodeVersion = [string](& $nodeProgram --version 2>$null | Select-Object -First 1)
} catch {
    # A node.exe that cannot start: the check below stops the setup.
    $nodeVersion = ""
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
    $lines = @("Node.js '$nodeVersion' cannot build the UI. The UI build needs Node.js 20.19 or later, or 22.12 or later.")
    if ($portableNode) {
        $lines += "This Node.js is in the folder $portableNode. A portable Node.js comes before a Node.js on PATH: remove or replace the folder."
    }
    $lines += "Install Node.js 22 LTS from https://nodejs.org/ (or ask your IT team)."
    $lines += "Then open a new PowerShell window and run setup.ps1 again."
    Stop-Setup $lines
}
if ($portableNode) {
    Write-Host "Node.js $nodeVersion was found in $portableNode."
} else {
    Write-Host "Node.js $nodeVersion was found."
}

# -- 2. The Python environment --------------------------------------------------

if ($makeVenv) {
    Invoke-Step "Make the Python environment .venv" { & py -3 -m venv $venv }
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

# npm and the build scripts start "node" by name, so a portable Node.js goes on
# the PATH of this process while npm runs. Its npm.cmd is named in full: a folder
# can have an npm.ps1 too, and PowerShell runs that before an npm.cmd. The finally
# block gives PATH back after a good or a failed step: when you type .\setup.ps1,
# this process is your PowerShell window.
$pathBefore = $env:PATH
Push-Location -LiteralPath $frontend
try {
    if ($portableNode) {
        $env:PATH = "$portableNode;$env:PATH"
    }
    Invoke-Step "npm ci (the packages of the UI)" { & $npmProgram ci }
    Invoke-Step "npm run build (the UI, into frontend\dist)" { & $npmProgram run build }
} finally {
    $env:PATH = $pathBefore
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
