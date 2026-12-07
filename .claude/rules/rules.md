# Wocai Rules (the `copilot-local` branch)

This file is the source of the rules. `AGENTS.md` (the repo root) holds a
short form of them for GitHub Copilot CLI sessions: instructions only, with
no history, no dates, no task numbers and no reasons, because these confuse
that session (the user's decision of 2026-12-07). When you change a rule
here, make the matching change in `AGENTS.md`, in that short form. Do not
paste this file into `AGENTS.md`.

## Pre-Production — No Legacy

This project is in active development with no production deployment or users. Therefore:

- **No backward compatibility code.** If a schema, API, or format changes (`canvas.json`, `agent.json`, `app.json`, the history log, the event format of `wocai/copilot/events.py`, the `wocai` command), update all consumers. No fallback paths for old formats. `app.json` is read strictly: an unknown key is an `invalid_config` error, never ignored.
- **No deprecated patterns or "legacy" labels.** If something is replaced, delete the old version entirely.
- **No stale documentation.** Context files must reflect the current implementation, not historical states. Remove outdated references immediately.
- **No dead code.** Unused functions, imports, and types must be deleted, not commented out or left "for later."

## Workflow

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

## Missing Setup Data (`{{TODO}}` markers)

When the user makes a request, check whether `.docs/` files or `.claude/CLAUDE.md` contain `{{TODO: ...}}` markers in sections the request depends on (run instructions, repo layout, deployment target, etc.). If a relevant TODO is unfilled, **stop and tell the user which TODO is in the way** — name the file, the section, and what's missing. Do not guess or invent values.

## No Hardcoded User Paths

Use `~`, `$HOME`, `$env:USERPROFILE` or `<repo>`, never absolute paths with a user name. The projects root is `~/Wocai/projects` (`WOCAI_PROJECTS_ROOT`; outside the repo, so Copilot never reads this repo's `AGENTS.md`; resolved one time at start, so every path has one spelling), the config root `<repo>/config-copilot` (`WOCAI_CONFIG_ROOT`), the export area `<repo>/.tmp/exports` (`WOCAI_EXPORTS_ROOT`). Code finds the repo from its own location (`wocai.settings.REPO`), never from a fixed path.

## Agents

Use specialized agents (`.claude/agents/`) for domain-specific tasks. Agents can run in foreground or background. Always tell the user which agent you are invoking and why before launching it. (A GitHub Copilot CLI session has no such agents: it does the work itself and reads the agent files as checklists.)

- **architect** *(read-only)* — component boundaries, data flow, phase sequencing, trade-off calls. Use before any change that crosses component seams.
- **agent-runtime-specialist** — the Copilot runner and the event module, a stage through Copilot (the prompt file, the sandbox policy and its lists, the add-dirs and deny rules of mode off, the stops, the endings), an Assistant turn through Copilot, the exchange and the `wocai` command, time limits, the fake Copilot. Use for anything under SPEC.md §5, §6, §6a, §8.
- **backend-developer** — FastAPI routes, WebSocket hub, project store on Windows, file watcher, history log, the script executor, the PowerShell scripts.
- **frontend-developer** — React Flow canvas, palette, inspector, Assistant chat panel, Runs panel and Console, Files panel, Settings sheet, the Copilot check page.
- **code-reviewer** *(read-only)* — invoke after any non-trivial change; it checks the invariants below as well as ordinary quality.
- **security-expert** *(read-only)* — invoke on anything touching path resolution, the sandbox policy and its lists, the add-dirs and deny rules of mode off, the script executor, the exchange folder, or Copilot's environment and the GitHub tokens in it.

---

# Project-Specific Rules

These derive from `Wocai/SPEC.md`. They are invariants, not preferences — if a change appears to require breaking one, stop and raise it with the user.

## The spec is authoritative

`Wocai/SPEC.md` defines intended behavior. Do not silently deviate from it. If implementation reveals the spec is wrong or under-specified, **say so and propose the amendment** — do not quietly implement something else. Spec changes require the user's explicit approval before code follows. The design of this branch is `.docs/plans/copilot-local-design.md` (with its §17, "Changes after approval"). The design of the sandbox is `.docs/plans/copilot-sandbox-design.md`.

## One AI provider: GitHub Copilot CLI

- Each agent stage attempt and each Assistant turn is one `copilot -p` process, started by the Copilot runner (`wocai/copilot/runner.py`). Wocai has no LLM loop, no model adapter, no API key, no budget, no masking and no compaction. Do not add them back.
- Every flag of a `copilot -p` run is in `copilot_args` (`wocai/copilot/runner.py`). Two other starts of Copilot have their own fixed arguments: the Copilot check (`--version`, `wocai/copilot/check.py`) and the sign-in (`login --device-code`, `wocai/copilot/login.py`). Do not build a Copilot argv anywhere else.
- `wocai/copilot/events.py` (`parse_line`) is the only code that reads a raw Copilot line. To change how Wocai reads Copilot's output, follow `.docs/copilot-connection.md`. `wocai/copilot/login.py` is the only code that reads the output of `copilot login` (SPEC §8): Wocai shows the URL and the code, never writes the code to a log or a file, and never holds a password or a token.
- Copilot changes the structure of a project only through the `wocai` command (`wocai/cli.py`). The command writes a request file into the `calls\` folder of its stage attempt or turn, and the app answers it (the exchange, SPEC §6a). There is no call token and no HTTP route for the command. The folder names the author of each call. A stage attempt gives `finish-stage` and `fail-stage`; a turn gives the twelve tools of the Assistant (thirteen in mode off, with `run-script`).
- Sandbox mode (`defaults.sandbox` in `app.json`; a missing key means on) runs each stage attempt and each turn with `--sandbox` and a policy of its own, in an attempt folder `<config root>\attempts\<random>\` (SPEC §5). If the sandbox cannot start, or a stop finds a fault, the attempt or the turn ends with `copilot_error`. Copilot never runs without the sandbox on purpose. Mode off (`--no-sandbox`) is temporary, for tests only: TASK-094 removes it, with the script runs.

## No worker, no containers

There is no Docker, no script worker and no egress proxy on this branch. The app is one process on `127.0.0.1` (`python -m wocai`, `wocai/__main__.py` `make_server`, the Proactor event loop). Scripts run on this computer with the Python of `<repo>\.venv`. In sandbox mode, a script runs in the sandboxed shell of Copilot, and Wocai's script executor does not run (`sandbox_mode`). In mode off, the script executor runs each script in a Windows Job Object (`wocai/runtime/scripts.py`).

## File-first: state is files

- A project is a folder of human-readable files. **If a file exists, the work it represents is done.** Nothing a human should be able to read lives only in a database or in app memory.
- `canvas.json` holds only what files cannot: node positions, edge wiring, and the node-id → backing-path registry. Never duplicate file content into it.
- An agent's identity (`soul.md`) and every stage's behavior (`rules.md`) live in markdown a human can read, diff and edit directly. One `.md` per object in v1.
- Project folders are portable. Wocai writes **no secret** into them: Wocai holds no API key, and Copilot signs in by itself. Never write a token into a project, a log or a report. (Copilot or a script can still write one: SPEC §11, "Known limits".)

## One write path

Every mutation — UI drag-and-drop, inspector save, a `wocai` call of Copilot (through the exchange folder), watcher-detected disk edit — goes through the same commands into the project store, which writes the file and appends the history entry. Never add a second route that touches disk or mutates state directly. Copilot's own file-tool edits reach the history through the file watcher, with the stage run or the turn as author. The sandbox records of an attempt or a turn (the policy files, `denials.json`, the session file) go through the store too (`store.apply`). Assistant edits and manual edits must be indistinguishable to the history system.

## The project store is the only component that touches disk

It is the migration seam for the future database backend. Its interface is defined by what the rest of the app asks of it, not by folder layout. Any `open()`, `pathlib` write, or `os` filesystem call outside the project store is a bug. The sanctioned exceptions on this branch:

- `wocai.api.static` serves the built frontend from `frontend/dist` (a read of the app's own files, not of project or config state), and `wocai.settings` checks that the folder exists.
- The script executor (`wocai/runtime/scripts.py`), the Copilot runner (`wocai/copilot/runner.py`), the Copilot check (`wocai/copilot/check.py`) and the sign-in (`wocai/copilot/login.py`) start processes. They write no file themselves; what a script or Copilot writes comes back through the file watcher. The runner reads an npm `.cmd` shim of Copilot to find the program that it runs.
- The `wocai` command (`wocai/cli.py`) is a separate process. It reads the files that its `@file` and `--args-file` values name. It writes its request files in the `calls\` folder of its attempt or turn (`WOCAI_CALLS`), and it reads and removes its answer files there. It does not import the store: the file names of the exchange are in `cli.py` and in the store, with a note to keep them equal.

## Path confinement is non-negotiable

- **Wocai's API:** every path in every API call and every `wocai` call is resolved and validated to sit inside the owning project. No `..` traversal, no absolute path, no drive letter, no name that Windows cannot use, no symbolic link or junction (a name-surrogate reparse point) at any component. Validate at the boundary (`store/paths.py`, `store/confined.py`), fail closed.
- **Copilot's lists (sandbox mode):** a stage reads and writes the workspace, the run folder and the attempt's `calls\` and `tmp\`; it reads only `<repo>\.venv`, `<repo>\backend\wocai`, the base Python, the stage's `workflow/<stage>/scripts` folder (when it exists), each input file and upstream output file (not their folders), each output of an earlier stage and each copy of a stage run, the run's `run.json`, `run-report.md` and `run.log`, the folder of each finished stage, the prompt of this attempt and the files of the older attempts of this stage. The working folder of Copilot and, for a stage, the folders above it in the project hold no file that Copilot reads as its own settings (`.git`, `.github`, `.copilot`, `.claude`, `.vscode`, `.mcp.json`, `AGENTS.md`), or the attempt stops. A turn reads and writes `files`, `agents` and its `calls\` and `tmp\`; it reads only `<repo>\.venv`, `<repo>\backend\wocai`, the base Python, `canvas.json`, the `assistant` folder, each `agents\*\agent.json` and each `agents\*\runs`. Every other path is on no list: no access. Wocai lists no denied path (Copilot makes an empty folder for a denied path that does not exist). Every path of the lists is inside the project (with the link check of the store) or is a fixed root: `<repo>\.venv`, `<repo>\backend\wocai`, the base Python or the attempt folder. Any other path fails closed (`wocai/copilot/sandbox.py`).
- **Copilot's folders (mode off, temporary):** a stage's add-dirs are the workspace, the run folder, the stage's `workflow/<stage>/scripts` folder (when it exists) and the folders of the inputs and upstream outputs; its deny rules (absolute paths) are `canvas.json`, the agent's `agent.json`, `history`, the scripts folder, the run's `run.json`, `run-report.md` and `run.log`, and the folder of each input and upstream output. A turn's add-dir is the project folder; its deny rules are `canvas.json`, `history`, `assistant\transcript.jsonl`, `assistant\transcript.md`, `assistant\assistant.log`, `agents\*\agent.json` and `agents\*\runs` (`stage_open` and `turn_open`, in `wocai/copilot/open_mode.py`). Every add-dir and deny path resolves inside the project; a path that leaves it fails closed.
- **What the sandbox gives, and no more:** the operating system enforces the lists for Copilot's shell and every program that it starts. Copilot's file tools are not sandboxed by the operating system: they keep to the lists as a behavior of Copilot. Copilot's host process is not sandboxed, and it uses the network for model calls. The stops detect and limit: a first command can run before most of them. In mode off, `--allow-all-tools` lets Copilot do what the user can (design U7). Do not claim more protection than this (SPEC §11, "Sandbox").

## The canvas never lies

If `canvas.json` references a file that vanished, the node renders in a "missing backing file" state. The app never silently self-repairs, never invents content, never crashes. Files on disk with no node show in the Files panel, marked "Not on canvas" (a file under `files/`) or "Not declared" (a run file that no stage declares). The server is always authoritative; a dropped WebSocket resyncs from it.

## Fail loudly — and only when the stage truly cannot continue

- A crashing script is **a result for Copilot, not a run failure**. Copilot sees the traceback in its shell and is free to fix the script. Inside its workspace and run folder the agent has full freedom: no approval gates, no confirmation prompts.
- A stage attempt fails only on `wocai fail-stage`, an end without `wocai finish-stage`, a Copilot error (also a sandbox stop, which comes before a recorded result), the time limit, or infrastructure breakage (the `ended_by` values of SPEC §5). A failed run halts at its stage, keeps every file produced so far (including failed attempts and the Copilot session files — that trail is the point), and re-runs resume from the failed stage.
- Missing prerequisites stop the run and **name what must run first** (Req_Extractor's rule, generalized). Never fabricate a missing upstream artifact.

## Run-report discipline

Every stage appends its `## Stage <nn> — <date>` section to `runs/<run-id>/run-report.md`. Reports record what was actually done and why — never tuned to match expectations.

## Numbered stages with gaps

Workflow stages are numbered `10-`, `20-`, `30-` … so stages can be inserted later. Reordering renumbers folders. Keep the convention in generated scaffolds, sample projects, and the Assistant's prompt (`wocai/assistant/prompt.py`, `HOUSE_STYLE`).

## Undoability follows the author, not the location

User and Assistant edits are undoable wherever they land on the watcher's surface — including an Assistant fix inside an agent's workspace. Files written **by agent runs** are records of something that happened and are not undoable; runs are deleted explicitly instead. One Assistant turn is one history transaction ("Undo this turn").

## Build in order

The main line built Phases 1 to 9 (SPEC.md §15). This branch has three parts: 1 a working version on Windows, 2 the docs and the e2e path (both built), 3 the connection at work (the user: the probe, the changes it shows, one demo workflow). Do not start new features while part 3 is open, unless the user asks.

## Respect the non-goals of this branch

Not multi-user (the auth seam is built but inert — every API route carries an author identity, always `local`). Not a full sandbox: Copilot runs in the sandbox of Copilot CLI, which does not cover its host process or its file tools (SPEC §11, "Sandbox"), and mode off gives no isolation. Windows only. One AI provider, Copilot CLI, and no MCP server. The Host and Origin guards stay (the user's decision of 2026-10-27).

## `archive/` is read-only reference

`archive/` holds the Req_Extractor pipeline Wocai generalizes. It is local material and not in git, so a clone does not have it. Read it, when it is there, for conventions worth carrying over (stage rules style, run reports, the "stop and name the stage" rule). Never modify it, never extend it, never make Wocai depend on it at runtime. `.docs/conventions.md` holds what Wocai takes from it.
