# CLAUDE.md

Language:
You talk in ASD-STE100 under all circumstances.

## What This Project Does

**Wocai (Work Canvas AI)** — a portable reasoning workbench. You describe work
visually: drop files onto a canvas, wire them into agents whose jobs are written
in plain markdown, and watch them execute staged workflows that produce scripts,
files and images — every artifact landing back on the canvas as a real,
inspectable file. An embedded Assistant builds alongside you: it can write an
agent's soul, add stages, rewire the graph and kick off runs, all through
conversation, with undo/redo protecting every step.

Core ethos, inherited from Req_Extractor (`archive/`, local and not in git):
**state is files**, **rules are markdown**, **reports are the trail**,
**agents have real workspaces**.

**This branch, `copilot-local`** (from `main` at `7fcee50`), runs Wocai on
**native Windows** with **GitHub Copilot CLI as the only AI**, for a demo at
work. Design: `.docs/plans/copilot-local-design.md` (approved 2026-10-27, with
§17 "Changes after approval"); plan: `.docs/plans/copilot-local.md` (Tasks
1–11). What changed from the main line:

- **Removed:** Docker and the compose files, the script worker container and
  the egress proxy, the per-project uv environments, the model manager with
  its keys, Wocai's own tool loop, budgets and spend, masking, compaction and
  prompt caching, the context meter, the Assistant's memory files, the key
  scan and redaction.
- **A stage attempt** is one `copilot -p` process in the agent's workspace. It
  reads a prompt file (`<run>/<stage>/prompt.md`), works with Copilot's own
  tools (`--allow-all-tools`) in Copilot's sandbox (`--sandbox`, a policy
  file of the attempt with its read and read-write lists; mode off, for
  tests only, gives `--add-dir` and `--deny-tool write(...)`), and ends
  with `wocai finish-stage` or `wocai fail-stage`. Copilot's session record is
  `<run>/<stage>/copilot-session.md` (`-<n>` for attempt 2 and later). Seven
  `ended_by` values; a time limit per stage (SPEC §5).
- **An Assistant turn** is one `copilot -p` process in the project folder. It
  changes the structure with the `wocai` command and edits text files with
  Copilot's file tools; the file watcher records those edits with the turn as
  author, so "Undo this turn" reverts both (SPEC §6).
- **The `wocai` command** (`backend/wocai/cli.py`, `.venv\Scripts\wocai.exe`)
  reaches the app through files: it writes a request in `calls\` of the
  attempt's folder (`<config root>\attempts\<hex>\`, `WOCAI_CALLS`) and reads
  the answer. The app's exchange (`copilot/exchange.py`) answers. The folder
  names the stage attempt or the turn, and so the author. There is no call
  token and no HTTP route for the command (SPEC §6a).
- **Scripts** run on this computer with the Python of `.venv`, cwd the run
  folder, each in a Windows Job Object (`backend/wocai/runtime/scripts.py`).
- **Settings → Copilot**: the path to Copilot CLI, the model for agents and for
  the Assistant (free text), the stage and turn time limits, "Check Copilot"
  (`copilot --version` only, and the stored account), "Sign in to Copilot"
  (Copilot's own `copilot login --device-code`; the panel shows its URL and
  code, SPEC §8). `<repo>/config-copilot/app.json` is read strictly
  (`invalid_config` stops the start).
- **Kept:** the canvas with the compound agent node, the project store and its
  history log, undo/redo, the file watcher (native NTFS events), runs,
  reports, resume, stage runs, script runs, Save a copy, export and import
  (format version 3), the Files, Console, Runs and History panels, themes,
  pinned projects, and the Host and Origin guards (the user's decision of
  2026-10-27).

**Status:** part 1 (a working version on Windows) and part 2 (the docs and the
e2e path) are built (2026-10-27). Part 3, **the connection at work**, is open
and is the user's (TASK-085 in `.docs/todo.md`): run `probe-copilot.ps1` on a
work computer, change the event module and the flags as its report shows
(`.docs/copilot-connection.md`), and run one demo workflow. The format of
Copilot's JSON events, the effect of the deny rules and whether Copilot reads
an image named in the prompt stay unknown until then. The main line's history
(Phases 1–9 and the passes after Phase 9) is in `.docs/todo_done.md` and
`.docs/plans/`; Phase 8 (containers, environment, token economy) and Phase 10
(users) are not on this branch. The design spec,
[Wocai/SPEC.md](../Wocai/SPEC.md), stays the authoritative source.

**The work at the office continues with GitHub Copilot CLI, not Claude Code.**
`AGENTS.md` (the repo root) is that session's entry point: it holds its tasks,
the run and test commands, a short form of the rules and the map of the docs.
It holds instructions only: no history, no dates, no task numbers and no status
of the build, because these confuse that session (the user's decision of
2026-12-07). Keep it true when a command or a rule changes, and keep it short.

**Stack:** Python 3.12 or later + FastAPI backend in one process —
`wocai/store/` (the project store on Windows: path-based confinement that
refuses links and junctions, `replace_with_retry`/`rename_with_retry` for held
files, the history log, `tx.py`, `revert.py`, `mirror.py`, `watcher.py`, the
config store and `user_config.py`, `attempts.py` the attempt folders and the
file side of the exchange, export and import), `wocai/copilot/`
(`runner.py` the Copilot runner and `copilot_args`, `events.py` the event map,
`exchange.py` the exchange of the `wocai` command, `sandbox.py` the lists, the
policy and the environment of sandbox mode, `open_mode.py` mode off (temporary),
`check.py` the Copilot check, `login.py` the sign-in to Copilot (the only code that reads `copilot login`), `stage.py` a stage through Copilot), `wocai/cli.py` (the `wocai` command, standard library only),
`wocai/runtime/` (`runs.py` the run manager, `scripts.py` the script executor
and the Job Objects, `stage_run.py`, `report.py`, `wiring.py`),
`wocai/assistant/` (the twelve tools, thirteen in mode off, the prompt, the turn service, the
changelog, placement), `wocai/tooltypes.py`, `wocai/api/` (every JSON route
typed, `api/guard.py`;
`api/schema.py` writes `backend/openapi.json`) and the WebSocket hub; React +
TypeScript frontend (React Flow canvas with the compound agent node, a dockview
shell, floating file windows on `react-rnd` with CodeMirror 6,
`react-markdown`, `lucide-react` icons, Zustand, Vite, API types generated by
`npm run gen:api`, design tokens generated from
`.docs/design-system/tokens.json` by `npm run gen:tokens`; the Settings sheet,
the Copilot check page, the Files, Console, Runs, History and Assistant
panels, the project picker; five Playwright specs). The backend's
dependencies are pinned in `backend/requirements.txt` (Windows; compiled for
Python 3.12, and they needed no change on Python 3.14.3);
the document packages for scripts are in `requirements-docs.txt`.

## How to Run

In PowerShell (Windows only). Every command starts in the repo root and
ends there: a step in `backend` or `frontend` uses `Push-Location <folder>;
...; Pop-Location` or `npm --prefix frontend run <script>`. After a Ctrl+C
between the two, type `Pop-Location`.

```
Use:
  .\setup.ps1                      # one time: .venv (Python 3.12 or later), backend, wocai command, UI build
  start.cmd                        # the normal start: double-click it in File Explorer (a separate console)
  .\start.ps1                      # or in PowerShell: UI and API at http://localhost:8700; Ctrl+C stops it (about 3 s)
  .\probe-copilot.ps1              # one time on a work computer: writes copilot-probe-report.md
  .\probe-sandbox.ps1              # for each new Copilot version: writes copilot-sandbox-report.md (GO/NO-GO)

Development:
  .\dev.ps1                        # the backend only, at 127.0.0.1:8700 (no UI, no auto-reload)
  npm --prefix frontend run dev    # UI at http://localhost:5173, proxied to the backend

Tests (no test spends a Copilot request; the fake Copilot plays it):
  Push-Location backend; ..\.venv\Scripts\python -m pytest -q; Pop-Location   # about 10 minutes
  npm --prefix frontend test; npm --prefix frontend run lint; npm --prefix frontend run build
  npm --prefix frontend run e2e    # Playwright: backend on 8701 with temp roots, Vite on 5174
```

**Prerequisites:** Windows; Python 3.12 or later (`py -3`, which chooses the
newest Python 3, or an existing `.venv` with such a version); Node.js 20.19+ or
22.12+ (a portable Node in `.libs\`, or a Node on `PATH`); GitHub Copilot CLI
(`winget install GitHub.Copilot` or `npm install -g @github/copilot`), signed
in one time (`copilot`, then `/login`). No admin rights, no Docker, no API key.
Python 3.14.3 and Node 24.22.1 were tested at work, and the pinned packages
needed no change. If a computer refuses unsigned scripts: `powershell.exe
-NoProfile -ExecutionPolicy Bypass -File .\setup.ps1`. The setting is for that
script: the script removes it before it starts pip, npm or Wocai, so their
child processes do not get it.

**`start.cmd`** runs `start.ps1` in the console that a double-click opens, so a
change of VS Code project window does not close it. It keeps the final output
visible and gives the exit code of `start.ps1`. Do not run it in the integrated
terminal of VS Code if you need the separate console. Ctrl+C stops the app. If
Windows asks to end the batch job, answer `Y`. It has CRLF line endings (the
`*.cmd` rule in `.gitattributes`); every other script has LF.

**The sign-in:** "Sign in to Copilot" in Settings → Copilot or on the check page
starts `copilot login --device-code` and shows its URL and code (SPEC §8). In a
terminal, **a managed account on GitHub.com:** `copilot login --device-code`, open the URL
and enter the code in the browser only, type the full username with its
`_SHORTCODE` part, select "Sign in with your identity provider", finish the
company SSO and MFA, and approve Copilot CLI access if company policy allows it.
The tested account needed no `--host`. For a `*.ghe.com` account: `copilot login
--host HOSTNAME`. Copilot CLI keeps its sign-in. Wocai needs no token copy and
no `gh`. A good version check does not prove the sign-in or the right to make
model requests. Only an Assistant message proves them, and it uses a request.

**Folders:** the projects root is `<user home>\Wocai\projects`
(`WOCAI_PROJECTS_ROOT`), outside the repo, so Copilot does not read the
repo's `AGENTS.md`; the app makes it at start. Git-ignored, in the repo:
`config-copilot/` (the config root: `app.json` and `users/local/`,
`WOCAI_CONFIG_ROOT`), `.tmp/exports/` (the export area), `.venv/`, `.libs/`
(an optional portable Node). `config/` is the main line's folder: this branch never reads it, and
`setup.ps1` never copies it. On an `invalid_config` error at start, fix or
delete `config-copilot/app.json`. `WOCAI_PORT` changes the port;
`WOCAI_COPILOT_COMMAND` (a JSON array) names the program that starts Copilot,
before Settings' path and `copilot` on `PATH` (SPEC §10 lists every variable).

**A portable Node:** `setup.ps1` uses a folder
`.libs\node-v<version>-win-x64` that has `node.exe` and `npm.cmd`, before a
Node on `PATH`. Of more than one, it uses the highest version, and the version
check applies to that Node. It adds the folder to the `PATH` of its process
only while npm runs, and then restores `PATH`. The user and system `PATH` do
not change. For npm commands that you type, type this line one time in that
window, in the repo root:
`$env:PATH = "$PWD\.libs\node-v<version>-win-x64;$env:PATH"`.

**First run:** the app checks Copilot CLI (`POST /api/copilot/check`). When it
finds Copilot and a stored account, the project picker opens at once; when
not, the Copilot check page shows the install commands and "Check again",
then "Sign in to Copilot" (`POST /api/copilot/login`), then "Create your first
project". Settings → Copilot runs the same check and has the same sign-in.

**The server** is `python -m wocai` (`wocai/__main__.py` `make_server`: the
Proactor event loop, `127.0.0.1`, `timeout_graceful_shutdown=3`). Never run it
with uvicorn's `--reload` or `--workers`: on Windows they choose the selector
loop, which cannot start subprocesses, and the app refuses to start on it.
Restart `dev.ps1` after a backend change.

**`npm run e2e`** (`frontend/e2e/run.mjs`) starts
`..\.venv\Scripts\python tests\e2e_backend.py` from `backend\` on
127.0.0.1:8701 with temporary roots in `%TEMP%\wocai-e2e-<random>` (it refuses
the repo's `config\`, `config-copilot\` and `projects\`, and
`<user home>\Wocai\projects`) and the fake Copilot
in policy mode (`backend/tests/fake_copilot.py`, `FAKE_COPILOT_POLICY=prompt`),
waits for `/api/health`, runs Playwright (Vite on 5174), then stops the
backend. `npx playwright test` alone finds no backend. One time before:
`Push-Location frontend; npx playwright install chromium; Pop-Location`.

**After an API change:** `Push-Location backend; cmd /c
"..\.venv\Scripts\python -m wocai.api.schema > openapi.json"; Pop-Location`
(`api/schema.py` prints the schema; the redirect of `cmd`, not PowerShell's
`>`, which writes UTF-16, writes `backend/openapi.json`), then
`npm --prefix frontend run gen:api`.

**Live checks** against the real Copilot are manual: `probe-copilot.ps1` and
one demo workflow (`.docs/copilot-connection.md`). Three more manual checks are
open: a real Ctrl+C on `start.ps1` with a browser tab open, a real Ctrl+C on
`npm run e2e`, and `start.cmd` with a double-click, a VS Code window change and
Ctrl+C (TASK-085).

The user documentation — install, start, where the projects are, backup,
export and import, the probe, the known limits — is `Wocai/USER-GUIDE.md`.

## Rules (auto-loaded)

Essential rules live in `.claude/rules/rules.md` — edit there to add/remove,
and make the matching change in the short rules of `AGENTS.md` (one
instruction, with no history and no reason).

## Agents

Available in `.claude/agents/`:

- **architect** *(read-only)* — system design, component boundaries, trade-offs, spec deltas
- **agent-runtime-specialist** — the Copilot runner and the event module, stages and turns through Copilot, the exchange and the `wocai` command, time limits, the fake Copilot
- **backend-developer** — FastAPI routes, the project store on Windows, the watcher, the history log, the WebSocket hub, the script executor, the PowerShell scripts
- **frontend-developer** — React Flow canvas, inspector, Assistant panel, Runs panel and Console, Files panel, Settings and the Copilot check page, TypeScript
- **code-reviewer** *(read-only)* — quality, correctness, invariant adherence
- **security-expert** *(read-only)* — path confinement, the add-dirs and deny rules, the script executor, the exchange folder, the GitHub tokens in Copilot's environment (SPEC.md §11)

## Context Files (load on demand)

- [Wocai/SPEC.md](../Wocai/SPEC.md) — **the design spec of this branch.** Authoritative for anything about intended behavior (§6a is the `wocai` command)
- [Wocai/USER-GUIDE.md](../Wocai/USER-GUIDE.md) — the user documentation: prerequisites, setup, start, the projects, backup, export and import, the probe, the known limits
- [AGENTS.md](../AGENTS.md) — the instructions for a GitHub Copilot CLI session: its tasks, the run and test commands, a short form of the rules, the map of the docs (instructions only, no history)
- [README.md](../README.md) — what this branch is, the three commands, the tested Copilot CLI version
- [.docs/setup.md](../.docs/setup.md) — the setup procedure for an AI agent: a first setup and an update on a computer, the checks of each part, the Copilot version and the sandbox (`TESTED_VERSIONS`), the problems (a port in use, the main line in Docker on port 8700)
- [.docs/copilot-connection.md](../.docs/copilot-connection.md) — from the probe report (`copilot-probe-report.md`) to working code: the file and function to change for each checklist item 19.1–19.26, the tests, the demo workflow
- `.docs/architecture.md` — component map, on-disk contracts, invariants, trust boundaries and known limits, testing strategy
- `.docs/todo.md` — open tasks, bugs, change requests, docs work
- `.docs/todo_done.md` — completed archive
- `.docs/conventions.md` — the house style the Assistant teaches and the scaffolds follow (twelve rules distilled from `archive/`)
- `.docs/design-system/` — the visual reference: the brand book (`brand.md`), the tokens (`tokens.json`, `tokens.css`), the reference stylesheet (`components.css`) and one guideline per component (`components/`)
- `.docs/plans/copilot-local-design.md` — the approved design of this branch, with §17 "Changes after approval" (the guards stay, script arguments 32,000 characters, R12, R18, R19, R23, R29)
- `.docs/plans/copilot-local.md` — the implementation plan of this branch (Tasks 1–11), amended after the build
- `.docs/plans/copilot-sandbox-design.md` — the design of TASK-092, Copilot's sandbox: the measured facts, the lists, the exchange, the stops (approved 2026-11-09; built, the probe at work is open)
- `.docs/plans/` (the other files) — the plans and exit records of the main line, Phases 1–9 and the passes after Phase 9 (`phase-1-skeleton.md` … `phase-9-exit-test.md`, `pass-5-…`, `pass-7-…`, `pass-8-…`). History only: their Docker commands do not apply on this branch
- `archive/` — the Req_Extractor pipeline Wocai generalizes (local, not in git): `archive/extractor/pipeline.md` (run contract), `archive/extractor/stages/*/rules.md` (stage rule style to imitate), `archive/CLAUDE.md`. Reference material only; do not extend it
