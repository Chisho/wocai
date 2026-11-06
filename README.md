# Wocai — Work Canvas AI (the `copilot-local` branch)

A portable reasoning workbench: drop files onto a canvas, wire them into
agents whose jobs are written in plain markdown, and run staged workflows
that produce real files. An embedded Assistant builds alongside you, with
undo and redo on every step.

**This branch** runs Wocai on native Windows. GitHub Copilot CLI is its only
AI: each agent stage and each Assistant turn is one `copilot -p` process.
There is no Docker, no script worker and no API key. The branch is for a
demo; it is not a sandbox.

**Tested with Copilot CLI version:** (not yet — run the probe)

## Three commands

Run them in PowerShell, in the repo root.

```
.\setup.ps1            # one time: the venv (Python 3.12 or later), the backend, the UI build
.\start.ps1            # Wocai at http://localhost:8700; Ctrl+C stops it
.\probe-copilot.ps1    # one time on a work computer: writes copilot-probe-report.md
```

Before you start: install Python 3.12 or later, Node.js 20.19+ or 22.12+
(or put a portable Node in `.libs\node-v<version>-win-x64`), and
Copilot CLI
(`winget install GitHub.Copilot`), then sign in to Copilot (`copilot`, then
`/login`). Python 3.14.3 and Node 24.22.1 were tested at work, and the pinned
packages needed no change.

## Read next

- [`Wocai/USER-GUIDE.md`](Wocai/USER-GUIDE.md) — install, start, the
  projects, backup, export and import, the probe, the known limits.
- [`AGENTS.md`](AGENTS.md) — for a GitHub Copilot CLI session that continues
  the work: how to run the app and the tests, the rules, the map of the docs.
- [`.docs/copilot-connection.md`](.docs/copilot-connection.md) — how to make
  Wocai read Copilot's output correctly, from the probe report.
- [`Wocai/SPEC.md`](Wocai/SPEC.md) — the design spec of this branch.
