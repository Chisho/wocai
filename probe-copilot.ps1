# probe-copilot.ps1 - find out how GitHub Copilot CLI behaves on this
# computer, with the flags that Wocai uses (copilot-local design section 8.1).
#
#   .\probe-copilot.ps1
#
# Run it one time on a computer where Copilot CLI is installed and signed in.
# It starts Copilot CLI about 23 times with small jobs in a new temporary
# folder, and writes everything it sees to copilot-probe-report.md in this
# folder. The report tells the developers which parts of Wocai to change.
#
# Each start of Copilot can use Copilot premium requests. The script asks
# before it starts. Each run has a limit of 5 minutes; a run that is still
# busy then is stopped with all its processes. All runs together usually
# take 5 to 15 minutes.
#
# The report holds the paths of this computer and the outputs of Copilot.
# The probe removes the token forms that it knows (gh*_ and github_pat_
# values, and NAME=value and NAME: value lines of the token variables).
# It does not catch every form. Read the whole report before you send it
# to someone, and remove each token that you find.
#
# Run setup.ps1 one time before you use this script: the probe uses the
# Python environment .venv and the Copilot code of Wocai itself, so the
# results apply to Wocai as it is built.

$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$python = Join-Path $repo ".venv\Scripts\python.exe"
$helper = Join-Path $repo "probe_copilot.py"
$report = Join-Path $repo "copilot-probe-report.md"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-Host "The Python environment is missing ($python)."
    Write-Host "Run setup.ps1 first."
    exit 1
}
if (-not (Test-Path -LiteralPath $helper -PathType Leaf)) {
    Write-Host "The file probe_copilot.py is missing ($helper)."
    Write-Host "Get a complete copy of Wocai, then run setup.ps1 first."
    exit 1
}

Write-Host "The probe starts GitHub Copilot CLI about 23 times with small jobs."
Write-Host "It writes the results to $report"
# Write-Host shows the question also when the answer comes from a pipe.
Write-Host "This uses a few Copilot requests. Continue? (y/n) " -NoNewline
$answer = Read-Host
if ($answer -notmatch '^\s*(y|yes)\s*$') {
    Write-Host "Nothing was done."
    exit 0
}

$powershellVersion = $PSVersionTable.PSVersion.ToString()
# Under "Stop", Windows PowerShell 5.1 ends this script at the first line that
# the probe writes to stderr when the output is redirected
# (.\probe-copilot.ps1 *> probe.log). So "Continue" applies while the probe
# runs, and its exit code decides.
# -ExecutionPolicy Bypass (start.cmd uses it) sets the variable
# PSExecutionPolicyPreference, and each child process gets that variable. So it
# goes while the probe runs: else each PowerShell that Copilot or a script starts
# would have Bypass too. PowerShell reads the variable each time it loads a
# script, so the finally block gives it back: when you type .\probe-copilot.ps1, this
# process is your PowerShell window.
$policy = $env:PSExecutionPolicyPreference
$ErrorActionPreference = "Continue"
try {
    Remove-Item Env:PSExecutionPolicyPreference -ErrorAction SilentlyContinue
    & $python -I $helper --report $report --powershell $powershellVersion
    $code = $LASTEXITCODE
} finally {
    if ($policy) {
        $env:PSExecutionPolicyPreference = $policy
    }
    $ErrorActionPreference = "Stop"
}
exit $code
