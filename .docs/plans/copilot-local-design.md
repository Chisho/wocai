# Copilot Local — design

The branch `copilot-local` (from `main` at `7fcee50`). Brainstormed with the
user on 2026-10-27. Status: **approved by the user on 2026-10-27.** The user answered the builder
check on 2026-10-27 (§6, §8.1, §13, §14). Amended on 2026-10-27, after the
approval, for the user's decisions and the rulings of the build: see §17,
"Changes after approval". The text keeps the approved design; a sentence
that a change replaced has an "(amended …)" note.

## 1. Intent

The user must ship Wocai fast to a work setting where:

- the computers are Windows, with no Docker;
- the only AI tool that is allowed is **GitHub Copilot CLI**;
- a Python venv is allowed.

The purpose is a **demo and a test**: the user, and maybe some other
people, test document workflows. For example: put PDFs or Word files on the
canvas, make an agent with two or three stages, run it, read the results.
Nothing out of the ordinary.

So this branch keeps Wocai's interface and file-first model, and replaces
the engine:

- **All AI work runs through Copilot CLI** as a subprocess: each agent stage,
  and each Assistant turn.
- **The app runs natively on Windows** from its own folder, with one venv in
  that folder. No containers.
- **Safety is simplified**, because this is a demo (the user, 2026-10-27).

`main` does not change. The branch is a separate product line; it is not
merged back.

## 2. Goals

1. A tester gets the folder, runs one setup script, runs one start script,
   opens `http://localhost:8700`, and can build and run a document workflow.
2. An agent stage is done by Copilot CLI in the agent's workspace, with the
   stage's `rules.md` as its job. The declared outputs are checked, the run
   report is written, and the Outputs show on the canvas, as now.
3. The Assistant panel works through Copilot CLI. It adds agents and stages,
   writes `soul.md` and `rules.md`, wires nodes, puts files on the canvas and
   starts runs. "Undo this turn" removes the full turn in one step.
4. Every Assistant change goes through the app's write path, so history and
   undo work.

## 3. Non-goals

- Feature parity with `main`. A feature that is difficult with Copilot CLI
  can go away.
- Isolation of agent work: no worker container, no network proxy, no Linux
  link checks.
- Token budgets, costs, cache rates, masking, compaction, prompt caching.
- Other AI providers. Copilot CLI is the only one.
- An MCP server (MCP can be blocked in the target setting). The `wocai`
  command (§7) is the only integration.
- More than one user. Remote access. Linux or macOS support.

## 4. Anti-goals (a failure even if it works)

- A test that spends Copilot requests. Tests use a fake Copilot (§12).
- A run or a turn that hangs because Copilot waits for a person.
- A tester who needs Docker, admin rights, or API keys.
- A change on `main`.
- Dead code: code that only the removed engine used stays on the branch.

## 5. Decisions (the user's)

| # | Decision |
|---|---|
| U1 | A separate git branch; `main` stays as it is. |
| U2 | Windows only. One Python venv in the app folder. No Docker. |
| U3 | Agent stages run through Copilot CLI. |
| U4 | Assistant turns run through Copilot CLI. |
| U5 | Wocai's own tool loop, model adapter, keys, masking, compaction and token economy go away. |
| U6 | The `wocai` shell command is the only way Copilot changes the structure of a project. No MCP server. |
| U7 | Copilot's own limits (`--add-dir`, deny rules) are the only protection of agent work. The user accepts this for a demo. |
| U8 | Security is simplified: the worker container, the proxy, the Linux link checks and the key scan go away. (Amended 2026-10-27, the user's decision: the Host and Origin guards stay; the approved text said that they go. See §17.) |
| U9 | One shared venv (the app's venv) with a fixed list of document packages. The per-project environments, the Environment panel and Sync go away. |
| U10 | What stays, changes and goes in the interface, as listed in §9. |
| U11 | The Assistant design of §8 (chat memory in the prompt, direct file edits plus `wocai` commands, no memory files). |

## 6. How it runs on Windows

**Prerequisites:** Python 3.12, Node (only to build the UI), Copilot CLI,
logged in (`copilot` once, or a token in `COPILOT_GITHUB_TOKEN`), and
Git if the tester gets the folder by clone. The work machines can download
Python and Node packages directly, through a general company proxy (the
user, 2026-10-27), so `setup.ps1` installs from PyPI and npm; pip and npm
use the proxy settings of the machine. How Copilot CLI is installed there
(npm or winget) is not known, so the runner supports both.

**`setup.ps1`** (in the repo root):

- makes `.venv` with Python 3.12;
- installs the backend (from a lock file; with no Linux-only packages) and
  the document packages from `requirements-docs.txt`: at least `pypdf`,
  `python-docx`, `openpyxl`, `pandas`;
- installs the `wocai` command into `.venv\Scripts`;
- runs `npm ci` and `npm run build` in `frontend/`;
- checks that `copilot` is found and prints its version.

Running it again updates everything. It needs no admin rights.

The `wocai` command calls the local app directly, never through a proxy
that `HTTP_PROXY` names (my call, from the builder check: company machines
often set it).

**`start.ps1`:** starts the backend with the venv's Python on
`127.0.0.1:8700`, and the backend serves `frontend/dist`. It must not use
uvicorn `--reload` or `--workers`: on Windows those choose the selector
event loop, which cannot start subprocesses. The backend uses the Proactor
loop.

**Default folders** (relative to the repo root, can be changed with the
existing `WOCAI_*` variables): `projects/`, `config/`, and a temporary folder
for exports under the repo (git-ignored). (Amended 2026-10-27, ruling R23:
the config folder is `config-copilot/`, not `config/`; amended 2026-10-28,
ruling R34: the projects folder is `<user home>/Wocai/projects/`, outside
the repo; see §17.)

**Development:** a second script, or documented commands, for the backend
plus `npm run dev` on 5173, as now.

**"Open in VS Code"** links become `vscode://file/<drive>:/…` links to the
local folder.

## 7. The `wocai` command

A console script in the backend package (for example `wocai.cli`). It sends
one HTTP request to the local app per call, prints JSON, and exits with 0 on
success and a non-zero code with the app's error message on a refusal.
`wocai --help` and `wocai <command> --help` describe each command.

It reads its context from the environment that Wocai gives the Copilot
process:

- `WOCAI_URL` — the app's address;
- `WOCAI_PROJECT` — the project;
- `WOCAI_TOKEN` — a secret that the app makes for one stage attempt or one
  Assistant turn, valid only while that attempt or turn is live.

The app maps the token to its author: the stage attempt, or the Assistant
turn (`Author(kind="assistant", id=<turn id>)`). A request with no token is
the user (the UI), as now. Only the localhost bind protects the API (U8).
(Amended 2026-10-27: the Host and Origin guards protect it too; see §17.)

**Stage commands** (only with a stage token):

- `wocai finish-stage --output <path> … --report <text>` — the same checks
  as today's `finish_stage` (each output in the run folder and present).
  (As built: the option is `--outputs`, one for each file, and no output is
  required, ruling R18; see §17.)
- `wocai fail-stage --tried <text> --needed <text>`.

**Assistant commands** (only with a turn token). They match today's
Assistant toolset, without the tools that Copilot does with its own file
tools (`read_file`, `write_file`, `list_files`) and without the removed
parts (`remember`, `forget`, `sync_environment`):

`get-canvas` (a summary of the project), `add-node`, `update-node`,
`remove-node`, `connect`, `disconnect`, `move-node`, `start-run` (agent or
one stage), `resume-run`, `wait-for-run`, `get-run-status`, `run-script`.
Each one calls the same store command or run-manager method as the tool
does today. The exact arguments are the builder's (§13). (Amended
2026-11-06: `delete-stage` is a thirteenth command; see §17.)

## 8. Copilot runs

### 8.1 One Copilot runner

One module starts Copilot for both uses. It:

- finds the executable: a path in Settings, else `copilot` on `PATH`. On
  Windows, `copilot` can be an npm `.cmd` shim; the runner must not pass the
  prompt through cmd.exe (quoting and the 8,191-character limit). It writes
  the prompt to a file and passes a short `-p` text that tells Copilot to
  read that file and do it. It works with both install forms: the npm
  `.cmd` shim and the `winget` executable;
- passes `-p`, `--output-format json`, `--no-ask-user`, `--no-color`,
  `--model <model>`, `--add-dir` for each allowed folder, `--allow-all-tools`
  with `--deny-tool` rules, and `--share <file>`;
- sets the working folder and the environment: `WOCAI_*` (§7), and `PATH`
  with `.venv\Scripts` first, so `python` and `wocai` are the venv's;
- reads the JSON lines while they arrive and gives each event to its user
  (the run log, or the Assistant panel). An event type it does not know is
  kept as one raw line, never an error;
- stops the full process tree on a cancel, a stop or the time limit (a Job
  Object, or `taskkill /T /F`).

The documentation does not define the JSON events, the exit codes of `-p`,
or the usage report. The work setting has a Copilot **Enterprise** account,
with company rules that only a work machine shows. So (the user,
2026-10-27): **build what can be built without the real Copilot CLI; the
user finishes the connection at work.** That gives these rules:

- **The event format is in one place.** One small module turns Copilot's
  JSON lines into Wocai's events (a step, a command, a message, the final
  message, an error). It is written from the documentation and public
  examples, and it is easy to change. An unknown event is kept as a raw
  line. If no final message can be found, the reply is the text of the last
  message event.
- **The flags are in one place**, so that a flag that the company blocks can
  be removed or changed in one line.
- **A probe script, `probe-copilot.ps1`**, ships with the branch. The user
  runs it on a work machine. It uses a few requests, in a temporary folder,
  and writes one report file: the Copilot version; the event types and
  fields of a short `-p` run in JSON; the final message; the exit codes for
  success, a bad flag and an interrupt; whether `--add-dir` limits a write
  outside the folder; whether `--deny-tool write(<path>)` stops a write,
  with and without a pattern; whether `--share` and `--model` work; how a
  missing login shows. The user (or the next session) uses the report to
  change the event module and the flags.
- **The fake Copilot** (§12) uses the event format of the event module.

### 8.2 An agent stage

This replaces `_run_stage` in `runtime/runs.py` (the rest of the run
manager stays: run folders, `run.json`, reports, resume, stage runs, cancel,
stop).

- **The prompt file** has what `build_stage_context` gives today, as
  Markdown: the soul, the stage's `rules.md`, the manifest (the inputs, the
  upstream outputs, the earlier stages' results, the deliverables, the
  run-folder and workspace files, the stage scripts, the stage-run source),
  the previous attempt on a resume, and how to finish: call
  `wocai finish-stage` or `wocai fail-stage`. It is saved in the run folder
  (a record of what the stage was told).
- **The working folder** is the agent's workspace. `--add-dir`: the
  workspace, the run folder, and the folders of the inputs and the upstream
  outputs. Copilot cannot tell read from write per folder; that is accepted
  (U7). (Amended 2026-10-27, ruling R19: also the stage's
  `workflow/<stage>/scripts` folder when it exists, and deny rules with
  absolute paths; see §17.)
- **The model** is the agent's `model` (§9.1), else the Settings default.
- **The live view:** each event becomes a line in `run.log`, in the existing
  line forms where they fit (tool calls, command output, messages), so the
  Console shows the work.
- **The trail:** `--share` writes Copilot's full session as a Markdown file
  next to the stage's report section in the run folder.
- **The end:**
  - `finish-stage` was accepted → the stage is done with those outputs and
    that report, as now.
  - `fail-stage` → the stage fails, as now.
  - Copilot ended with neither → the stage fails, with the reason that
    Copilot ended without `finish-stage` (a new `ended_by` value, and its
    message names the last Copilot message).
  - Copilot exited with an error → `copilot_error`, with its message (it
    replaces `model_error`).
  - The time limit passed → Wocai stops the process tree; `time_limit`.
- **Script runs** (`kind: "script"`) run as a local subprocess of the venv's
  Python, with the run folder as the working folder (amended 2026-10-27,
  ruling R12: "in the workspace" was loose wording; the cwd stays the run
  folder, as on the main line), with the existing time limit and output
  caps, and the same `stdout.txt` and `stderr.txt`.

### 8.3 An Assistant turn

This replaces the Assistant's model loop in `assistant/service.py`. The
transcript store, the turn records, the changelog and placement stay.

- **The prompt file:** the Assistant's instructions (today's `prompt.py`,
  changed for Copilot: the `wocai` commands, the conventions of
  `.docs/conventions.md`, numbered stages with gaps); a summary of the
  project (agents, stages, nodes, wires, the last runs); the last chat
  messages of this project; the user's message; the paths of the attached
  files.
- **The working folder** is the project folder. `--add-dir`: the project
  folder.
- **Deny rules** forbid direct writes to `canvas.json`, `agent.json`,
  `history/` and `runs/`. If the probe shows that Copilot does not enforce
  them, nothing breaks: the watcher records such an edit as part of the
  turn, and "Undo this turn" removes it. The Assistant's instructions also
  say not to edit those files.
- **Direct edits:** Copilot edits `soul.md`, `rules.md`, scripts and other
  text files with its own tools. While a turn is live, the file watcher
  records each edit in the project with the turn's author (a
  `live_turn_for(project)` hook, like `live_run_for` for runs). At the end of
  the turn, the project is reconciled once, as a run does.
- **Commands:** each `wocai` command of the turn has the turn's author.
- **Undo:** "Undo this turn" uses the existing `turn_range` / `undo_turn`,
  which select entries by author. So it removes the edits and the commands
  in one step.
- **The live view:** the panel shows the current step from the events (the
  working spark stays). The reply is Copilot's final message. The list of
  changes in the turn record comes from the turn's history entries.
- **Stop** stops the process tree. A turn has a time limit (Settings).
- **During a live turn,** the UI's refusals stay (rename, delete, undo of the
  project), but the turn's own `wocai` calls are not refused by them.
- **Who wrote a file** when a turn and a run are live at the same time (my
  call, from the builder check): the watcher cannot tell which process
  wrote a file, so the rule is by place. A write under the workspace or the
  run folder of an agent with a live run belongs to the run (as now). Any
  other write in the project during a live turn belongs to the turn. To keep
  this true, the Assistant's instructions say: do not edit the workspace of
  an agent while it runs; and a stage's Copilot gets deny rules for writes
  outside its workspace and run folder (if the probe shows that path
  patterns do not work, the place rule stays and the limit is recorded). Known limit: an edit that the user makes in VS Code during
  a turn is recorded as part of the turn.

## 9. The interface and the settings

### 9.1 What changes

- **Agent settings:** `model` stays as a free text field ("Copilot model",
  for example `claude-sonnet-4.5`, `gpt-5`, `auto`; empty = the default).
  `budgets` is replaced by `time_limit_minutes` (empty = the default).
- **Settings** has one Copilot section: the path to `copilot` (optional),
  the default model for agents, the model for the Assistant, the default
  stage time limit (20 minutes), the turn time limit, and "Check Copilot"
  (runs `copilot --version`, and a login check that spends no request if
  the probe finds one; until then, the check shows the version only). Appearance, History and the script limits stay.
- **First run:** in place of the model setup screen, a check page when
  `copilot` is not found or not logged in, with the steps to fix it.
- **The Console** shows the stage's Copilot events (§8.2).
- **The Runs panel** shows each stage's time and how it ended; no tokens,
  no cost.
- **The Assistant panel** keeps the message box, attachments, the working
  spark, the reply, "Undo this turn" and Stop. The turn footer shows the
  time only.

### 9.2 What stays

The canvas, the agent node with its stages and output template, the
Palette, the Inspector, the Files panel with import, the file windows, the
Markdown viewer, Save a copy, history and undo, the Runs panel, the Console,
run reports, stage runs, resume, export and import of a project, pinned
projects, themes and accents.

### 9.3 What goes

The context meter, cost, cache rate and prices; the model and key settings;
masking and compaction settings; the model picker in the message box; the
Memory drawer and both memory files; the Environment panel and Sync; the
setup screen for models.

## 10. What is deleted (from the code survey of 2026-10-27)

- **Docker:** `Dockerfile`, both compose files, `docker/egress/`,
  `.dockerignore`, and the Docker start of the e2e suite.
- **The worker:** `wocai/worker/` and `runtime/worker_client.py` (keep or
  move what `ScriptLimits` and `ScriptResult` need).
- **Per-project environments:** `runtime/environment.py`,
  `store/commands/environment.py`, the `environment/` scaffold, the
  Environment panel and its store, and every `ensure_ready()` call.
- **The model engine:** `wocai/models/`, `runtime/loop.py`, `masking.py`,
  `compaction.py`, `runtime/tools.py` (the agent toolset), `scope.py`, the
  reasoning, budget and spend parts of `runs.py`, `runstate.py` and
  `report.py`, the model, key, price, masking and compaction parts of
  `store/config.py` and `api/config.py`, `store/keyscan.py` (and the export
  key scan), the Assistant toolset's model parts, the usage fields of the
  transcript.
- **Guards:** the Host and Origin guards. The bind to `127.0.0.1` stays.
  (Amended 2026-10-27, the user's decision: the guards are not deleted; see
  §17.)
- **The frontend parts** of §9.3, and `api/generated.ts` is generated again.
- **Tests** of every deleted part, and the tests that need Linux (the
  worker, the link race, symlinks, FIFOs, hard links).

**Projects from `main`** (my call, from the builder check): the branch does
not open or import them, and has no conversion. Its `agent.json` has no
`budgets`, and its project export gets a new format version, so the two
product lines refuse each other's exports with a clear message.

## 11. The store on Windows

`store/confined.py` and the same pattern in `store/store.py`,
`store/commands/files.py` and `store/export.py` use calls that exist only on
Linux (`O_NOFOLLOW`, `dir_fd`, `fchmod`). They become **path-based**: every
path is resolved under the project and refused if it has `..`, is absolute,
has a drive letter, or has a name that Windows cannot use (the existing
checks in `store/paths.py` stay). A link or junction in a project path is
refused with a simple check (no race protection, U8). Writes stay atomic
(a temporary file and `os.replace`), with a short retry when Windows
refuses `os.replace` because another program holds the file open. The
watcher needs no change (native events on NTFS).

## 12. Tests

- **The backend suite runs on Windows** with the venv's `pytest`, and spends
  no Copilot request.
- **A fake Copilot:** a small Python program that the runner can start in
  place of `copilot`. A test gives it a script of actions: write a file, run
  a shell command, call `wocai finish-stage` or `fail-stage`, crash, hang,
  print events in the format of the event module (§8.1). The stage and turn integration tests
  use it, including a crashing script that the "agent" then fixes, and a
  hang that the time limit stops.
- **Kept:** the store, history, undo, watcher, runs, reports, stage runs,
  export, import, and API tests that do not depend on removed parts, made to
  run on Windows.
- **The `wocai` command:** each command against a test app.
- **Frontend:** `npm test`; the removed parts' tests go.
- **e2e:** one Playwright happy path against a native backend with the
  fake Copilot: drop an input, add an agent, run, the Output appears.
- A live check against the real Copilot CLI is manual and explicit: the
  user runs `probe-copilot.ps1` and one demo workflow on a work machine.

## 13. Left to the builder

- Module names and layout (for example `wocai/copilot/`, `wocai/cli.py`).
- The exact arguments of each `wocai` command, and its JSON output.
- How many chat messages go into the Assistant's prompt.
- The exact text of the prompt files.
- The order of the work inside each part of §16.
- How the lock file is made for Windows.

## 14. Docs on the branch

The project rule "no stale docs" applies on the branch. `Wocai/SPEC.md`,
`Wocai/USER-GUIDE.md`, `.docs/architecture.md` and `.claude/CLAUDE.md` are
changed to describe the branch: the sections about the removed parts are
deleted, and the sections about Copilot, the `wocai` command, the Windows
setup and the simplified safety are written. `.claude/rules/rules.md` gets
the changed invariants: path confinement applies to Wocai's API, not to
Copilot's work (U7); no worker; one AI provider.

**Documentation and Copilot instructions** (the user, 2026-10-27: "document
everything and include instructions for Copilot when needed"). At work, the
user continues the work with Copilot CLI, not Claude Code. So the branch
also gets:

- `AGENTS.md` in the repo root (Copilot CLI reads it): what the project is,
  how to run it and test it on Windows, the rules of `.claude/rules/rules.md`
  that apply on the branch, and where the docs are. It names `.claude/` as
  the source, so the two do not drift;
- `.docs/copilot-connection.md`: how to read the report of
  `probe-copilot.ps1`, and step by step how to change the event module, the
  flags and the fake Copilot to agree with it, written so that a Copilot
  CLI session can follow it;
- each new module gets a module docstring that says what it does and which
  section of the SPEC it implements, as the code does now.

The user approved on 2026-10-27 that the approval of this design is also
the approval of these SPEC changes on the branch; there is no separate
change-request review. The docs are updated in the second part of the
work (§16), before the branch goes to testers.

## 15. Risks

- **The probe can show a missing feature** on the work machine. For
  example, the company blocks a flag, or Copilot gives no final message in
  JSON. The event module and the flag list are the places to change; a
  larger gap comes back to a design decision.
- **Copilot's speed and quality** decide how good the demo is; Wocai cannot
  change them. The prompt files are the place to tune.
- **Requests:** each stage and each turn uses the tester's Copilot requests.
- **A Copilot update** can change its flags or events. `setup.ps1` prints
  the version; the README names the version that was probed.

## 16. Order of the work (the user, 2026-10-27)

1. **A working version on Windows:** the native start, the store on
   Windows, the deletions, the Copilot runner and the event module, stages
   and Assistant turns through Copilot, the `wocai` command, the interface
   changes, `setup.ps1`, `start.ps1`, `probe-copilot.ps1`, and the backend
   and frontend tests with the fake Copilot, all green on Windows.
2. **The docs and the e2e path:** the SPEC, USER-GUIDE, architecture,
   CLAUDE.md and rules updates of §14, and the Playwright happy path, before
   the branch goes to testers.
3. **The connection at work (the user):** `probe-copilot.ps1` on a work
   machine, the changes to the event module and the flags that its report
   shows, and one demo workflow.

## 17. Changes after approval (2026-10-27)

The user's decisions and the rulings of the build changed these points of
the approved design. The rulings are in the ledger of the build
(`.superpowers/sdd/copilot-local/progress.md`). `Wocai/SPEC.md` describes
the result.

- **The Host and Origin guards stay** (the user's decision, 2026-10-27;
  U8, §7, §10). Without them, any web page in the browser can start an
  Assistant turn on `127.0.0.1`, and Copilot runs shell commands.
  `api/guard.py`, the guard middleware in `main.py` and
  `test_origin_guard.py` stay.
- **Script arguments: at most 32,000 characters in total** (the user's
  decision, 2026-10-27). The main line allowed 65,536, which is more than
  the Windows command line of 32,767 characters.
- **R12: a script's working folder is the run folder** (§8.2).
- **R18: `finish_stage` needs no output.** `outputs` is optional; a
  missing value is no file. The main line's `finish_stage` accepted an
  empty list too, and a stage run must be able to report a stage that
  declared no result (§7).
- **R19: the add-dirs and deny rules of a stage** (§8.2): the workspace,
  the run folder, the stage's `workflow/<stage>/scripts` folder when it
  exists, and the folders of the inputs and upstream outputs. The deny
  rules are absolute paths: `canvas.json`, the agent's `agent.json`,
  `history`, and the scripts folder (the attached scripts are read-only to
  the agent).
- **R23: `config-copilot/` and a strict `app.json`** (§6). The default
  config root is `<repo>/config-copilot/` (git-ignored), so that the main
  line and this branch do not share one config folder on one computer
  (the main line's `config/app.json` holds keys that this branch refuses).
  `WOCAI_CONFIG_ROOT` changes it. `app.json` is read strictly: an unknown
  key stops the start with `invalid_config` (409), which names the file and
  the field. `setup.ps1` never copies `config/` into `config-copilot/`.
- **R29: a clean stop.** `python -m wocai` stops within 3 s
  (`timeout_graceful_shutdown=3` in `make_server`, `wocai/__main__.py`),
  also with an open browser tab, as on the main line (BUG-007).
- **R34: the final fix round** (2026-10-28). The default projects root is
  `<user home>/Wocai/projects/`, outside the git work tree of the repo, so
  Copilot CLI does not load the developers' `AGENTS.md` (or `.mcp.json`) in
  a stage or a turn; the app makes it at start and resolves it one time,
  so every path has one spelling. A stage also denies writes to its run's
  `run.json`, `run-report.md` and `run.log` and to each folder that it
  only reads (the inputs, the upstream runs), and fails with a message that
  names a missing workspace before Copilot starts; each attempt has its own
  report draft (`report-<n>.md`). Copilot's environment and a script's get
  `VIRTUAL_ENV`, `PYTHONDONTWRITEBYTECODE=1` and `PIP_NO_INDEX=1`, and the
  prompts say never to run pip. A model text that starts with "-" or holds
  whitespace is refused. A turn is told its time limit, waits at most 10 s
  for its `wocai` calls in flight, and reads back `interrupted` when the
  app stops. `GET /api/copilot/check` became a POST. The probe has section
  8.9 (a path with a space and parentheses), section 20 (an `AGENTS.md` in
  a git folder) and items 19.25 and 19.26.
- **`delete-stage` (BUG-050, the user's decision, 2026-11-06).** A thirteenth
  command of a turn token. It deletes a stage by agent and folder, with the
  `DeleteStage` command of the DELETE route, because a stage folder with no
  node still runs and `remove-node` needs a node id. A stage token does not
  get it. `get-canvas` marks a folder with no node.
- **Python 3.12 or later, and a portable Node (TASK-088, the user's decision,
  2026-11-06).** This replaces "Python 3.12" in §5 and §6. `setup.ps1` uses
  `py -3` for the version check and for the environment, and accepts an
  existing `.venv` with Python 3.12 or later. A folder
  `<repo>\.libs\node-v<version>-win-x64` with `node.exe` and `npm.cmd` comes
  before a Node on `PATH`. Of more than one, the setup uses the highest
  version (compared as numbers), and the version check applies to that Node.
  The setup adds the folder to the `PATH` of its process only while npm runs,
  and a `finally` block restores `PATH`. The user and system `PATH` do not
  change. `.libs/` is git-ignored. The probe looks for the version of its own
  Python, not for a fixed version. Python 3.14.3 and Node 24.22.1 were tested
  at work, and the pinned packages needed no change.
- **Exact names and the stage folder rows (BUG-052, BUG-053, the user's
  decision, 2026-11-06).** A project id, an agent name and a stage folder in a
  structural call must be the exact name on disk, and so must a run id and
  each existing component of a node's path. `RepointNode` keeps an agent node
  on an agent folder path, a stage node on a stage folder path of its parent,
  and an input or script node where such a node can be. A folder with no node has a row on the agent node, with "Add to
  canvas" (`PlaceStage`) and delete. An agent folder with no node has the "Not
  on canvas" dot in the Files panel. `start-run` still accepts that agent by
  name.
