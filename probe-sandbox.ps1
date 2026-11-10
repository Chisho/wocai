# probe-sandbox.ps1 - check the sandbox of GitHub Copilot CLI on this
# computer, with Wocai's own policy, flags and stops (sandbox design
# section 11, Part A).
#
#   .\probe-sandbox.ps1
#
# Run it on a computer where Copilot CLI is installed and signed in. It makes
# a small project in the projects root of Wocai (<user home>\Wocai\projects)
# and a folder with planted files in the temporary folder, starts Copilot
# CLI three times in its sandbox, and writes what it saw to
# copilot-sandbox-report.md in this folder. Then it removes the project and
# the folder. The report ends with a go or no-go list.
#
# Each start of Copilot can use a Copilot premium request (about 3 in all).
# The script asks before it starts. Each run has a limit of 5 minutes.
#
# The report holds the paths of this computer (the home folder is shown as
# ~) and the outputs of Copilot. The probe removes the token forms that it
# knows. Read the whole report before you type or paste it anywhere.
#
# Run setup.ps1 one time before you use this script: the probe uses the
# Python environment .venv and the Copilot code of Wocai itself.

$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$python = Join-Path $repo ".venv\Scripts\python.exe"
$helper = Join-Path $repo "probe_sandbox.py"
$report = Join-Path $repo "copilot-sandbox-report.md"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-Host "The Python environment is missing ($python)."
    Write-Host "Run setup.ps1 first."
    exit 1
}
if (-not (Test-Path -LiteralPath $helper -PathType Leaf)) {
    Write-Host "The file probe_sandbox.py is missing ($helper)."
    Write-Host "Get a complete copy of Wocai, then run setup.ps1 first."
    exit 1
}

Write-Host "The probe starts GitHub Copilot CLI 3 times in its sandbox, with small jobs."
Write-Host "It writes the results to $report"
# Write-Host shows the question also when the answer comes from a pipe.
Write-Host "This uses a few Copilot requests (about 3). Continue? (y/n) " -NoNewline
$answer = Read-Host
if ($answer -notmatch '^\s*(y|yes)\s*$') {
    Write-Host "Nothing was done."
    exit 0
}

# As in probe-copilot.ps1: "Continue" while the probe runs, so a line on
# stderr does not end this script, and PSExecutionPolicyPreference goes while
# the probe runs, so no PowerShell that Copilot starts gets Bypass.
$policy = $env:PSExecutionPolicyPreference
$ErrorActionPreference = "Continue"
try {
    Remove-Item Env:PSExecutionPolicyPreference -ErrorAction SilentlyContinue
    & $python -I $helper --report $report
    $code = $LASTEXITCODE
} finally {
    if ($policy) {
        $env:PSExecutionPolicyPreference = $policy
    }
    $ErrorActionPreference = "Stop"
}
exit $code
