# AGENTS.md — instructions for a GitHub Copilot CLI session

You work on Wocai, branch `copilot-local`, on a Windows computer. This file
is your instructions. Follow it in each session.

## Language

Write all text in ASD-STE100 (Simplified Technical English): replies, docs,
code comments, commit messages. Use short sentences, one instruction in each
sentence, approved words and the active voice. Write a procedure as numbered
steps that name the files and the commands exactly.

## What Wocai is

Wocai is a web app that runs on this computer. One Python process
(`python -m wocai`) serves the API and the built interface on
`127.0.0.1:8700`. The user puts files and agents on a canvas, and runs
workflows of stages that write real files.

Wocai starts GitHub Copilot CLI (`copilot -p`) for each agent stage and for
each message to its Assistant. Those processes run in the sandbox of Copilot
CLI. Wocai has no Docker, no API key and no other AI.

You are not one of those processes. You are a developer session in the repo.

## Your tasks

| The user asks for | Do this |
|---|---|
| A setup of Wocai on this computer, or an update after `git pull` | Follow `.docs/setup.md`, part by part |
| The connection to Copilot CLI (the probe, its report, the sandbox check) | Follow `.docs/copilot-connection.md`, step by step |
| A change of code or docs | Follow "How to make a change" below |
| The open work | Read `.docs/todo.md` |

If the request is not clear, ask the user one question before you start.

## What only the user does

- **The sign-in to Copilot.** The user types the username and the code in
  the browser. Do not type them. Do not write the code or a token into a
  file, a log or a reply.
- **Each step that uses a Copilot request:** `.\probe-copilot.ps1`,
  `.\probe-sandbox.ps1`, an Assistant message in Wocai, a run in Wocai. Do
  such a step only after the user says yes to it.
- **The start of Wocai.** `start.ps1` runs until Ctrl+C. If you start it in
  your shell, your session waits and does not continue. Ask the user to
  double-click `start.cmd`.
- **A commit and a push.** Do them only when the user asks.

## Commands

Run the commands in PowerShell. Each command starts in the repo root (the
folder with `setup.ps1`) and ends there. If Ctrl+C stops a command between
`Push-Location` and `Pop-Location`, type `Pop-Location`.

| Purpose | Command |
|---|---|
| Setup, and after each `git pull` or change in `frontend/` | `.\setup.ps1` |
| Start (the user) | Double-click `start.cmd`, or `.\start.ps1`. Then http://localhost:8700 |
| A different port | `$env:WOCAI_PORT = "8710"; .\start.ps1` |
| Is Wocai running? | `(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8700/api/health).Content` gives `{"status":"ok"}` |
| Backend only, for development | `.\dev.ps1` (no auto-reload: start it again after a backend change) |
| Interface for development | `npm --prefix frontend run dev` (http://localhost:5173) |
| Backend tests (about 10 minutes) | `Push-Location backend; ..\.venv\Scripts\python -m pytest -q; Pop-Location` |
| Some backend tests | `Push-Location backend; ..\.venv\Scripts\python -m pytest -q tests/<file>.py; Pop-Location` |
| Frontend tests | `npm --prefix frontend test` |
| Lint, then type check and build | `npm --prefix frontend run lint`, then `npm --prefix frontend run build` |
| Browser tests | `npm --prefix frontend run e2e` (ports 8701 and 5174 must be free) |
| After a change of an API route | `Push-Location backend; cmd /c "..\.venv\Scripts\python -m wocai.api.schema > openapi.json"; Pop-Location`, then `npm --prefix frontend run gen:api` |

If PowerShell refuses a script, use
`powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\<script>.ps1`.

No test uses a Copilot request: the tests use the fake Copilot
(`backend/tests/fake_copilot.py`). Do not start Wocai with uvicorn's
`--reload` or `--workers`.

## How to make a change

1. Read the section of `Wocai/SPEC.md` that governs the change. The SPEC is
   authoritative.
2. Read `.docs/architecture.md` for the components that the change touches.
3. Read the code that the change touches, and its tests.
4. Write a plan and show it to the user. Start only when the user approves
   it.
5. If the change needs behavior that the SPEC does not describe, write the
   change of the SPEC first and ask the user to approve it. Then change the
   code.
6. Make the change, with its tests.
7. Run the tests. If no test covers the change, say so. Do not say that the
   change is verified.
8. Correct each doc that the change makes untrue. Move a done task from
   `.docs/todo.md` to `.docs/todo_done.md`.

Do not start a new feature unless the user asks for it.

## Rules for the code

**General**

- Write no code for old formats. When a format changes (`canvas.json`,
  `agent.json`, `app.json`, the history log, the events, the `wocai`
  command), change every reader and writer.
- Delete code and docs that are replaced. Leave no unused function, import
  or type, and no commented-out code.
- Use no absolute path with a user name. Use `~`, `$env:USERPROFILE` or
  `<repo>`. Code finds the repo with `wocai.settings.REPO`.
- Keep LF line endings. `start.cmd` is the one file with CRLF.

**Files and the store**

- Only the project store (`backend/wocai/store/`) reads and writes project
  files and config files. Put no `open()`, `pathlib` write or `os` file call
  in other code.
- Each change of a project goes through a store command (`store.apply`),
  which writes the file and the history entry. Add no second way to write.
- Check each path of an API call and of a `wocai` call at the boundary
  (`store/paths.py`, `store/confined.py`). Refuse `..`, an absolute path, a
  drive letter, a link and a junction.
- `canvas.json` holds positions, edges and the node-to-path list only. Do
  not copy file content into it.
- Write no secret into a project, a log or a report.
- When a file of a node is missing, show the node as missing. Do not repair
  it and do not invent content.

**Copilot**

- Wocai has one AI: Copilot CLI. Add no LLM loop, model adapter, API key,
  budget, Docker, worker or MCP server.
- Put each flag of a `copilot -p` run in `copilot_args`
  (`backend/wocai/copilot/runner.py`). `check.py` (`--version`) and
  `login.py` (`login --device-code`) have their own fixed arguments. Build a
  Copilot command line in no other place.
- `parse_line` in `backend/wocai/copilot/events.py` is the only code that
  reads a raw line of Copilot. `login.py` is the only code that reads the
  output of `copilot login`.
- Copilot changes the structure of a project only through the `wocai`
  command (`backend/wocai/cli.py`), which writes request files into the
  `calls\` folder of its stage attempt or turn.

**The sandbox**

- The lists of a stage and of a turn are in
  `backend/wocai/copilot/sandbox.py`. Each path of a list is in the project
  or is a fixed root. A path that is not refuses the start.
- Do not make a list wider and do not make a stop weaker without the user's
  approval.
- Do not put `"sandbox": false` in `config-copilot\app.json` to go around a
  sandbox stop.
- Add a version to `TESTED_VERSIONS` only after `probe-sandbox.ps1` gives
  GO for each item on this computer (`.docs/copilot-connection.md`, Step 6).
- Do not say that the sandbox protects more than `Wocai/SPEC.md` §11,
  "Sandbox", says.

**Runs**

- A script that fails is a result for Copilot, not a failed run.
- A stage attempt fails only with one of the `ended_by` values of SPEC §5. A
  failed run keeps all its files, and a new run continues from the failed
  stage.
- When something that a stage needs is missing, stop the run and name what
  must run first. Do not make the missing file.
- Each stage adds its section `## Stage <nn> — <date>` to `run-report.md`.
  A report says what was done, not what was expected.
- Stage folders have the numbers `10-`, `20-`, `30-`, so a stage can go
  between two others.
- An edit of the user or of the Assistant can be undone. A file that a run
  wrote cannot: the user deletes the run.

## Git

- Work on the branch `copilot-local`. Do not commit to `main`.
- Add files by their paths (`git add <path> ...`). Do not use `git add -A`,
  `git add .` or `git commit -a`.
- Do not commit `config/`, `config-copilot/`, `projects/`, `.libs/`,
  `.mcp.json`, `copilot-probe-report.md`, `copilot-sandbox-report.md` or a
  temporary folder of a probe.

## The docs

| File | Read it for |
|---|---|
| `.docs/setup.md` | The setup and the update of Wocai on a computer |
| `.docs/copilot-connection.md` | The probes, their reports, and the code to change for each result |
| `Wocai/SPEC.md` | The behavior of Wocai (authoritative). §5 a stage, §6 the Assistant, §6a the `wocai` command, §8 the Copilot settings and the sign-in, §9 the events, §10 the start on Windows, §11 safety and the known limits, §13 the tests |
| `.docs/architecture.md` | The components, the files on disk, the invariants, the test strategy |
| `Wocai/USER-GUIDE.md` | How a user installs, starts and uses Wocai |
| `.docs/todo.md` | The open tasks and bugs |
| `.docs/conventions.md` | The style of the agents and stages that Wocai makes |
| `.docs/design-system/` | The look of the interface: tokens, one guide for each component |
| `frontend/README.md` | The npm commands and the structure of `frontend/src` |
| `.claude/rules/rules.md` | The full text of the rules above, with their reasons. Read it when a rule here is not clear |

These files are records: `.docs/todo_done.md`, the files in `.docs/plans/`,
and the other files in `.claude/` (they are for a different tool). Do not
follow their commands. Read one only when the user asks, or when a step of
a doc above names it.
