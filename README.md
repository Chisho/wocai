# Wocai — Work Canvas AI (the `copilot-local` branch)

A portable reasoning workbench: drop files onto a canvas, wire them into
agents whose jobs are written in plain markdown, and run staged workflows
that produce real files. An embedded Assistant builds alongside you, with
undo and redo on every step.

**This branch** runs Wocai on native Windows. GitHub Copilot CLI is its only
AI: each agent stage and each Assistant turn is one `copilot -p` process.
There is no Docker, no script worker and no API key. Each stage and each
turn runs in the sandbox of Copilot CLI, with lists of the paths that it
can read and write; that sandbox has limits (`Wocai/SPEC.md` §11,
"Sandbox"). The branch is for a demo.

**Tested with Copilot CLI version:** 1.0.107 (the sandbox probe on the computer of the build, 2026-11-10); brought up at work with 1.0.88, and no probe has run there

## Three commands

Run them in PowerShell, in the repo root. If the computer refuses unsigned
scripts, use `powershell.exe -NoProfile -ExecutionPolicy Bypass -File
.\setup.ps1` (the same for the other scripts). This changes the policy for
that PowerShell process only. The scripts remove the variable
`PSExecutionPolicyPreference` while Wocai, the probe, pip or npm runs, so these
programs do not get `Bypass`.

```
.\setup.ps1            # one time: the venv (Python 3.12 or later), the backend, the UI build
.\start.ps1            # Wocai at http://localhost:8700; Ctrl+C stops it
.\probe-copilot.ps1    # one time on a work computer: writes copilot-probe-report.md
.\probe-sandbox.ps1    # for each new Copilot version: checks its sandbox, writes copilot-sandbox-report.md
```

The normal start: open the repo folder in File Explorer and double-click
`start.cmd`, or run `.\start.ps1` in PowerShell. `start.cmd` opens a separate
console, so a change of VS Code project window does not close it. Do not run
`start.cmd` in the integrated terminal of VS Code if you need the separate
console. Ctrl+C stops the app. If Windows asks to end the batch job, answer
`Y`.

Before you start: install Python 3.12 or later, Node.js 20.19+ or 22.12+
(or put a portable Node in `.libs\node-v<version>-win-x64`), and
Copilot CLI
(`winget install GitHub.Copilot`), then sign in to Copilot: with the button
**Sign in to Copilot** in Wocai (Settings → Copilot, or the first-run page),
or in a terminal (`copilot`, then `/login`). Python 3.14.3 and Node 24.22.1 were tested at work, and the pinned
packages needed no change.

For a managed account on GitHub.com in a terminal, sign in with
`copilot login --device-code`. Open the URL and enter the code in the browser
only. Type the full username with its `_SHORTCODE` part, select **Sign in with
your identity provider**, finish the company SSO and MFA, and approve Copilot
CLI access if company policy allows it. The tested account needed no `--host`.
For a `*.ghe.com` account: `copilot login --host HOSTNAME`. Copilot CLI keeps
its sign-in. Wocai needs no token copy and no `gh`.

A good version check does not prove the sign-in or the right to make model
requests. Only an Assistant message proves them, and it uses a request.

## Read next

- [`Wocai/USER-GUIDE.md`](Wocai/USER-GUIDE.md) — install, start, the
  projects, backup, export and import, the probe, the known limits.
- [`.docs/setup.md`](.docs/setup.md) — the setup procedure for an AI agent:
  a first setup and an update on a computer, with the checks of each part.
- [`AGENTS.md`](AGENTS.md) — for a GitHub Copilot CLI session that continues
  the work: how to run the app and the tests, the rules, the map of the docs.
- [`.docs/copilot-connection.md`](.docs/copilot-connection.md) — how to make
  Wocai read Copilot's output correctly, from the probe report.
- [`Wocai/SPEC.md`](Wocai/SPEC.md) — the design spec of this branch.
