# AGENTS.md — instructions for a GitHub Copilot CLI session

You continue the work on Wocai, branch `copilot-local`. Read this file
first. It is complete without the chat history of earlier sessions: the
repo is the only memory.

## Language

Write all text in ASD-STE100 (Simplified Technical English), under all
circumstances: replies, docs, code comments, commit messages. Use short
sentences, one instruction in each sentence, approved words, and the
active voice. Write procedures as numbered steps that name the files and
the commands exactly.

## What this branch is

**Wocai (Work Canvas AI)** is a portable reasoning workbench. You drop
files onto a canvas, wire them into agents whose jobs are written in
markdown, and run staged workflows that produce real files. An Assistant
builds the canvas with you, and undo and redo protect every step.

The branch `copilot-local` runs Wocai on **native Windows**, with
**GitHub Copilot CLI as its only AI**:

- Each agent stage attempt is one `copilot -p` process in the agent's
  workspace. It reads a prompt file and ends with `wocai finish-stage` or
  `wocai fail-stage` (SPEC §5).
- Each Assistant turn is one `copilot -p` process in the project folder
  (SPEC §6).
- The `wocai` command (`backend/wocai/cli.py`) is how Copilot changes the
  structure of a project. It writes each call as a file in the folder of
  its stage attempt or turn, and that folder names the author (SPEC §6a).
- There is no Docker, no script worker, no egress proxy, no own LLM loop,
  no model adapter and no API key. Scripts run on this computer with the
  Python of `.venv`, in Windows Job Objects.
- One process (`python -m wocai`) serves the API and the built UI on
  `127.0.0.1:8700`.

Status: part 1 (a working version on Windows) and part 2 (the docs and
the e2e path) are built. Part 3, **the connection at work**, is open: the
probe on a work computer, the changes that its report shows, one demo
workflow. It is TASK-085 in `.docs/todo.md`.

TASK-092 (Copilot's sandbox) is built: each stage and each turn runs in
the sandbox of Copilot CLI. In sandbox mode, Wocai starts only a Copilot
CLI version that is in `TESTED_VERSIONS`
(`backend/wocai/copilot/sandbox.py`). With another version, each stage and
each turn ends with "Sandbox stop (the version)" until `probe-sandbox.ps1`
passes on that computer (`.docs/setup.md`, Part 6).

**To set up Wocai on a computer, or to update a computer after a
`git pull`, follow `.docs/setup.md`.**

**To change how Wocai reads Copilot's output, follow
`.docs/copilot-connection.md`.**

## Before you change anything

1. Read the governing section of `Wocai/SPEC.md` (the design spec; it is
   authoritative).
2. Read `.docs/architecture.md` (the component map, the invariants, the
   known limits).
3. Read the rules below.
4. Read the code that the change touches, and its tests.
5. Write a plan and show it to the user. Start the work only when the user
   approves the plan.

`archive/` (the Req_Extractor pipeline) and `.superpowers/` (the build
ledger) are local folders and not in git. A clone does not have them. You
do not need them: `.docs/conventions.md` and `.docs/todo.md` hold what
matters from them.

## How to run the app

Run the commands in PowerShell. For a first setup on a computer, or after a
`git pull`, do the parts of `.docs/setup.md` in their order: it has the
checks, the results that show a good step, and the problems.

Every command in this file starts in the repo root (the folder with
`setup.ps1`) and ends there. A step that must run in `backend` or
`frontend` uses `Push-Location <folder>; ...; Pop-Location`, or
`npm --prefix frontend run <script>`. If Ctrl+C stops a step between
`Push-Location` and `Pop-Location`, type `Pop-Location` to go back to the
repo root.

1. One time, and after each change of `frontend/` or of the dependencies:
   `.\setup.ps1`. It needs Python 3.12 or later (`py -3`, which chooses the
   newest Python 3, or an existing `.venv` with such a version), Node.js
   20.19+ or 22.12+, and network access to PyPI and npm. Python 3.14.3 and
   Node 24.22.1 were tested at work, and the pinned packages needed no
   change.

   A folder `.libs\node-v<version>-win-x64` (git-ignored) that has `node.exe`
   and `npm.cmd` comes before a Node on `PATH`. Of more than one, the setup
   uses the highest version, and the version check applies to that Node. The
   setup adds the folder to the `PATH` of its process only while npm runs,
   and then restores `PATH`. The user and system `PATH` do not change. For
   npm commands that you type, type this line one time in that window, in
   the repo root: `$env:PATH = "$PWD\.libs\node-v<version>-win-x64;$env:PATH"`.
2. Start: open the repo folder in File Explorer and double-click
   `start.cmd`, or run `.\start.ps1` in PowerShell. Open
   http://localhost:8700. Ctrl+C stops it (within about 3 s). If Windows asks
   to end the batch job, answer `Y`. `start.cmd` runs `start.ps1` in a
   separate console, so a change of VS Code project window does not close it.
   It keeps the final output visible and gives the exit code of `start.ps1`.
   Do not run `start.cmd` in the integrated terminal of VS Code if you need
   the separate console. `$env:WOCAI_PORT = "8710"` before `.\start.ps1`
   changes the port. A double-click does not get a value from a PowerShell
   window.
3. Development: `.\dev.ps1` (the backend only, no UI, on 127.0.0.1:8700),
   then in a second PowerShell window, in the repo root,
   `npm --prefix frontend run dev` (the UI on http://localhost:5173).
   Restart `dev.ps1` after each backend change: there is no auto-reload.
4. If the start stops with `invalid_config`, correct or delete
   `config-copilot\app.json` (the message names the field). Never copy
   `config\app.json` (the main line's) into `config-copilot\`.
5. Copilot CLI must be installed (`winget install GitHub.Copilot` or
   `npm install -g @github/copilot`) and signed in for a real run. The
   tests do not need it. Copilot CLI keeps its sign-in. Wocai needs no
   token copy and no `gh`.

   The sign-in: push **Sign in to Copilot** in Wocai (the Copilot check
   page at the first start, or Settings → Copilot). Wocai starts
   `copilot login --device-code` and shows the URL and the code (SPEC §8).
   The other way is a terminal: `copilot`, then `/login`.

   For a managed account on GitHub.com (the button, or `copilot login
   --device-code` in a terminal):
   open the URL and enter the code in the browser only, type the full
   username with its `_SHORTCODE` part, select **Sign in with your identity
   provider**, finish the company SSO and MFA, and approve Copilot CLI access
   if company policy allows it. The tested account needed no `--host`. For a
   `*.ghe.com` account: `copilot login --host HOSTNAME`.

   A good version check does not prove the sign-in or the right to make model
   requests. Only an Assistant message proves them, and it uses a request.

If a computer refuses unsigned scripts, use
`powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1` (the
same for the other scripts). This changes the policy for that PowerShell
process only. The scripts remove the variable `PSExecutionPolicyPreference`
while Wocai, the probe, pip or npm runs, so these programs do not get `Bypass`.

## How to run the tests

No automated test spends a Copilot request. The tests use the fake Copilot
(`backend/tests/fake_copilot.py`).

1. Backend, all (about 10 minutes):
   `Push-Location backend; ..\.venv\Scripts\python -m pytest -q; Pop-Location`
2. Backend, some files:
   `Push-Location backend; ..\.venv\Scripts\python -m pytest -q tests/test_copilot_events.py tests/test_copilot_runner.py; Pop-Location`
3. Frontend: `npm --prefix frontend test`, then
   `npm --prefix frontend run lint`, then `npm --prefix frontend run build`
   (the build runs the type check `tsc -b` first).
4. Browser suite: `npm --prefix frontend run e2e`. One time before:
   `Push-Location frontend; npx playwright install chromium; Pop-Location`.
   Ports 8701 and 5174 must be free. `npx playwright test` alone finds no
   backend.
5. After a change of an API route, regenerate the schema and the types:
   `Push-Location backend; cmd /c "..\.venv\Scripts\python -m wocai.api.schema > openapi.json"; Pop-Location`,
   then `npm --prefix frontend run gen:api`.
6. Live checks against the real Copilot are manual: `.\probe-copilot.ps1`,
   `.\probe-sandbox.ps1` and one demo workflow (`.docs/copilot-connection.md`,
   Steps 1, 4 and 6).
   Do them only when the user asks: they use Copilot requests.

## Git

- Commit only when the user asks. Never commit to `main`.
- Add files by their paths (`git add <path> ...`). Never use `git add -A`,
  `git add .` or `git commit -a`.
- Keep LF line endings. Never commit `config/`, `config-copilot/`,
  `projects/`, `.libs/`, `copilot-probe-report.md`,
  `copilot-sandbox-report.md` or a probe's temporary folder.

## The map of the docs

| File | What it holds |
|---|---|
| `README.md` | What this branch is, the three commands, the tested Copilot version |
| `Wocai/SPEC.md` | The design spec of this branch (authoritative). §5 a stage through Copilot, §6 the Assistant, §6a the `wocai` command and its exchange, §8 the Copilot settings and the sign-in, §9 the event format, §10 the Windows start, §11 safety and the known limits, §13 the tests |
| `Wocai/USER-GUIDE.md` | The user guide: install, start, the projects, backup, export and import, the probe, the known limits |
| `.docs/setup.md` | The setup procedure for an AI agent: a first setup and an update on a computer, the checks, the Copilot version and the sandbox, the problems |
| `.docs/copilot-connection.md` | From the probe report to working code: the file and the function to change for each result |
| `.docs/architecture.md` | The component map, the on-disk contracts, the invariants, the trust boundaries and known limits, the testing strategy |
| `.docs/todo.md` | The open tasks and bugs (TASK-085 is the connection at work) |
| `.docs/todo_done.md` | The done tasks (TASK-084 is the build of this branch) |
| `.docs/conventions.md` | The house style that the Assistant teaches and the scaffolds follow |
| `.docs/plans/copilot-local-design.md` | The design of this branch, with §17 "Changes after approval" |
| `.docs/plans/copilot-local.md` | The plan of this branch (Tasks 1–11) |
| `.docs/plans/copilot-sandbox-design.md` | The design of TASK-092, Copilot's sandbox (approved 2026-11-09; built, the probe at work is open) |
| `.docs/design-system/` | The visual reference: tokens, the brand book, one guideline per component |
| `.claude/rules/rules.md` | The source of the rules below |
| `.claude/agents/*.md` | The specialist roles; read them as checklists for a kind of work |
| `frontend/README.md` | The npm commands, the structure of `frontend/src`, the browser suite |

The other files in `.docs/plans/` are the plans and exit records of the
main line (Phases 1 to 9). They are history: do not follow their commands
on this branch.

## The rules

The rules below are a copy of `.claude/rules/rules.md`. That file is the
source. When a rule changes, change `.claude/rules/rules.md` first, then
this copy.

### Pre-Production — No Legacy

This project is in active development with no production deployment or users. Therefore:

- **No backward compatibility code.** If a schema, API, or format changes (`canvas.json`, `agent.json`, `app.json`, the history log, the event format of `wocai/copilot/events.py`, the `wocai` command), update all consumers. No fallback paths for old formats. `app.json` is read strictly: an unknown key is an `invalid_config` error, never ignored.
- **No deprecated patterns or "legacy" labels.** If something is replaced, delete the old version entirely.
- **No stale documentation.** Context files must reflect the current implementation, not historical states. Remove outdated references immediately.
- **No dead code.** Unused functions, imports, and types must be deleted, not commented out or left "for later."

### Workflow

Follow this explicit sequence for every task:

**1. Explore**
Load the relevant `.docs/` files and the governing section of `Wocai/SPEC.md`, then read the codebase sections that will be affected.

**2. Plan**
Present a clear implementation plan for user review before writing any code.

**3. Implement**
Start work only after the plan is approved.

**4. Test** (on Windows, in PowerShell; each command starts and ends in the repo root)

- Backend: `Push-Location backend; ..\.venv\Scripts\python -m pytest -q; Pop-Location` (about 10 minutes). It covers the project store on Windows (path safety, junctions, the held-file retry, the history log, watcher reconciliation, `canvas.json` integrity), the Copilot runner and the event module, the sandbox policy, its lists and its stops, the exchange and the `wocai` command, and the script executor (mode off: time limit, output cap, cwd, the Job Object).
- Runtime: drive a real stage and a real Assistant turn with the **fake Copilot** (`backend/tests/fake_copilot.py`, started through `WOCAI_COPILOT_COMMAND`) — including a deliberately crashing script that the "agent" then fixes, to prove self-recovery. A test that lets the fake call `wocai` uses the exchange folder of its attempt or turn, so it needs no app on a port. The tests run in sandbox mode; only the tests of script runs set mode off. The fake proves Wocai's half (the lists, the flags, the exchange, the stops), not the sandbox of Copilot. **No automated test spends a Copilot request.**
- Frontend: `npm --prefix frontend test`, `npm --prefix frontend run lint`, `npm --prefix frontend run build` (it runs `tsc -b`). The browser suite: `npm --prefix frontend run e2e` (the fake Copilot in its policy mode; `npx playwright test` alone finds no backend).
- Live checks against the real Copilot CLI are **manual and explicit** (`probe-copilot.ps1`, `probe-sandbox.ps1`, one demo workflow; `.docs/copilot-connection.md`) — never part of an automated run.
- Until a test exists for a change, say so plainly instead of claiming the change is verified.

**5. Housekeeping**
Update relevant `.docs/` docs if something meaningful changed. Move the task from `todo.md` to `todo_done.md`. If a new system or concept was introduced that doesn't fit an existing doc, ask the user if it's worth creating a new `.docs/` file. When a doc is added or removed, update the `.docs/` folder, the Context Files list in `.claude/CLAUDE.md` and the map of the docs in `AGENTS.md`. **If project scope, stack, or run instructions change, update `.claude/CLAUDE.md` ("What This Project Does" / "How to Run"), `AGENTS.md` and `README.md` to match — they are hand-written docs and won't drift in sync on their own.**

### Missing Setup Data (`{{TODO}}` markers)

When the user makes a request, check whether `.docs/` files or `.claude/CLAUDE.md` contain `{{TODO: ...}}` markers in sections the request depends on (run instructions, repo layout, deployment target, etc.). If a relevant TODO is unfilled, **stop and tell the user which TODO is in the way** — name the file, the section, and what's missing. Do not guess or invent values.

### No Hardcoded User Paths

Use `~`, `$HOME`, `$env:USERPROFILE` or `<repo>`, never absolute paths with a user name. The projects root is `~/Wocai/projects` (`WOCAI_PROJECTS_ROOT`; outside the repo, so Copilot never reads this repo's `AGENTS.md`; resolved one time at start, so every path has one spelling), the config root `<repo>/config-copilot` (`WOCAI_CONFIG_ROOT`), the export area `<repo>/.tmp/exports` (`WOCAI_EXPORTS_ROOT`). Code finds the repo from its own location (`wocai.settings.REPO`), never from a fixed path.

### Agents

Use specialized agents (`.claude/agents/`) for domain-specific tasks. Agents can run in foreground or background. Always tell the user which agent you are invoking and why before launching it. (A GitHub Copilot CLI session has no such agents: it does the work itself and reads the agent files as checklists.)

- **architect** *(read-only)* — component boundaries, data flow, phase sequencing, trade-off calls. Use before any change that crosses component seams.
- **agent-runtime-specialist** — the Copilot runner and the event module, a stage through Copilot (the prompt file, the sandbox policy and its lists, the add-dirs and deny rules of mode off, the stops, the endings), an Assistant turn through Copilot, the exchange and the `wocai` command, time limits, the fake Copilot. Use for anything under SPEC.md §5, §6, §6a, §8.
- **backend-developer** — FastAPI routes, WebSocket hub, project store on Windows, file watcher, history log, the script executor, the PowerShell scripts.
- **frontend-developer** — React Flow canvas, palette, inspector, Assistant chat panel, Runs panel and Console, Files panel, Settings sheet, the Copilot check page.
- **code-reviewer** *(read-only)* — invoke after any non-trivial change; it checks the invariants below as well as ordinary quality.
- **security-expert** *(read-only)* — invoke on anything touching path resolution, the sandbox policy and its lists, the add-dirs and deny rules of mode off, the script executor, the exchange folder, or Copilot's environment and the GitHub tokens in it.

---

### Project-Specific Rules

These derive from `Wocai/SPEC.md`. They are invariants, not preferences — if a change appears to require breaking one, stop and raise it with the user.

### The spec is authoritative

`Wocai/SPEC.md` defines intended behavior. Do not silently deviate from it. If implementation reveals the spec is wrong or under-specified, **say so and propose the amendment** — do not quietly implement something else. Spec changes require the user's explicit approval before code follows. The design of this branch is `.docs/plans/copilot-local-design.md` (with its §17, "Changes after approval"). The design of the sandbox is `.docs/plans/copilot-sandbox-design.md`.

### One AI provider: GitHub Copilot CLI

- Each agent stage attempt and each Assistant turn is one `copilot -p` process, started by the Copilot runner (`wocai/copilot/runner.py`). Wocai has no LLM loop, no model adapter, no API key, no budget, no masking and no compaction. Do not add them back.
- Every flag of a `copilot -p` run is in `copilot_args` (`wocai/copilot/runner.py`). Two other starts of Copilot have their own fixed arguments: the Copilot check (`--version`, `wocai/copilot/check.py`) and the sign-in (`login --device-code`, `wocai/copilot/login.py`). Do not build a Copilot argv anywhere else.
- `wocai/copilot/events.py` (`parse_line`) is the only code that reads a raw Copilot line. To change how Wocai reads Copilot's output, follow `.docs/copilot-connection.md`. `wocai/copilot/login.py` is the only code that reads the output of `copilot login` (SPEC §8): Wocai shows the URL and the code, never writes the code to a log or a file, and never holds a password or a token.
- Copilot changes the structure of a project only through the `wocai` command (`wocai/cli.py`). The command writes a request file into the `calls\` folder of its stage attempt or turn, and the app answers it (the exchange, SPEC §6a). There is no call token and no HTTP route for the command. The folder names the author of each call. A stage attempt gives `finish-stage` and `fail-stage`; a turn gives the twelve tools of the Assistant (thirteen in mode off, with `run-script`).
- Sandbox mode (`defaults.sandbox` in `app.json`; a missing key means on) runs each stage attempt and each turn with `--sandbox` and a policy of its own, in an attempt folder `<config root>\attempts\<random>\` (SPEC §5). If the sandbox cannot start, or a stop finds a fault, the attempt or the turn ends with `copilot_error`. Copilot never runs without the sandbox on purpose. Mode off (`--no-sandbox`) is temporary, for tests only: TASK-094 removes it, with the script runs.

### No worker, no containers

There is no Docker, no script worker and no egress proxy on this branch. The app is one process on `127.0.0.1` (`python -m wocai`, `wocai/__main__.py` `make_server`, the Proactor event loop). Scripts run on this computer with the Python of `<repo>\.venv`. In sandbox mode, a script runs in the sandboxed shell of Copilot, and Wocai's script executor does not run (`sandbox_mode`). In mode off, the script executor runs each script in a Windows Job Object (`wocai/runtime/scripts.py`).

### File-first: state is files

- A project is a folder of human-readable files. **If a file exists, the work it represents is done.** Nothing a human should be able to read lives only in a database or in app memory.
- `canvas.json` holds only what files cannot: node positions, edge wiring, and the node-id → backing-path registry. Never duplicate file content into it.
- An agent's identity (`soul.md`) and every stage's behavior (`rules.md`) live in markdown a human can read, diff and edit directly. One `.md` per object in v1.
- Project folders are portable. Wocai writes **no secret** into them: Wocai holds no API key, and Copilot signs in by itself. Never write a token into a project, a log or a report. (Copilot or a script can still write one: SPEC §11, "Known limits".)

### One write path

Every mutation — UI drag-and-drop, inspector save, a `wocai` call of Copilot (through the exchange folder), watcher-detected disk edit — goes through the same commands into the project store, which writes the file and appends the history entry. Never add a second route that touches disk or mutates state directly. Copilot's own file-tool edits reach the history through the file watcher, with the stage run or the turn as author. The sandbox records of an attempt or a turn (the policy files, `denials.json`, the session file) go through the store too (`store.apply`). Assistant edits and manual edits must be indistinguishable to the history system.

### The project store is the only component that touches disk

It is the migration seam for the future database backend. Its interface is defined by what the rest of the app asks of it, not by folder layout. Any `open()`, `pathlib` write, or `os` filesystem call outside the project store is a bug. The sanctioned exceptions on this branch:

- `wocai.api.static` serves the built frontend from `frontend/dist` (a read of the app's own files, not of project or config state), and `wocai.settings` checks that the folder exists.
- The script executor (`wocai/runtime/scripts.py`), the Copilot runner (`wocai/copilot/runner.py`), the Copilot check (`wocai/copilot/check.py`) and the sign-in (`wocai/copilot/login.py`) start processes. They write no file themselves; what a script or Copilot writes comes back through the file watcher. The runner reads an npm `.cmd` shim of Copilot to find the program that it runs.
- The `wocai` command (`wocai/cli.py`) is a separate process. It reads the files that its `@file` and `--args-file` values name. It writes its request files in the `calls\` folder of its attempt or turn (`WOCAI_CALLS`), and it reads and removes its answer files there. It does not import the store: the file names of the exchange are in `cli.py` and in the store, with a note to keep them equal.

### Path confinement is non-negotiable

- **Wocai's API:** every path in every API call and every `wocai` call is resolved and validated to sit inside the owning project. No `..` traversal, no absolute path, no drive letter, no name that Windows cannot use, no symbolic link or junction (a name-surrogate reparse point) at any component. Validate at the boundary (`store/paths.py`, `store/confined.py`), fail closed.
- **Copilot's lists (sandbox mode):** a stage reads and writes the workspace, the run folder and the attempt's `calls\` and `tmp\`; it reads only `<repo>\.venv`, `<repo>\backend\wocai`, the base Python, the stage's `workflow/<stage>/scripts` folder (when it exists), each input file and upstream output file (not their folders), each output of an earlier stage and each copy of a stage run, the run's `run.json`, `run-report.md` and `run.log`, the folder of each finished stage, the prompt of this attempt and the files of the older attempts of this stage. The working folder of Copilot and, for a stage, the folders above it in the project hold no file that Copilot reads as its own settings (`.git`, `.github`, `.copilot`, `.claude`, `.vscode`, `.mcp.json`, `AGENTS.md`), or the attempt stops. A turn reads and writes `files`, `agents` and its `calls\` and `tmp\`; it reads only `<repo>\.venv`, `<repo>\backend\wocai`, the base Python, `canvas.json`, the `assistant` folder, each `agents\*\agent.json` and each `agents\*\runs`. Every other path is on no list: no access. Wocai lists no denied path (Copilot makes an empty folder for a denied path that does not exist). Every path of the lists is inside the project (with the link check of the store) or is a fixed root: `<repo>\.venv`, `<repo>\backend\wocai`, the base Python or the attempt folder. Any other path fails closed (`wocai/copilot/sandbox.py`).
- **Copilot's folders (mode off, temporary):** a stage's add-dirs are the workspace, the run folder, the stage's `workflow/<stage>/scripts` folder (when it exists) and the folders of the inputs and upstream outputs; its deny rules (absolute paths) are `canvas.json`, the agent's `agent.json`, `history`, the scripts folder, the run's `run.json`, `run-report.md` and `run.log`, and the folder of each input and upstream output. A turn's add-dir is the project folder; its deny rules are `canvas.json`, `history`, `assistant\transcript.jsonl`, `assistant\transcript.md`, `assistant\assistant.log`, `agents\*\agent.json` and `agents\*\runs` (`stage_open` and `turn_open`, in `wocai/copilot/open_mode.py`). Every add-dir and deny path resolves inside the project; a path that leaves it fails closed.
- **What the sandbox gives, and no more:** the operating system enforces the lists for Copilot's shell and every program that it starts. Copilot's file tools are not sandboxed by the operating system: they keep to the lists as a behavior of Copilot. Copilot's host process is not sandboxed, and it uses the network for model calls. The stops detect and limit: a first command can run before most of them. In mode off, `--allow-all-tools` lets Copilot do what the user can (design U7). Do not claim more protection than this (SPEC §11, "Sandbox").

### The canvas never lies

If `canvas.json` references a file that vanished, the node renders in a "missing backing file" state. The app never silently self-repairs, never invents content, never crashes. Files on disk with no node show in the Files panel, marked "Not on canvas" (a file under `files/`) or "Not declared" (a run file that no stage declares). The server is always authoritative; a dropped WebSocket resyncs from it.

### Fail loudly — and only when the stage truly cannot continue

- A crashing script is **a result for Copilot, not a run failure**. Copilot sees the traceback in its shell and is free to fix the script. Inside its workspace and run folder the agent has full freedom: no approval gates, no confirmation prompts.
- A stage attempt fails only on `wocai fail-stage`, an end without `wocai finish-stage`, a Copilot error (also a sandbox stop, which comes before a recorded result), the time limit, or infrastructure breakage (the `ended_by` values of SPEC §5). A failed run halts at its stage, keeps every file produced so far (including failed attempts and the Copilot session files — that trail is the point), and re-runs resume from the failed stage.
- Missing prerequisites stop the run and **name what must run first** (Req_Extractor's rule, generalized). Never fabricate a missing upstream artifact.

### Run-report discipline

Every stage appends its `## Stage <nn> — <date>` section to `runs/<run-id>/run-report.md`. Reports record what was actually done and why — never tuned to match expectations.

### Numbered stages with gaps

Workflow stages are numbered `10-`, `20-`, `30-` … so stages can be inserted later. Reordering renumbers folders. Keep the convention in generated scaffolds, sample projects, and the Assistant's prompt (`wocai/assistant/prompt.py`, `HOUSE_STYLE`).

### Undoability follows the author, not the location

User and Assistant edits are undoable wherever they land on the watcher's surface — including an Assistant fix inside an agent's workspace. Files written **by agent runs** are records of something that happened and are not undoable; runs are deleted explicitly instead. One Assistant turn is one history transaction ("Undo this turn").

### Build in order

The main line built Phases 1 to 9 (SPEC.md §15). This branch has three parts: 1 a working version on Windows, 2 the docs and the e2e path (both built), 3 the connection at work (the user: the probe, the changes it shows, one demo workflow). Do not start new features while part 3 is open, unless the user asks.

### Respect the non-goals of this branch

Not multi-user (the auth seam is built but inert — every API route carries an author identity, always `local`). Not a full sandbox: Copilot runs in the sandbox of Copilot CLI, which does not cover its host process or its file tools (SPEC §11, "Sandbox"), and mode off gives no isolation. Windows only. One AI provider, Copilot CLI, and no MCP server. The Host and Origin guards stay (the user's decision of 2026-10-27).

### `archive/` is read-only reference

`archive/` holds the Req_Extractor pipeline Wocai generalizes. It is local material and not in git, so a clone does not have it. Read it, when it is there, for conventions worth carrying over (stage rules style, run reports, the "stop and name the stage" rule). Never modify it, never extend it, never make Wocai depend on it at runtime. `.docs/conventions.md` holds what Wocai takes from it.
