# Architecture

**Wocai (Work Canvas AI)** — a portable, file-first visual agent workbench.
Authoritative design source: [Wocai/SPEC.md](../Wocai/SPEC.md). This document
records the architecture of the **`copilot-local` branch** as it stands, and
is updated as code lands; where the implementation does not exist yet, that
is stated explicitly rather than invented.

**Status (2026-10-27).** The branch `copilot-local` (from `main` at
`7fcee50`) runs Wocai natively on Windows, with GitHub Copilot CLI as the
only AI. Design: [`.docs/plans/copilot-local-design.md`](plans/copilot-local-design.md)
(approved 2026-10-27, with its amendments of the same day); plan:
[`.docs/plans/copilot-local.md`](plans/copilot-local.md). Part 1 of the
work (a working version on Windows) and part 2 (the docs and the e2e path)
are built. Part 3, the connection at work, is the user's: run
`probe-copilot.ps1` on a work machine, change the event module and the
flags as its report shows, and run one demo workflow.

What the branch removed from the main line: Docker and the compose files,
the script worker container and the egress proxy, the per-project uv
environments, the model manager (`wocai/models/`) with its keys and its
connection test, Wocai's own tool loop (`runtime/loop.py`), the agent
toolset and its scope gate, masking, compaction and prompt caching, token
budgets and spend, the context meter, the Assistant's memory files and
`remember`/`forget`, the key scan of an export, and redaction. No module of
these parts is left on the branch.

What it keeps from the main line: the canvas and the compound agent node
with its stages and output template, the project store and its history log,
undo and redo, the file watcher, run folders, `run.json`, reports, resume,
stage runs, script runs, Save a copy, export and import of a project, the
Files, Console, Runs and History panels, the file windows, the Markdown
viewer, pinned projects, themes and accents, and the Host and Origin guards
(the user's decision of 2026-10-27).

What it adds: `wocai/copilot/` (the Copilot runner, the event module, the
exchange of the `wocai` command, the Copilot check, the stage through
Copilot), `wocai/cli.py` (the `wocai` command), `store/attempts.py` (the
folder of each stage attempt and each turn), a local script
executor with Windows Job Objects (`runtime/scripts.py`), the Copilot
settings, the PowerShell scripts (`setup.ps1`, `start.ps1`, `dev.ps1`,
`probe-copilot.ps1`), `start.cmd`, and a fake Copilot for the tests
(`backend/tests/fake_copilot.py`).

Tests on Windows (2026-10-27): backend **1825 passed** (`cd backend;
..\.venv\Scripts\python -m pytest -q`, about 10 minutes); frontend **1244
tests** (`npm test`), `npx tsc -b` and `npm run lint` clean; the browser
suite (`npm run e2e`) **18 tests in five specs**. No test spends a Copilot
request.

**Open, and said plainly:** the event format of `copilot -p
--output-format json`, its exit codes, the effect of the deny rules and
whether Copilot reads an image named in the prompt are not known until the
probe runs on a work machine. The sign-in button (TASK-095, SPEC §8) reads
the measured first line of `copilot login --device-code`; what Copilot
prints at the end and its exit code at success are not measured (the
design takes 0 as success). The check reads the stored account, but it does
not prove that the token works. See "Known limits" under "Trust
boundaries".

---

## Directory Layout

### Repository

`archive/` still holds its own subtree unchanged from before implementation
(`CLAUDE.md`, `extractor/`, `docs/`, `work/`, `tools/` — read-only reference,
never modified, and git-ignored on this branch).

```
.
├── Wocai/
│   ├── SPEC.md              # the approved design spec of this branch — authoritative (amended 2026-10-27)
│   └── USER-GUIDE.md        # the user documentation
├── README.md                # what this branch is, the three commands, the tested Copilot CLI version
├── AGENTS.md                # instructions for a GitHub Copilot CLI session: its tasks, commands, a short form of the rules, the docs map
├── setup.ps1                # prepare the computer: checks Python 3.12 or later and Node.js (a portable Node
│                            #   in .libs/ comes before PATH, on PATH only while npm runs), makes .venv, pip installs
│                            #   backend/requirements.txt + requirements-docs.txt + the backend (editable, so
│                            #   .venv\Scripts\wocai.exe exists), npm ci + npm run build, shows copilot --version
├── start.ps1                # start the app: .venv\Scripts\python -m wocai, on 127.0.0.1:8700 (WOCAI_PORT)
├── start.cmd                # the normal start, a double-click: start.ps1 through powershell.exe -NoProfile
│                            #   -ExecutionPolicy Bypass -File, in its own console; pause, then its exit code. CRLF
├── dev.ps1                  # start the backend only (WOCAI_STATIC_ROOT empty), for `npm run dev` on 5173
├── probe-copilot.ps1        # asks first, then runs probe_copilot.py: about 23 Copilot runs on a work machine
├── probe_copilot.py         # the probe: uses Wocai's own copilot_args, runner, Job Object and parse_line;
│                            #   writes copilot-probe-report.md (git-ignored) with numbered sections and a checklist
├── probe-sandbox.ps1        # asks first, then runs probe_sandbox.py: 3 sandboxed Copilot runs (sandbox design §11, Part A)
├── probe_sandbox.py         # the sandbox probe: a project in the projects root, three runs through run_with_grant
│                            #   (A1 a script in the shell tries what the sandbox must refuse or allow, A2 the file
│                            #   tools, A3 planted files); writes copilot-sandbox-report.md (git-ignored), GO or NO-GO
├── requirements-docs.txt    # the document packages of the scripts (pypdf, python-docx, openpyxl, pandas), pinned
├── projects/                # git-ignored; not the default projects root (that is <user home>/Wocai/projects,
│                            #   outside the repo, so Copilot does not read this repo's AGENTS.md)
├── config-copilot/          # the default config root (git-ignored): app.json, users/<author id>/
├── config/                  # the config folder of the main line (git-ignored); this branch never reads it
├── .tmp/exports/            # the default export area (git-ignored)
├── .venv/                   # the one venv, Python 3.12 or later (git-ignored)
├── .libs/                   # an optional portable Node, node-v<version>-win-x64/ (git-ignored)
├── archive/                 # Req_Extractor, the pipeline Wocai generalizes — READ-ONLY reference
├── .docs/                   # architecture, copilot-connection, todo, todo_done, conventions, plans/, design-system/
│   ├── plans/                 # one plan per build phase + exit records; copilot-local-design.md, copilot-local.md
│   └── design-system/         # the visual reference: brand book, tokens, component guidelines (the source of
│                              #   frontend/src/design/tokens.css)
├── backend/
│   ├── pyproject.toml       # the package; console scripts `wocai` (wocai.cli:main) and `wocai-server`
│   │                        #   (wocai.__main__:main); the `dev` extra (pytest, …)
│   ├── requirements.txt     # the pinned dependencies, `uv pip compile … --python-platform windows
│   │                        #   --python-version 3.12` (its header gives the command)
│   ├── openapi.json         # generated by api/schema.py; frontend/src/api/generated.ts is generated from it
│   ├── wocai/
│   │   ├── __init__.py
│   │   ├── __main__.py      # `python -m wocai`: make_server(app, port) — 127.0.0.1, the Proactor event loop
│   │   │                    #   policy, loop="asyncio", timeout_graceful_shutdown=3 (BUG-007, R29); no --reload,
│   │   │                    #   no --workers
│   │   ├── settings.py      # Settings from the environment: projects_root, config_root (<repo>/config-copilot),
│   │   │                    #   watch_force_polling, watch_poll_ms, static_root, allowed_hosts, exports_root
│   │   │                    #   (<repo>/.tmp/exports), venv_scripts (<repo>/.venv/Scripts), copilot_command
│   │   │                    #   (WOCAI_COPILOT_COMMAND, a JSON array), port (WOCAI_PORT, 8700); REPO
│   │   ├── main.py          # app factory: the stores, the script executor, the attempt store, the Copilot runner,
│   │   │                    #   the Copilot checker, RunManager, AssistantService, the watcher; routers then the static
│   │   │                    #   mount; RequestSizeGuard, OriginGuard, TrustedHostMiddleware; the error envelope
│   │   │                    #   (_STATUS_FOR_CODE); event fan-out; the lifespan (the Proactor check, the export,
│   │   │                    #   staging and attempt sweeps, the startup scan, the watcher; at shutdown the hub's close, RunManager.stop,
│   │   │                    #   the checker's close)
│   │   ├── hub.py           # WebSocket connection registry, per-topic seq, broadcast; a topic is a project id
│   │   │                    #   or `user:<author id>` (user_topic)
│   │   ├── cli.py           # the `wocai` command (standard library only): tools, help, <tool>; no network: it
│   │   │                    #   reads calls/tools.json and writes one request file per call in WOCAI_CALLS, then
│   │   │                    #   waits for the answer file; options from the tool's JSON schema; @file values
│   │   │                    #   (utf-8-sig); --args-file; exit codes 0/1/2/3
│   │   ├── tooltypes.py     # ToolSpec, ToolCall (name, arguments: dict), ToolResult — shared by both toolsets
│   │   │                    #   and the exchange
│   │   ├── copilot/
│   │   │   ├── runner.py      # CopilotRunner (configured_command: env → Settings → PATH; sandbox: the one
│   │   │   │                  #   holder of the mode; run → CopilotRun), Mode = Sandboxed | Open, copilot_args
│   │   │   │                  #   (every flag, in one place; SANDBOX_FLAGS), PROMPT_POINTER, resolve_command and
│   │   │   │                  #   locate (an npm .cmd shim is run as node index.js), run_with_grant (the attempt
│   │   │   │                  #   folder, the exchange, the lists and the policy, the environment; the end
│   │   │   │                  #   removes the folder), copilot_end, CopilotUnavailable, CopilotMissing
│   │   │   ├── sandbox.py     # sandbox mode: Sandboxed (project, readwrite, readonly, files), check_lists (stop 2,
│   │   │   │                  #   STOP_PREFIX), fixed_roots, policy_settings, sandbox_env (PASSED_VARIABLES),
│   │   │   │                  #   SandboxRefused
│   │   │   ├── open_mode.py   # mode off (temporary, TASK-094 deletes it): Open (add_dirs, deny_writes),
│   │   │   │                  #   stage_open (reach_folders, stage_add_dirs, stage_deny_writes), turn_open
│   │   │   │                  #   (turn_deny_writes), open_env
│   │   │   ├── events.py      # THE ONLY MODULE THAT KNOWS COPILOT'S JSON LINES: parse_line → CopilotEvent
│   │   │   │                  #   (message, tool, output, final, error, raw); event_log (Wocai's log line);
│   │   │   │                  #   limit_text; LOG_TEXT_CAP (4,000)
│   │   │   ├── exchange.py    # the exchange of the `wocai` command (sandbox design §5.1): Grant (project,
│   │   │   │                  #   author, toolset), Exchange (one task per attempt checks calls/ every 100 ms;
│   │   │   │                  #   one task per request), CallRequest, CallAnswer, ToolView, in_pool (every file
│   │   │   │                  #   call in a thread of its own pool, never on the event loop); no file call of
│   │   │   │                  #   its own
│   │   │   ├── stage.py       # one stage attempt: Manifest, PreviousAttempt, stage_prompt, StageToolset
│   │   │   │                  #   (finish_stage, fail_stage), attempt_suffix, run_copilot_stage (the workspace check,
│   │   │   │                  #   prompt file, the lists of _stage_lists or stage_open, session file),
│   │   │   │                  #   StageOutcome, ended_words
│   │   │   ├── check.py       # check_copilot (`--version` only, 20 s, contained, and the stored account),
│   │   │   │                  #   CopilotChecker (one at a time), CopilotCheck, INSTALL_STEPS
│   │   │   └── login.py       # THE ONLY CODE THAT READS `copilot login`: CopilotLogin (one sign-in at a time,
│   │   │                      #   FIRST_LINE_S 30 s, LIMIT_S 15 min, cancel, aclose), parse_code_line, LoginState
│   │   ├── api/
│   │   │   ├── __init__.py    # router, /health
│   │   │   ├── deps.py        # current_author() — the inert auth seam — plus get_store/config/user_config/runner/
│   │   │   │                  #   copilot_checker/copilot_login/runs/assistant/exports/hub
│   │   │   ├── config.py      # GET/PUT /config/app (AppSettings), POST /copilot/check, POST/GET/DELETE
│   │   │   │                  #   /copilot/login (LoginState), GET/PATCH agent settings
│   │   │   │                  #   (model, time_limit_minutes, outputs, append_output)
│   │   │   ├── projects.py    # project lifecycle; rename and delete refuse during a live run or turn
│   │   │   ├── objects.py     # agent / stage / script routes
│   │   │   ├── files.py       # GET /file (sha), PUT /file (base_sha → write_conflict), delete; GET /listing,
│   │   │   │                  #   GET /index, GET /file/range; POST /files (upload), POST /import (from another
│   │   │   │                  #   project), POST /move; GET /raw (sniffed raster images); POST /copy (Save a copy)
│   │   │   ├── graph.py       # node move/repoint/delete, edge create/delete, POST /nodes (PlaceFile)
│   │   │   ├── me.py          # the user's own settings: GET/PATCH /me/settings (appearance), PUT/DELETE
│   │   │   │                  #   /me/pins/{project}, GET/PUT/DELETE /me/layouts/{project}
│   │   │   ├── runtime.py     # GET /runtime (RuntimeView): the absolute projects root (the vscode://file/ links), sandbox,
│   │   │   │                  #   copilot_version (the version that the last sandboxed start checked)
│   │   │   ├── transfer.py    # export and import of a project: POST /projects/{id}/export, GET and DELETE
│   │   │   │                  #   /exports/{token} (ExportTickets), POST /project-imports
│   │   │   ├── runs.py        # start / list / get / resume / cancel / delete a run; POST …/script-runs
│   │   │   │                  #   (ScriptRunBody: the argument caps); POST …/stage-runs, GET …/stage-runs/plan; RunView
│   │   │   ├── assistant.py   # GET (paged) / POST /projects/{id}/assistant/turns, POST …/turns/{id}/cancel
│   │   │   ├── history.py     # GET /history, GET /history/turns/{id}; POST /history/undo, /redo, /undo-turn; the
│   │   │   │                  #   guard (no live turn, no live run on a touched agent), checked again under the lock
│   │   │   ├── guard.py       # OriginGuard (a cross-origin mutating request or /ws upgrade is refused);
│   │   │   │                  #   RequestSizeGuard (upload, project import, every other route)
│   │   │   ├── static.py      # SpaStaticFiles + mount_frontend: the built UI (frontend/dist), after the routers
│   │   │   ├── ws.py          # /ws: project id and Origin checked before accept; with no `project`, the user's topic
│   │   │   ├── openapi_doc.py # install_openapi(app): the served and the dumped document, no `input`/`ctx` in a 422
│   │   │   └── schema.py      # `python -m wocai.api.schema > backend/openapi.json`
│   │   ├── runtime/
│   │   │   ├── runs.py        # RunManager: run folders, stage sequencing, the prompt of each attempt (_run_stage →
│   │   │   │                  #   run_copilot_stage), the model and the time limit read at each stage's start,
│   │   │   │                  #   ended_by, the report sections, resume, stop() at shutdown (backend_stopping),
│   │   │   │                  #   start_script and _drive_script, plan_stage, start_stage, the copy step, busy()
│   │   │   ├── scripts.py     # LocalScriptExecutor (the venv's Python, cwd, time limit, output cap, an environment
│   │   │   │                  #   without the GitHub tokens and WOCAI_CALLS); start_contained and kill_tree (one
│   │   │   │                  #   Windows Job Object per process, kill on close); Capture, pump, ended_in_time,
│   │   │   │                  #   ignore_result (shared with the runner and the check); ScriptLimits, ScriptResult,
│   │   │   │                  #   ScriptStartError; the argument caps (256, 4,096, 32,000) and the NUL refusal
│   │   │   ├── report.py      # run-report.md headers and sections (the closing line: outputs, ended, time with the
│   │   │   │                  #   limit; the Copilot session), the script section, log_line, stream_lines
│   │   │   ├── wiring.py      # edges -> the files a run receives; names what must run first; StaleUpstream
│   │   │   └── stage_run.py   # the pure planner of a stage run: choose_source, check_files, plan_view;
│   │   │                      #   StageRunPlan, PlannedStage, Refusal — no I/O, no clock
│   │   ├── assistant/
│   │   │   ├── tools.py       # AssistantToolset: the 13 tools the `wocai` command offers in a turn (canvas: get_canvas,
│   │   │   │                  #   add_node, update_node, remove_node, delete_stage, connect, disconnect, move_node;
│   │   │   │                  #   runs: start_run,
│   │   │   │                  #   resume_run, wait_for_run, get_run_status, run_script of mode off);
│   │   │   │                  #   SANDBOX_TOOL_SPECS (twelve); marked_changes, snapshot
│   │   │   ├── prompt.py      # INSTRUCTIONS (sandbox mode) and OPEN_INSTRUCTIONS (mode off): IDENTITY, OBJECT_MODEL,
│   │   │   │                  #   HOUSE_STYLE, WORKING_AGREEMENT with SCRIPT_TEST_SANDBOX or _OPEN; turn_prompt
│   │   │   │                  #   (the time limit, the project snapshot, the last PRIOR_TURNS = 10 turns, the
│   │   │   │                  #   message, the attachments)
│   │   │   ├── service.py     # AssistantService: one turn = one Copilot process; the prompt file, the grant with
│   │   │   │                  #   _RecordFirst (reconcile before each call, the calls in flight), _turn_lists,
│   │   │   │                  #   live_turn_for, the live view (LIVE_STEPS = 50), the terminal record,
│   │   │   │                  #   _direct_changes, stop() at shutdown (backend_stopping)
│   │   │   ├── changelog.py   # summarize(): a turn's Change list -> one compact line
│   │   │   └── placement.py   # next_position: where a node the Assistant adds without one goes
│   │   └── store/
│   │       ├── paths.py       # path resolution + confinement (normalize_relpath, resolve_in_project, validate_segment,
│   │       │                  #   the Windows name rules), store-owned names, assert_import_target/_source,
│   │       │                  #   assert_copy_source, SCOPE_ROOTS (files, agents), STAGING_DIR, MAX_RELPATH_BYTES (4096)
│   │       ├── confined.py    # every store read and write of a project path: path-based (Windows); a link or a
│   │       │                  #   name-surrogate reparse point at any existing component refused; temp file +
│   │       │                  #   replace_with_retry / rename_with_retry (10 tries, 50 ms); write_stream,
│   │       │                  #   write_stream_new (ends with a rename that never replaces)
│   │       ├── canvas.py      # canvas.json v2 models, atomic read/write, edge legality
│   │       ├── layout.py      # folder conventions, stage numbering arithmetic, child_position
│   │       ├── scaffold.py    # project / agent / stage folder creation + stubs; AGENT_JSON_STUB
│   │       ├── config.py      # ConfigStore: <config root>/app.json, read strictly (extra="forbid" →
│   │       │                  #   invalid_config); Defaults (the sandbox key, the Copilot settings, the script
│   │       │                  #   limits, the history caps); sandbox_mode; save_app_settings keeps the sandbox key
│   │       ├── user_config.py # UserConfigStore: <config root>/users/<author id>/ — settings.json (appearance, pins),
│   │       │                  #   layouts/<project>.json (at most 65,536 bytes)
│   │       ├── runstate.py    # RunState (kind agent|stage|script) / StageState (time_limit_s, session_file, ended_by)
│   │       │                  #   / ScriptRecord / StageRunRecord / CopiedStage; EndedBy; RUNTIME_OWNED; the helpers
│   │       │                  #   holds, made_at, results_of, made_files, maker_of, source_path, plain_path
│   │       ├── outputs.py     # output_run, stale_note, StaleNote, stale_sentence — pure, derived on read
│   │       ├── sizes.py       # size_text, files_text
│   │       ├── author.py      # Author: kind (user/assistant/agent_run/disk_edit) + id
│   │       ├── transcript.py  # TurnRecord/TurnView/Change/Step, the transcript.md format, parse_turn_line; TURNS_DIR
│   │       ├── transfer_format.py # the manifest (version 3), the export/import limits, the allow-list (app_part)
│   │       ├── export.py      # plan_export, write_export, ExportArea (the zip files, outside every project)
│   │       ├── zip_directory.py # read_zip_directory: the end records by hand, before ZipFile()
│   │       ├── project_import.py # plan_import (writes nothing) and stage_import (a staging folder through confined)
│   │       ├── commands/      # Command types and their three handler tables; every handler writes through Tx
│   │       │   ├── base.py        # Command/CommandResult (in_thread), the three tables, Revert
│   │       │   ├── agents.py      # agents, stages, PlaceStage, scripts, UpdateAgentSettings (model, time_limit_minutes, outputs);
│   │       │   │                  #   AgentSettings
│   │       │   ├── canvas.py      # MoveNode, RepointNode, RemoveNode, PlaceFile, MoveFile, Connect, Disconnect
│   │       │   ├── files.py       # project lifecycle, ImportProject, ImportFiles, WriteFile, DeleteFile, AppendFile,
│   │       │   │                  #   AppendAssistantLog, RecordAssistantTurn, WriteTurnPrompt, SaveCopy
│   │       │   ├── runs.py        # CreateRunFolder, WriteRunState, DeleteRun, CopyRunFiles
│   │       │   └── disk.py        # ReconcileDiskChange — the watcher's one command
│   │       ├── history.py     # FileOp/CanvasOp/HistoryEntry, BlobStore, LogFile, HistoryIndex (derive, prune)
│   │       ├── tx.py          # Tx: the recording filesystem facade — captures before-content by construction
│   │       ├── revert.py      # the Revert handler: dry run on a simulated view, conflicts, apply in reverse
│   │       ├── mirror.py      # Mirror: the watcher's last-known state (history/mirror.json), the recording surface
│   │       ├── watcher.py     # ProjectWatcher: watchfiles → ReconcileDiskChange through apply; the author by place
│   │       │                  #   (live run → live turn → disk_edit); reconcile_project, reconcile_all
│   │       └── store.py       # ProjectStore: apply() (+ the entry), the read model, the run index, read_file,
│   │                          #   walk_dir, list_dir, list_turns_page, undo/redo/undo_turn/turn_range, the per-project
│   │                          #   lock, export_snapshot, import_project, sweep_staging, regular_file_sizes, scan_mirror
│   └── tests/
│       ├── fake_copilot.py                        # the fake Copilot: script mode (FAKE_COPILOT_SCRIPT) and policy mode
│       │                                          #   (FAKE_COPILOT_POLICY=prompt); --version prints 1.2.3
│       ├── copilot_helpers.py                     # live_app (the app under uvicorn on a free 127.0.0.1 port, with
│       │                                          #   its lifespan), exchange_thread (an exchange on a thread of its
│       │                                          #   own, for `subprocess.run`), the fake's actions (write,
│       │                                          #   finish_stage), WOCAI_EXE
│       ├── local_runs.py                          # the run manager, executor and Assistant service wired as main.py
│       ├── phase_harness.py, run_fixtures.py      # the world of the phase exit tests; run folders through the store
│       ├── junctions.py                           # make_junction (`mklink /J`): a link that needs no privilege
│       ├── conftest.py                            # WOCAI_ALLOWED_HOSTS for the test clients; WOCAI_CONFIG_ROOT and
│       │                                          #   WOCAI_PROJECTS_ROOT in a temp folder before wocai is imported;
│       │                                          #   WOCAI_COPILOT_COMMAND names a program that does not exist
│       ├── e2e_backend.py                         # the browser tests' backend: 127.0.0.1:8701, temp roots, the fake
│       │                                          #   Copilot in policy mode; refuses the repo's real roots
│       ├── zip_helpers.py, transfer_fixtures.py   # hostile zips; a project and an export to start from
│       ├── test_copilot_*.py                      # the event module, the runner, the exchange, the check,
│       │                                          #   a stage, agent and stage runs end to end, Assistant turns end to end
│       ├── test_cli.py                            # every `wocai` command as a real subprocess against a real exchange
│       ├── test_local_scripts.py, test_script_runs.py  # the executor (Job Object, limits, environment); script runs
│       ├── test_confined_windows.py, test_paths.py, test_name_limit.py  # the store on Windows; names; the 255 limit
│       ├── test_server.py, test_settings.py, test_scripts_ps1.py  # make_server; the environment; the PowerShell scripts
│       ├── test_e2e_backend.py                    # the e2e backend's roots and the fake's policy
│       └── test_*.py                              # the store, history, watcher, runs, reports, stage runs, Save a copy,
│                                                  #   export, import, the API, the guards, the Assistant (kept from main,
│                                                  #   run on Windows)
└── frontend/
    ├── package.json                  # React, React Flow, dockview-react, react-rnd, CodeMirror 6, react-markdown, remark-gfm,
    │                                 #   lucide-react, Zustand, Vite; `gen:api`, `gen:tokens`, `e2e`
    ├── vite.config.ts (WOCAI_BACKEND), vitest.config.ts, playwright.config.ts (Vite on 5174), tsconfig*.json
    ├── scripts/gen-tokens.mjs        # .docs/design-system/tokens.json → src/design/tokens.css
    ├── e2e/
    │   ├── run.mjs                       # `npm run e2e`: refuses without .venv or with 8701 busy; starts tests\e2e_backend.py,
    │   │                                 #   waits for /api/health, runs Playwright, stops the backend (stdin close, then taskkill)
    │   ├── happy-path.spec.ts            # the Copilot check; drop → agent → out.md → run → Output; stage run; Save a copy;
    │   │                                 #   a reply that survives a reload; a turn that adds a stage, and "Undo this turn"
    │   ├── redesign.spec.ts, project-transfer.spec.ts, focus.spec.ts, layout.spec.ts
    │   └── helpers.ts                    # the canvas drags, createProject, leaveProject, setUpFakeAgent
    └── src/
        ├── main.tsx, App.tsx             # the Copilot check page (the first check), the picker or the project shell
        ├── app.css, theme.test.ts, colorLiterals.test.ts, runPath.ts, time.ts, useNow.ts
        ├── vscode.ts, vscode/OpenInVsCode.tsx  # vscodeFileLink (vscode://file/D:/…, a UNC root keeps //), projectPath
        ├── design/                       # tokens.css (generated), appearance.ts, SegmentedControl.tsx, roving.ts, useRovingList.ts
        ├── api/                          # generated.ts (+ its staleness test), wire.ts, types.ts, runTypes.ts, assistantTypes.ts,
        │                                 #   historyTypes.ts, userTypes.ts, client.ts (checkCopilot, …), errorMessage.ts, ws.ts
        ├── setup/CopilotCheck.tsx        # the first-run check page: install steps, Check again, Sign in to Copilot,
        │                                 #   Create your first project
        ├── setup/CopilotSignIn.tsx       # the sign-in panel (SPEC §8): the account line, Sign in to Copilot, the code,
        │                                 #   Copy code, Open the sign-in page, Cancel; reads the state every 2 s while waiting
        ├── settings/                     # SettingsSheet (Appearance, Copilot, Scripts in mode off only, History), AppearanceSection,
        │                                 #   CopilotSection (the Copilot fields, Check Copilot, the sign-in panel), SharedSections,
        │                                 #   sharedSettings,
        │                                 #   rails, SettingsLoadNote, settingsWaitText
        ├── store/                        # canvasStore, runStore, appStore (settings, runtime, reloadRuntime after a run or a turn
        │                                 #   ends, selectScriptRuns: mode off only),
        │                                 #   userStore, projectsStore, assistantStore,
        │                                 #   historyStore, windowStore, toastStore, shellStore
        ├── shell/                        # Layout, dockLayout, layout (no Environment panel), useLayoutPersistence, PanelTabs,
        │                                 #   ViewMenu, shortcuts, loadState, useLoad, LoadFailed, ConnectionState, Toasts,
        │                                 #   SandboxState ("Sandbox on" / "Sandbox off" in the toolbar, from GET /runtime)
        ├── ui/                           # menu.ts, dialog.ts
        ├── projects/                     # ProjectPicker, ProjectSwitcher, status, ExportProject, ImportProject, zipDirectory,
        │                                 #   transferText
        ├── windows/                      # WindowLayer, FileWindow (Run on a script: mode off only), FileEditor, DiffView,
        │                                 #   ConflictBar, MinimizedFilesTray,
        │                                 #   copyStamp, editorTheme, focusWindow, paths, placement, useOpenWindow
        ├── files/                        # FileManager, FileTree, FileTiles, FileMenu, FileImport, fileScopes (files, agents),
        │                                 #   canvasLinks, filesStore, useFolderListing, useScopeIndex, transfer, format, hiddenNames
        ├── console/                      # Console, parseRunLog (message, tool, output, raw, the [stage] ended lines), useRunLogTail
        ├── markdown/                     # Markdown, MarkdownView, links, meta, anchors, useOpenLink
        ├── runs/                         # RunsPanel, runActions, runStatus, RunScriptDialog (mode off only), splitArgs, scriptRun,
        │                                 #   ScriptDetail,
        │                                 #   StageTimelineView (ended label, time, the Copilot session link), stageTimeline, RunLinks
        ├── assistant/                    # AssistantPanel, TurnItem, ToolCard, AttachmentChip, Greeting, Composer, mention,
        │                                 #   WorkingIndicator, working, TurnFooter (time, Copy, Undo this turn), scroll, format
        ├── history/                      # HistoryControls, HistoryPanel, ConflictDialog, format
        ├── canvas/                       # Canvas, Palette, PaletteCapsule, paletteItems, UndrawableEdges, edgeRules, edgeAnchors,
        │                                 #   positions, stages, outputs, fitOnOpen, stale, nodes/ (AgentNode, ObjectNode — Run on a
        │                                 #   script in mode off only — MissingBadge)
        └── inspector/                    # Inspector, AgentSettings (Copilot model, time limit), agentSettingsForm, StageRun,
                                          #   OutputInfo, OutputsEditor, outputsForm, displayPath
```

A test file sits beside the file it tests. This is the real, as-built tree.

### A project on disk (the file-first contract — SPEC.md §3)

This layout **is** settled; it is the app's core data contract.

```
<projects root>/<project>/
  canvas.json              # version 2: input|agent|stage|script nodes, data_in|chain|attach edges, the
                           #   node-id -> path registry. No workflow or output node — another version is refused
  .canvas.json.tmp         # transient: write_canvas renames this onto canvas.json. Store-owned
  files/                   # user-dropped input files
  agents/<agent>/
    soul.md                # who the agent is, its job, its style, standing constraints
    agent.json             # {"model": <Copilot model> | null, "time_limit_minutes": <1..600> | null,
                           #   "outputs": [{name, description}]} — null is the default of Settings; the output
                           #   template is the only source of Output nodes; an unknown key is ignored on read,
                           #   and the next write drops it
    workflow/
      10-extract/
        rules.md           # exactly one rules.md per stage
        scripts/           # scripts attached to this stage (design; read-only to the agent; a deny rule)
    workspace/             # agent's free scratch space, persists across runs; Copilot's working folder
    runs/<run-id>/         # run-id is YYYYMMDD-HHMMSS[-n], so lexical order is chronological
      run.json             # RunState: kind, status, model, inputs, upstream, stages (status, attempts,
                           #   started_at, finished_at, time_limit_s, session_file, outputs, reason, ended_by);
                           #   a script run: script_limits and script (ScriptRecord); a stage run: stage_run
      run-report.md        # one `## Stage <nn> — <date>` section per ATTEMPT, appended, never rewritten
      run.log              # [stage] lines, one line per Copilot event, [warn], [copy], [resume], [stop], [end],
                           #   [script]; a script run's streams as `    stdout | …` continuation lines
      <stage>/prompt.md    # the prompt file of the attempt (prompt-<n>.md from attempt 2); a record
      <stage>/copilot-session.md  # Copilot's --share file of the attempt (copilot-session-<n>.md)
      <stage>/report.md    # the report file the prompt suggests for --report "@…" (Copilot writes it;
                           #   report-<n>.md from attempt 2)
      stdout.txt, stderr.txt  # a script run only: the script's streams, capped
      <agent files>        # everything Copilot (or a script) wrote — including failed attempts, kept on purpose
  assistant/                # store-owned
    transcript.md            # every turn, human-readable: one ## Turn <n> section
    transcript.jsonl         # every turn, machine-readable: two TurnRecord lines per turn (running, terminal)
    assistant.log            # the trail of each turn's Copilot events, run.log's format
    turns/<turn id>.md       # the prompt file of the turn; turns/<turn id>-session.md is Copilot's --share file
  history/                 # store-owned: the undo/redo log — nothing but the store writes here
    log.jsonl                # one HistoryEntry per line, append-only; rewritten only by pruning
    blobs/<sha256>           # content-addressed before-content, plus the watcher's last-known copies
    mirror.json              # the watcher's last-known state per surface file (sha, size, mtime)
```

`run.json`, `run-report.md` and `run.log` are the **runtime-owned** carve-out
inside a run folder (`store/runstate.py`'s `RUNTIME_OWNED`): the run
manager writes them, a stage-run copy never writes over them, and the
`finish_stage` report reaches the report only through the run manager. On
this branch Copilot's own file tools are not gated by Wocai: the prompt
tells the agent not to touch them, and an edit under `runs/` is not on the
watcher's surface.

`history/` is the third store-owned folder. A `HistoryEntry` in `log.jsonl`
carries `id` (`h_` + 10 hex), a per-project monotonic `seq`, a UTC `at`, the
`author`, the command name and a one-line `summary`, the `paths` touched, one
`FileOp` per disk effect (`write` with before/after sha, `dir`, `move`; each
marked `captured` when the before-bytes are in `blobs/`), one `CanvasOp` per
node or edge delta, `reversible` with a `reason` when not, `undo_of` (the ids
a `Revert` reversed) and `skipped` (what a forced revert left alone). Blobs
are written once per distinct content and unlinked only by the pruner's
`BlobStore.collect`. The watcher never writes; the mirror is saved by `apply`
after the write it describes.

**Names that start with "." are the app's.** A project id never starts with
a dot (`paths.validate_project_id` refuses it with `invalid_name`), and
`ProjectStore.project_ids` skips such a name, so the project list, the API
and the watcher never take one for a project. The one such name in use is
`.wocai-staging/` in the projects root (`paths.STAGING_DIR`), one folder
with a random name for each import in progress. The export zip files are in
the export area (`WOCAI_EXPORTS_ROOT`, default `<repo>/.tmp/exports/`), never
in the projects root.

**Outside the projects: the config root.** `<config root>` is
`WOCAI_CONFIG_ROOT`, default `<repo>/config-copilot/` (git-ignored). It is
not `<repo>/config/`: that is the folder of the main line, whose `app.json`
holds keys that this branch refuses (ruling R23). It holds `app.json` (the
shared settings, `AppSettings{version, defaults}`) and `users/<author
id>/`: `settings.json` (the appearance, the pins) and
`layouts/<project>.json` (the dockview layout and the Palette mode of one
project). The author id is `current_author().id`, always `local`. Config
holds no key: Wocai has none.

---

## Key Systems

### Object model (SPEC.md §2)

Six object types, each backed by real files — but only **five** are canvas
nodes; the sixth, the Workflow, renders inside its agent's node rather than
as a node of its own:

| Object | What it is | Backing files |
|---|---|---|
| Input | user-provided files (PDF, images, CSV, …), at any depth under `files/` | `files/` |
| Agent | a Copilot agent: soul, workspace, Copilot model, time limit, an output template | `agents/<name>/soul.md` + `agent.json` + `workspace/` |
| Workflow | the agent's staged plan; belongs to exactly one agent; rendered inside the agent node | `agents/<name>/workflow/` |
| Stage | one step: rules + optional attached scripts; a row inside the agent node | `workflow/<nn>-<name>/rules.md` (+ `scripts/`) |
| Script | a Python file, user-written or agent-generated | a `.py` in its owning location |
| Output | a file an agent declares in its output template; docked to the agent node | an entry in `agent.json`'s `outputs`, resolving to a file in `runs/<run-id>/` |

Three typed, **executable** edges: Input→Agent (`data_in`), Output→Agent
(`chain`), Script⟂Stage (`attach`). There is no `Agent→Output` edge: an
Output is **docked** to its agent. Pressing Run resolves edges to determine
which files the run receives; docked Outputs resolve independently, through
the runs of their agent (below).

Stages are numbered with gaps (`10-`, `20-`, `30-`) so stages can be inserted
later — inherited from Req_Extractor.

**The output template (SPEC §2).** `agent.json`'s `outputs: [{name,
description}]` is the *only* source of Output nodes — `canvas.json` stores
none. The read model derives one `NodeView` per entry, id `out:<agent node
id>:<name>`, `parent` the agent node, in template order. A template edit goes
through the partial `UpdateAgentSettings`, so it is an ordinary, undoable
file edit. A `chain` edge whose source id no longer exists in the template
renders **broken** (status `missing`) until the user deletes it; an edge
with no end left to draw is listed in a banner over the canvas
(`canvas/UndrawableEdges.tsx`). When an agent's `agent.json` is gone or does
not parse or validate, the read model derives no Outputs for it and sets
`NodeView.template_error` to the reason.

### Component map (SPEC.md §9)

One app process on Windows. It starts Copilot CLI and the scripts as child
processes, each in a Windows Job Object.

| Component | Responsibility | Tech | State |
|---|---|---|---|
| **Frontend** | a dockview panel shell (canvas with the Palette, inspector, Assistant, Files, Console, Runs, History) plus floating file windows; the Settings sheet, the project picker and the Copilot check page | React + TypeScript, React Flow, dockview-react, react-rnd, CodeMirror 6, react-markdown, lucide-react, Zustand, Vite | built |
| **API layer** | REST for all mutations/queries + WebSocket hub for live events | FastAPI, uvicorn | built |
| **Project store** | project folders, `canvas.json`, path-safety validation, the run read model, the transcript store, the history log and blobs, undo/redo, the mirror and the file watcher. *The only component that touches disk.* | Python, watchfiles | built |
| **Run manager** | run folders, stage sequencing, the prompt of each attempt, how each attempt ended, reports, resume, stage runs, script runs, cancel, stop | Python (async) | built |
| **Copilot runner** | `wocai/copilot/`: the command line, the environment, the events, the contained process tree, the exchange of the `wocai` command, the Copilot check | Python (async, ctypes) | built |
| **Assistant service** | one turn as one Copilot process: the prompt file, the turn's toolset behind its exchange, the live view, the record, the changelog | Python (async) | built |
| **`wocai` command** | `wocai/cli.py`: the command that Copilot runs in its shell; one request file and one answer file per call | Python standard library | built |
| **Script executor** | `runtime/scripts.py`: one script with the venv's Python, in a Job Object, with a time limit and an output cap | Python (async, ctypes) | built |
| **User config** | one user's settings and panel layouts in `<config root>/users/<author id>/`, behind the `/me` routes | Python (`store/user_config.py`) | built |
| **Export and import** | one project as a `.zip` and back (`store/export.py`, `store/project_import.py`, `api/transfer.py`) | Python (`zipfile`), FastAPI | built |

**One AI provider.** Copilot CLI is the only one, and the `wocai` command is
the only integration (no MCP server). There is no model adapter: a native
Copilot replacement would change `wocai/copilot/` only.

**Packages for scripts.** One venv, `<repo>/.venv` (Python 3.12 or later), holds the
backend and the document packages of `requirements-docs.txt` (pypdf,
python-docx, openpyxl, pandas). Scripts and Copilot's `python` use it.
There is no per-project environment.

### Data flow

- **Mutation:** UI or inspector → REST → `ProjectStore.apply` writes the file
  through `Tx`, diffs the canvas, appends the history entry and updates the
  mirror, all inside the project lock → `canvas.changed` / `file.changed` /
  `history.changed` over the hub → canvas and history panel update.
- **A `wocai` call:** Copilot runs `wocai <tool> …` in its shell → the
  command writes `<id>.request.json` in the `calls` folder of its attempt
  (`WOCAI_CALLS`) → the attempt's `Exchange` moves it into `taken`, reads
  and checks it, and calls `grant.toolset.dispatch(ToolCall)` → the same
  store command or run-manager method as the UI route, authored by the
  grant's author → `<id>.response.json` (`{outcome, content}`) in `calls`
  → the command prints `content` and exits 0, 1 or 3.
- **Undo:** `POST …/history/undo` (or `redo`, `undo-turn`) → the route's
  guard (no live turn, no live run on a touched agent) → `ProjectStore.undo`
  builds a `Revert` command → `revert.dry_run` checks every op against disk
  and canvas without writing (a conflict is `409 history_conflict`,
  skippable with `force`) → `apply_reverse` plays the ops backwards through
  the same `Tx` → the `Revert` is itself an entry, so redo is the revert of
  an undo.
- **Disk edit:** an editor or Copilot's file tool writes a file →
  `watchfiles` (native NTFS events, or polling when
  `WOCAI_WATCH_FORCE_POLLING` is set) → `ProjectWatcher` groups paths per
  project and author (a workspace path whose agent has a live run → that
  run; else, during a live turn → the turn; else `disk_edit/watcher`) →
  `ReconcileDiskChange` through `apply`, before-content from the mirror's
  blob; an echo of the app's own write hashes equal and is dropped under the
  lock. Edits made while the backend was down are found by the startup scan
  (`disk_edit/startup`).
- **Run:** `POST …/runs` → `RunManager` resolves wiring, creates the run
  folder, and for each stage: writes the prompt file, `run_copilot_stage`
  makes the attempt folder and its exchange, starts Copilot (`CopilotRunner.run`), writes one
  `run.log` line per event; Copilot works in the workspace and runs `wocai
  finish-stage` → `StageToolset` records the result → the attempt ends →
  report section and `run.json` → `run.changed` over the hub → the canvas
  node glows, then turns red with the cause or links its outputs.

### Execution model (SPEC.md §5)

Run lifecycle: `RunManager.start` runs `_preflight` (not stopping, the agent
exists, its `agent.json` reads, the wiring resolves — `runtime/wiring.py`
refuses and **names what must run first**, `upstream_not_produced` — no live
workflow run of the agent, and the claim with no await between check and
claim) → `_require_stages` → mints a run id → creates `runs/<run-id>/` and
writes the report header → `_drive` executes stages in order → appends a
`## Stage <nn> — <date>` section per attempt. **Runs never write the
canvas:** a docked Output resolves through the run index at read time, and
`WriteRunState` sets `canvas_changed` only when the new status is terminal.
`resume` re-resolves the wiring and restarts from the first unfinished
stage; the route's project, agent and run id are the run's identity, and a
`run.log` line records it when `run.json` named others.

**One attempt** (`_drive` + `_run_stage` + `copilot/stage.py`):

1. At the attempt's start `_drive` reads `Defaults` and the agent's
   `AgentSettings` again: the time limit is `settings.time_limit_minutes or
   defaults.stage_time_limit_minutes`, the model `settings.model or
   defaults.agent_model` (`_copilot_model`; None gives no `--model`). It
   resets the attempt fields (`finished_at`, `ended_by`, `reason`,
   `session_file`), sets `time_limit_s`, persists `run.json` and writes the
   `[stage] … started` line. A `PreviousAttempt` (number, `ended_by`,
   reason) is read before the reset.
2. `_run_stage` builds the `Manifest` (absolute paths: the inputs, the
   upstream outputs, the earlier stages' results, the run folder breadth
   first and at most `RUN_FILES_CAP` = 50, the workspace, the stage scripts,
   the hidden counts, the stage-run fields) and `stage_prompt`.
3. `run_copilot_stage` writes `<stage>/prompt.md` (`prompt-<n>.md`,
   `attempt_suffix`) through the store as the run, then checks that the
   workspace exists (else the attempt fails as `copilot_error` with a
   reason that names the folder, before Copilot starts), builds
   `StageToolset` and picks the mode of the runner (`runner.sandbox`). In
   sandbox mode, `_stage_lists` gives a `Sandboxed`: read-write the
   workspace and the run folder; read-only `workflow/<stage>/scripts` when
   `list_dir` finds it and the folder of each finished stage (`finished`,
   from `run.json`; not this stage); read-only as `files` (regular files
   with one name) each input and upstream output, each output of an
   earlier stage and each copy of a stage run (`produced`, from `_drive`),
   the run's `run-report.md`, `run.json` and `run.log`, the prompt of this
   attempt, and the records of the older attempts of this stage that exist
   (`ATTEMPT_RECORDS`: `prompt`, `copilot-session`, `report`, with
   `attempt_suffix`); `clean` = the workspace, `agents/<a>`, `agents` and
   the project folder, which must hold no name of `COPILOT_OWN_NAMES`.
   `_refuse_owned_input` stops the attempt (`copilot_error`) when an
   input, as it resolves, is a store-owned name or an `agent.json`. In mode
   off, `stage_open` (`copilot/open_mode.py`) computes the reach folders
   (`reach_folders`: the parent folder of each input and upstream output
   that is not the workspace, the run folder or the scripts folder, nor in
   one), the add-dirs (`stage_add_dirs`: the workspace, the run folder,
   the scripts folder, then the reach folders; each through
   `resolve_in_project`) and the deny rules (`stage_deny_writes`:
   `canvas.json`, `history`, `agents/<a>/agent.json`, the scripts folder,
   the run's `run-report.md`, `run.json` and `run.log`, and each reach
   folder — absolute, as they resolve). It calls `run_with_grant` with
   cwd = the workspace and `--share <run>/<stage>/copilot-session.md`. The report draft of the
   prompt is `<run>/<stage>/report.md` (`report-<n>.md`).
4. Each `CopilotEvent` goes to `observe`, which appends
   `log_line(now, *event_log(stage.folder, event))` to `run.log`.
5. `_outcome`: a `sandbox_stop` first; then the toolset's `result` (`finish_stage`/`fail_stage`);
   else `copilot_end` (`copilot_error` for no start or a non-zero exit,
   `time_limit` for the limit); else `no_result`, which quotes the final or
   the last message (at most `LAST_MESSAGE_CAP` = 300). The session file is
   recorded when it exists. An exception in the attempt is `internal_error`
   and fails the run loudly. A cancel raises after Copilot's tree ended;
   the supervisor writes `cancelled`.

**The report line of the sandbox.** `StageOutcome.sandbox`
(`sandbox_state`: "off" in mode off, "on" when `CopilotRun.sandbox_seen`,
else "not measured") and `StageOutcome.copilot_version` go into
`StageState.sandbox` and `StageState.copilot_version` (`run.json`; reset at
each attempt's start), and `stage_section` ends each section with
`Sandbox: <on, off or not measured>; Copilot CLI <version or not measured>`
(SPEC §5).

**The stage toolset.** `finish_stage(outputs?, report)`: a missing
`outputs` is `[]` (ruling R18); each output, absolute or project-relative,
must resolve inside the run folder (`_output_path`: `plain_path`, no `..`,
the resolved parent check) and be on disk; `report` must not be empty.
`fail_stage(tried, needed)`. Every wrong call is a `ToolResult` with
`is_error=True` and a message that says how to correct it. The first correct
call sets `result`; a later one is refused. The toolset writes nothing.

**Stopping.** At shutdown `main.py`'s lifespan calls `RunManager.stop`: every
live run's inner task is cancelled (which ends each Copilot or script job)
and the manager waits at most 5 s in total. Each run's supervisor appends a
`[stop]` line and reconciles the workspace; `run.json` is not rewritten, so
the run reads back `interrupted`. From the moment `stop` begins, `start` and
`resume` refuse with `backend_stopping` (503). The server itself waits at
most 3 s for open connections (`SHUTDOWN_LIMIT_S`).

**Stage outputs and "Not declared".** Only outputs the agent **declares**
through `finish_stage` are shown, on the declaring stage's own row — never a
node of their own. Everything else a run produced stays on disk and surfaces
in the Files panel as "Not declared" (`ProjectStore._not_declared`: each
agent's latest run of each kind, minus `RUNTIME_OWNED` names, the template
names and the declared names; the copies of a stage run are not listed),
with "Promote to output template" (`UpdateAgentSettings.append_output`).
`not_on_canvas` lists files under `files/` that no node shows.

**Output resolution (`store/outputs.py`).** `output_run`: the candidates are
the `finished` runs of the agent that are an agent run, or a stage run whose
**own** stage declared the file; the newest by `(created_at, run_id)`; `ok`
when that run holds a file of that name at its folder root, else
`placeholder`; never `missing`, never an older run. `stale_note` gives a
`StaleNote` on `NodeView.stale` (derived each time, never stored). An
in-memory **run index** (per project and agent, built lazily from
`run.json` files, each entry stamped with `(mtime_ns, size)` and refreshed
once per agent per project read) serves this. It is a cache of files, never
a source of truth.

**Self-recovery:** a script crash is not a run failure: Copilot runs the
script in its shell, reads the traceback and fixes it. A run fails only on
`fail_stage`, `no_result`, `copilot_error`, `time_limit` or
`internal_error`; it halts at its stage and keeps every file. A backend that
stops mid-run leaves `run.json` saying `running`; `read_run` reports that as
**`interrupted`** when no task is running it — derived at read time and never
written back. A resume of such a run first appends an `(INTERRUPTED)`
section for the attempt the stop ended (none for a stage with 0 attempts).

### The Copilot runner (`wocai/copilot/`, SPEC.md §5 "The Copilot command line")

- **The command** (`CopilotRunner.configured_command`, ruling R5):
  `Settings.copilot_command` (`WOCAI_COPILOT_COMMAND`), else
  `(Defaults.copilot_path,)` (read through `settings_path` at each start),
  else None. `resolve_command` finds the program with `shutil.which`
  (`copilot` for None); a `.cmd` or `.bat` file is read, its `"%dp0%\…\.js"`
  line gives the script, and the argv is `[node, index.js, …]` (the
  `node.exe` beside the shim, else `node` on PATH). A missing program is
  `CopilotMissing`; a shim it cannot use is `CopilotUnavailable`.
- **The mode** (`CopilotRunner.sandbox`, the one holder): `create_app`
  reads `ConfigStore.sandbox_mode()` one time (`Defaults.sandbox`, a
  `StrictBool` or None; None and true are on). A stage and a turn pick
  `Sandboxed` or `Open` from it; `run_with_grant` has the one `isinstance`
  and `copilot_args` the one `match`.
- **The flags** (`copilot_args`, the one place): `-p PROMPT_POINTER`,
  `--output-format json`, `--no-ask-user`, `--no-color`,
  `--allow-all-tools`; in sandbox mode `SANDBOX_FLAGS` (`--sandbox`,
  `--no-auto-update`, `--disallow-temp-dir`, `--allow-all-paths`,
  `--disable-builtin-mcps`, `--no-custom-instructions`); in mode off
  `--no-sandbox`, one `--add-dir` per folder and one `--deny-tool
  write(<path>)` per path; then `--share <file>`, `--model <m>` when set.
  `--available-tools` waits for the live check (sandbox design §11).
- **The process** (`CopilotRunner.run`): `start_contained` (a new job,
  `CREATE_NEW_PROCESS_GROUP`, stdin `DEVNULL`, a 16 MiB line limit), the
  environment that `run_with_grant` gives (whole, never merged with the
  app's), `_read_events` (every line through
  `parse_line`; it always reads to the end, so Copilot never blocks on a full
  pipe; the first exception of `on_event` is raised after the run), stderr
  into a 64 KiB `Capture` (in sandbox mode line by line, `_read_stderr`),
  `_ended_or_stopped` for the time limit or a sandbox stop, then
  `kill_tree` always (also after a normal exit, ruling R14), and a bounded
  wait for the pipes. A cancel kills first and then re-raises; a second
  cancel does not stop the kill. **The stop path:** with a `SandboxWatch`
  (sandbox mode), each event goes to `watch.event` and each line of
  standard error to `watch.stderr_line` while they arrive; the first stop
  sets `_Reading.stop`, `_ended_or_stopped` returns at once, and
  `kill_tree` ends the tree (it does not wait for the end of the run).
  `CopilotRun` holds `exit_code` (None at the time limit and after a
  stop), `final`, `last_message`, `stderr`, `timed_out`, `sandbox_stop`.
- **The grant** (`run_with_grant`): makes the attempt folder
  (`AttemptStore.make`), starts its `Exchange` (which writes
  `calls/tools.json`). In sandbox mode it then checks the lists
  (`check_lists`, stop 2: each project path exists, as a real folder for
  read-write, a real file or folder for read-only and a regular file with
  `st_nlink` 1 for `files`, with no link or junction on its way through
  `confined.lstat` and `kind_of`; each fixed root is a real folder and not
  a drive root or a folder that holds the home folder, `copilot_home()`,
  the project or the attempt folders (`_too_wide`); each `clean` folder
  holds no name of `COPILOT_OWN_NAMES` (`.git`, `.github`, `.copilot`,
  `.claude`, `.vscode`, `.mcp.json`, `AGENTS.md`, case-folded); the
  reason starts with `STOP_PREFIX`), adds the fixed roots (`fixed_roots`: the venv, the package
  `wocai`, the base Python) at the head of the read-only list and the
  attempt's `calls/` and `tmp/` at the end of the read-write list, writes
  the policy (`AttemptStore.write_policy`: `home/settings.json` from
  `policy_settings`, `home/config.json` with the two sign-in keys of
  `copilot_home()`, and `tmp/`), and gives Copilot `sandbox_env` (the
  Windows, proxy and certificate variables of `PASSED_VARIABLES`, a
  `PATH` of the venv's Scripts and the Windows folders, `venv_env`,
  `COPILOT_HOME`, `TEMP` and `TMP` of the attempt,
  `COPILOT_AUTO_UPDATE=false`). In mode off it gives `open_env` (the
  app's environment with `venv_env`; the GitHub tokens stay). Both add
  `WOCAI_CALLS` and `WOCAI_PROJECT`. In sandbox mode, stop 1 comes
  first (`_check_version`: `check_copilot`, and the version must be in
  `sandbox.TESTED_VERSIONS`, read at each start; else `SandboxRefused`
  "Sandbox stop (the version): …"), and after the run stop 6
  (`watch.finish`: all policy files again; with `ended_by_itself`, also a
  shell start with no complete and a dropped line) puts its reason into
  `CopilotRun.sandbox_stop`. In sandbox mode `--share` names
  `<attempt folder>/session.md` (`SESSION_FILE`; the host writes it, F32),
  and before the folder goes `run_with_grant` puts into the run
  `sandbox_seen` (`watch.seen`: a policy of the session was read and was
  Wocai's), `copilot_version` (from stop 1; also `runner.observed_version`
  for `GET /api/runtime`) and `records` (`AttemptStore.records`:
  `session.md`, the policy files and the files of `sandbox-denials`, at
  most 16 MiB each). The caller copies the records with
  `WriteCopilotRecord` (a trail command: no history entry; only the
  names `<run>/<stage>/copilot-session[-n].md`, `<run>/<stage>/sandbox-*`,
  `assistant/turns/<turn>-session.md` and `assistant/turns/<turn>-sandbox-*`):
  a stage as `copilot-session<suffix>.md` and `sandbox-<stem><suffix>.<ext>`
  (`record_name`), a turn as `<turn>-session.md` and `<turn>-sandbox-<name>`.
  The `sandbox-*` records of older attempts are read-only for a later
  attempt (`_stage_lists`). Then in every case (`finally`) it stops the
  exchange and removes the folder, and gives `(CopilotRun, None)` or
  `(None, reason)` when Copilot could not start, its version is not a
  checked one, or a path of the lists failed its check
  (`SandboxRefused`). `copilot_end(ran, unavailable, limit, unit)` gives
  the run or `("copilot_error" | "time_limit", reason)`, with the same
  texts for a stage and a turn; a `sandbox_stop` comes first, and a
  stage's `_outcome` puts it before a recorded `finish-stage`.
- **The watch** (`SandboxWatch`, `copilot/sandbox.py`): stop 3
  (`stderr_line`: a line with "sandbox" and a word of not available,
  ignored or failed to start); stop 4 (at each tool start and each shell
  complete, the policy files that are new or changed (by name and
  content), from `AttemptStore.policy_files`:
  `home/session-state/*/policies/*.json`, at most 64 files of 1 MiB, read
  in the watch's own threads (`_WATCH_POOL`, never the exchange's pool);
  `compare` gives a stop for a path that Wocai did not list, a listed path
  that is missing or a denied path; Copilot's own paths are allowed in
  their measured form only (F4): `home/session-state/<id>/files`
  read-write, `home/session-state/<id>/events.jsonl`, `home/logs` and
  `%LOCALAPPDATA%/copilot/pkg/<platform>/<version>/builtin` of a version
  of `TESTED_VERSIONS` read-only; a file that does not parse is read again
  later, and only `finish` (strict) refuses it; a shell complete with no
  policy file is a stop); stop 5 (a shell complete, by its marks or by the
  `toolCallId` of a shell start, without `sandbox_applied`); stop 6
  (`finish`; the open shells and a dropped line count only after an exit
  with code 0). A fault of the watch is a stop ("the watch", `fault`), and
  the readers catch it and read on. Each reason is
  `stop_text(<stop>, <text>)`: "Sandbox stop (<stop>): …".
- **The event module** (`events.py`): the only module that reads a raw
  Copilot line. The map (an assumption until the probe):
  `assistant.message` → `message`, `tool.execution_start` → `tool`
  (`toolName`, `arguments`), `tool.execution_complete` → `output`
  (`result.content`, `toolName`), `result` → `final`, `error` /
  `session.error` → `error`; anything else → `raw` with the whole line.
  A tool event also gives `call_id` (`toolCallId`), `shell` (a name of
  `SHELL_TOOLS`, `shellToolInfo` on a start, `shellExecution` on a
  complete) and, on a complete, `sandbox_applied`
  (`toolTelemetry.properties.sandboxApplied == "true"`; measured, F20).
  `event_log(prefix, event)` gives Wocai's log line (kinds `message` for
  message and final, `tool`, `output`, `raw`, `error`; each text cut at
  `LOG_TEXT_CAP` = 4,000 characters).
- **The check** (`check.py`): `check_copilot` locates the program, starts
  `<argv> --version` contained, waits at most `VERSION_TIMEOUT_S` = 20 s,
  kills the tree, and answers `CopilotCheck{found, path, version,
  message, account}`; it never raises for a missing, broken or slow
  Copilot. `account` is `stored_account(copilot_home())` (the store, in
  `store/attempts.py`): the `login` of `lastLoggedInUser` in Copilot's
  `config.json`, a read that spends no request.
  `CopilotChecker` keeps one task: callers that come while it runs share its
  result (`asyncio.shield`), ruling R24. `POST /api/copilot/check` uses it
  (a POST since ruling R34, F16: the route starts a process, and the
  Origin guard covers only the methods that write).
- **The sign-in** (`login.py`, SPEC §8): `CopilotLogin.start` starts
  `<argv> login --device-code` contained (`start_contained`), with the
  environment of the app, standard input closed, standard error on
  standard output and the temporary folder as its working folder. It
  answers when the line "To authenticate, visit <URL> and enter code
  <code>" came (`parse_code_line`: only `https://github.com/…` with no user
  part and no port, at most 200 characters, and a code `XXXX-XXXX`), or
  when the sign-in ended: another URL or code (one fixed message that shows
  neither), no such line in `FIRST_LINE_S` = 30 s, or an output that
  closed before it (no wait for the end of the program). A call while a
  sign-in waits gets its state. A lock (`_lock`) keeps a start and a
  Cancel apart: a start during a Cancel waits for its end, then starts a
  new sign-in; a Cancel during the start answers the pending POST with
  `idle`. Exit code 0 is `signed_in` (the account read again); another
  code is `failed`: "Copilot CLI stopped with exit code <n>. Its last
  line: <line>" (at most 300 characters). Each line of a message goes
  through `_redact`: the code and each text of the form of a code become
  `[code]`. `LIMIT_S` = 15 minutes from the start ends the tree (`failed`,
  "The code was not used in 15 minutes. Start the sign-in again.").
  `cancel` (DELETE) ends the tree and the state is `idle`; `aclose` ends it
  when the app stops (the lifespan). The state is in memory only, and no
  line of Copilot's output goes to a log. `POST`, `GET` and `DELETE
  /api/copilot/login` use it, with `Cache-Control: no-store` (also on the
  check); the Origin guard covers the POST and the DELETE. What Copilot
  prints at the end and its exit code at success are not measured:
  `.docs/copilot-connection.md`, "The end of the sign-in button".
- **Changes after the probe** go into `events.py` (`parse_line` and its
  tests), `copilot_args` (a blocked flag) and `tests/fake_copilot.py` (so
  the tests use the real format), as `.docs/copilot-connection.md`
  describes. The first real sign-in through the button can change
  `login.py` (the same file, "The end of the sign-in button").

### The `wocai` command and the exchange (SPEC.md §6a; sandbox design §5.1)

There is no token and no HTTP route for the command. The folder of the
attempt names the attempt, so the author of each call.

- **The attempt folder** (`store/attempts.py`, `AttemptStore`):
  `<config root>/attempts/<16 hex>/` with `held` (open while the attempt
  lives: Windows then refuses a rename of the folder), `calls/` and
  `taken/`; in sandbox mode also `home/` (`COPILOT_HOME`: the policy
  `settings.json` and the sign-in keys `config.json`, on no list of the
  policy) and `tmp/` (`TEMP` and `TMP`, read-write), from
  `write_policy`. `make` before Copilot starts (a cancel during the make does
  not stop it: the new folder is removed when it is there); `remove` at
  the end (`rmtree`,
  five tries; a folder that stays is a log line, never a failure). A
  folder that cannot be made, or a `tools.json` that cannot be written, is
  a fault of Wocai: the OSError goes up, and the run records
  `internal_error` (a turn: a failure with the exception). `sweep`
  at the start of the app renames each old folder to `<name>.<8 hex>.gone`
  and removes it, and skips a folder whose rename Windows refuses (an
  attempt of another app on the same config root). The file side of the
  exchange is here too: `write_tools`, `pending`, `take`, `read_request`,
  `answer`. Each of these blocks, and the exchange calls it only in a
  worker thread. `write_tools` keeps `calls/tools.json` open until
  `remove` (no delete sharing), so `calls/` is never empty and Windows
  refuses to make it a junction (ERROR_DIR_NOT_EMPTY); `pending`, `take`
  and `answer` also check that `calls/` is a plain folder
  (`CallsFolderRefused`).
- **`cli.py`** uses the standard library only (it must not import the
  store: `TOOLS_FILE`, `REQUEST_SUFFIX`, `RESPONSE_SUFFIX`, the 128-bit id
  and `CALLS_VARIABLE` are written in both places, with a "keep equal"
  comment, and `test_cli.py` checks them). It reads `WOCAI_CALLS` (exit 3
  when it is not set or the folder is gone), reads `calls/tools.json` and
  builds one argparse parser from the spec's JSON schema (scalars typed;
  an array of scalars is an `append` option; an object or a list of objects
  is JSON; `@file` reads UTF-8 with a BOM ignored; `--args-file` merges, the
  command line wins). A `tools.json` of a wrong shape is exit 3. A call
  writes `{name, arguments}` to `<id>.request.tmp`, renames it to
  `<id>.request.json` (`<id>`: 128 random bits in hex; a refused rename is
  tried again for about 2 s), and polls every 50 ms for `<id>.response.json`, with no
  time limit (the attempt has one). It reads and removes the answer, prints
  `content`, and exits 0 (`done`), 1 (`said_no`) or 3 (`refused`, with the
  app's message on stderr; also an answer that it cannot read); a usage
  error is exit 2. When `calls` goes
  during the wait, it exits 3.
- **`copilot/exchange.py`** (`Exchange`, no file call of its own): one
  task per attempt checks `calls/` every 100 ms. Every file call runs in a
  thread of the exchange's own pool (`in_pool`, 8 threads; not the
  default pool, which the import staging uses), never on the event loop:
  code in the attempt can make a file call in `calls/` wait as long as it
  wants (a batch oplock on a request or an answer name), and on the loop
  that would also stop the time limit and Stop. In a thread only that call
  waits, and `kill_tree` at the time limit ends the code and its oplock.
  The seven rules: (1) no token, the task holds the `Grant`; (2) a request
  is moved into `taken/` first and read only there, and a failed move
  means no dispatch, so a request runs one time; an id whose move can
  never be made is never looked at again (`_skip`, which holds only such
  ids), and an id that stays held is given up after `MAX_TAKE_TRIES` (50)
  checks, with the error answer "Another program held this request, so
  Wocai did not run it. Run the command again."; (3) one task per
  request, the check never waits for `dispatch`, at most `MAX_IN_FLIGHT`
  (16) calls of one attempt at one time, and at most `SLOTS_PER_ATTEMPT`
  (2) reads and answers of one attempt in the pool at one time (an
  `asyncio.Semaphore` of the exchange), so one attempt cannot hold every
  thread of the pool; (4) regular files only (a name that `fullmatch`es,
  no link, no reparse point, one hard link), at most `MAX_TAKEN_PER_CHECK`
  (16) per check, and a name that is skipped does not count; (5) a read to
  32 MiB plus one byte and a typed model (`CallRequest`, `extra="forbid"`),
  in a worker thread; the read comes first, and only the parse of a
  request over 1 MiB waits for one of the two parse slots of the whole app
  (`_PARSES`); and an error answer for bad JSON, a wrong shape
  (the message and the place, never the input, and not the name of an
  unknown key), a `PathError` and every other exception of `dispatch`;
  (6) an answer is written in `taken/` and renamed into `calls/`, with 3
  tries 100 ms apart in the worker thread, and a folder that is gone is
  accepted; (7) `stop` (async) ends the check, does not cancel the calls in
  flight (so `_RecordFirst.settled` waits for them), and answers each
  request that waits then with "This wocai call belongs to a stage or turn
  that has ended."; a request that was taken but not yet given to its tool
  gets the same answer (the check of `_ended` is directly before
  `dispatch`). A check that fails is one full log line and then debug
  lines; a `calls/` that is not a plain folder stops the check with one
  log line.
- **The toolsets behind an exchange.** A stage grant has `StageToolset`
  (`finish_stage`, `fail_stage`), author `agent_run/<run id>`. A turn grant
  has `_RecordFirst(AssistantToolset)`, author `assistant/<turn id>`;
  `_RecordFirst.dispatch` reconciles the project first, so the history is
  in the order in which Copilot worked, and counts the calls in flight
  (`settled`). The exchange gives the toolset `ToolCall(name, arguments)`
  with the arguments as the dict that `CallRequest` checked.

### Script runs and the Job Objects (SPEC.md §5, §11)

- **`start_contained(*args, **kwargs)`** creates the process suspended,
  makes a new Job Object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, assigns
  the process, then resumes its threads (fail closed when no thread was
  resumed). The job is kept with the process. **`kill_tree(proc, grace_s)`**
  terminates the job, waits at most `grace_s` for the exit, and never
  hangs. Every process that the child starts is in the job, also a
  grandchild whose parent has ended (ruling R11). The runner, the check and
  the executor use the same two functions. A job that the app does not
  close ends with the app (kill on close).
- **`LocalScriptExecutor.run`** starts `<venv>\Scripts\python.exe <script>
  <args>` with cwd = the run folder (ruling R12), stdin `DEVNULL`, the
  environment of `_child_env` (the app's, without `COPILOT_GITHUB_TOKEN`,
  `GH_TOKEN`, `GITHUB_TOKEN`, `GH_ENTERPRISE_TOKEN`,
  `GITHUB_ENTERPRISE_TOKEN`, `WOCAI_CALLS`; `venv_env`: the venv first on
  PATH, `VIRTUAL_ENV`, `PYTHONUTF8`, `PYTHONDONTWRITEBYTECODE`,
  `PIP_NO_INDEX`; and `PYTHONUNBUFFERED`), captures each stream up to the output cap
  (with a note), waits for the time limit, then gives the job 0.5 s
  (`_SETTLE_S`) to end by itself: a process that is left is killed, and the
  result is `killed` with a note in stderr. A Python that does not start is
  `ScriptStartError` (the run fails `infrastructure`).
- **The caps** (`refuse_oversized_arguments`, `refuse_nul_arguments`): at
  most `SCRIPT_ARGS_MAX` = 256 arguments, each at most
  `SCRIPT_ARG_MAX_CHARS` = 4,096 characters, `SCRIPT_ARGS_MAX_TOTAL_CHARS` =
  32,000 in total (below the Windows command line of 32,767, the user's
  decision of 2026-10-27; the count is of the arguments only, so with the
  paths of Python and the script, the spaces and the quotes, a run near the
  cap can still pass 32,767 and then fails at the start with
  `ScriptStartError`, `infrastructure`); a NUL is `invalid_name`. `ScriptRunBody` in
  `api/runs.py` declares the same caps, so the route answers 422. The run
  manager checks them again for every caller (the Assistant's `run_script`
  too), before a run folder is made.
- **Script runs** (`RunManager.start_script` → `_drive_script`): the path
  must be a `.py` resolving under `agents/<agent>/`; the run folder, the
  report header and `run.json` (`kind="script"`, `ScriptRecord`,
  `ScriptLimits` from `Defaults`) are written before the script starts; the
  streams go to `stdout.txt` / `stderr.txt` and their ends to `run.log`;
  `ScriptRecord` gets the exit code, `ended` (`exit`, `timeout`, `killed`,
  `cancelled`, `infrastructure`), the duration and `made` (at most 200
  names). Status: exit 0 `finished`, else `failed`; a cancel `cancelled`.
  `resume` refuses a script run. Script runs and a workflow run of one agent
  run together.

### Stage runs and Save a copy (SPEC.md §4, §5, §11)

**A stage run** (`kind: "stage"`) runs one stage of an agent's workflow in a
new run folder. All starts go to `POST /projects/{p}/agents/{a}/stage-runs`
with `{stage}`, then to `RunManager.start_stage`.

- **The planner** (`runtime/stage_run.py`) is pure: no I/O, no clock.
  `choose_source` takes the runs of the agent as read and chooses one
  source: the workflow run that holds every needed stage (`holds`) with the
  latest finish time of the last needed stage (`made_at`), then the newest
  run; with none, the refusal `upstream_not_produced` names the stage that
  must run first. It also gives the warnings. `check_files` checks the
  source files with the sizes the store measured (`regular_file_sizes`): a
  file that is gone or not regular → `upstream_not_produced`; more than
  256 MiB in one file or 1 GiB in all → `copy_too_large`. `plan_view` makes
  the `StageRunPlan` of `GET …/stage-runs/plan?stage=` (a refusal is in the
  body, 200).
- **The start** (`_check_stage_run` with the claim): not stopping, the agent
  and the stage, `agent.json`, the wiring, no live workflow run of the agent
  (`run_in_progress`, both directions), then the source rule and the source
  files. A refused start leaves no run folder. The folder, `run.json` with
  its `StageRunRecord` and the header (`report.stage_run_header`) are
  written, then the route answers.
- **The copy** (`CopyRunFiles`, `in_thread`, `NEVER_UNDOABLE`) copies each
  declared path to the same relative path, through `confined.write_stream`
  (regular files only, a copy never a link, the read stopped at the limit
  plus one byte), never over a record of the run (by name, and by file when
  the target exists: an 8.3 alias or a hard link of a record is refused).
  `run.log` gets the record's `[warn]` lines (first start only), then the
  `[copy]` line. A failed copy ends the run `failed` ("The copy from run <S>
  failed: <detail>.").
- **The stage** then runs through `_drive` with one stage. The prompt adds
  the stage-run line, and the earlier results' section is "Made by the
  earlier stages (copied from run <S>)".
- **Resume** copies again only when `copy_done` is false; a gone source →
  `not_found`; a copied path outside the run folder → `name_conflict`
  (`runstate.source_path`).

**Save a copy** (`SaveCopy`, `POST /projects/{p}/copy` with `{path,
stamp}`): the browser sends `stamp` (`YYYY-MM-DD-HHMM`, local time); the
server checks its form only. The copy goes into `files/` as
`<stem>-<stamp><suffix>`, then `-2`, `-3` … (`fit_name` keeps 255 characters
and 255 bytes). `assert_copy_source` accepts a path under `files/` or
`agents/` with a name below it, and refuses a store-owned path, a temp
name, `..` or a name the app cannot use (`copy_source`, 400). A link →
`path_outside_project`; a folder, a special or a missing file → `not_found`;
more than 100 MiB → `file_too_large`. `Tx.copy_new` streams into a temp
file and ends with `confined.write_stream_new`, whose last step is
`rename_with_retry`: on Windows `os.rename` never replaces a file, a folder
or a link, so a name that is taken (`FileExistsError`) goes on to the next
name. The handler runs in a separate thread under the project lock. The
copy is one undoable user entry; the watcher records no second entry.

**The project lock and a thread.** A command with `in_thread` (`CopyRunFiles`,
`SaveCopy`) runs in a separate thread while it holds the project lock. An
undo, a redo or an undo-turn that waited behind it is checked again under
the lock (`_fresh_revert` → `history_out_of_date`; `Revert.guard` → the
route's guard again: `turn_in_progress` or `run_in_progress`).

### The Assistant (SPEC.md §6)

`assistant/service.py`'s `AssistantService` runs one turn as one Copilot
process, the same shape as `RunManager`: `start` claims the project (one
turn per project, `turn_in_progress`) before its first await, `_open`
validates the attachments (at most `ATTACHMENTS_CAP` = 20, each a file in
the project), reconciles the project, mints the turn id, writes the
`[start]` log line and the `running` record, builds `AssistantToolset` and
`turn_prompt`, sets the live view, notifies, and spawns the supervisor.
`_drive` writes the prompt (`WriteTurnPrompt`, `assistant/turns/<id>.md`),
picks the mode of the runner — in sandbox mode `_turn_lists` (read-write
`TURN_READWRITE` = `files`, `agents`; read-only `assistant` and each
`agents/<a>/runs`, and as `files` `canvas.json` and each entry named
`agent.json` in any case and of any kind (a link fails its check);
`clean` = the project folder; a missing `runs` is made first with
`CreateRunsFolders`, a record that is never undoable), in mode off
`turn_open` (the one add-dir = the project folder; `turn_deny_writes`:
`canvas.json`, `history`, `assistant/transcript.jsonl`,
`assistant/transcript.md`, `assistant/assistant.log`, `agents/*/agent.json`,
`agents/*/runs`, absolute) — and calls `run_with_grant` with cwd = the
project folder, `--share assistant/turns/<id>-session.md`, the model
`Defaults.assistant_model`, the turn grant and the limit `Defaults.turn_time_limit_minutes * 60`. `observe`
appends one `assistant.log` line per event, appends a `Step` (`_step_for`)
to the live view and keeps the newest `LIVE_STEPS` = 50, appends each
message's full text to `view.messages`, and notifies. `_outcome` gives
(status, reason, reply): the reply is the final message, else the last
message. The supervisor waits at most `CALLS_SETTLE_S` = 10 s for the
`wocai` calls that are still in flight (`_RecordFirst.settled`), reconciles
the project once more, while the turn is still live, then `_finish` writes
the terminal record and the `[end]` line. **Stopping:** the lifespan calls
`AssistantService.stop` beside `RunManager.stop`; it cancels each live
turn's inner task (which ends Copilot's job), and the supervisor reconciles
the project and writes `[end] <id> interrupted: the backend stopped` but no
terminal record, so the turn reads back `interrupted`. From then on `start`
refuses with `backend_stopping`.

**Direct edits.** The watcher's `live_turn_for(project)` gives the turn id
while the turn is live; every disk edit in the project then gets the turn
as author, except a workspace write of an agent with a live run (that
run's). `_direct_changes` reads the turn's `ReconcileDiskChange` entries
and gives "wrote <path>" / "deleted <path>" changes; `_finish` merges them
with `toolset.marked_changes()` in history order (by `seq`) into the
changelog (`changelog.summarize`).

**The toolset.** `AssistantToolset` (`assistant/tools.py`): twelve tools
in sandbox mode (`SANDBOX_TOOL_SPECS`), thirteen in mode off
(`ASSISTANT_TOOL_SPECS`, with `run_script`), from `RunManager.sandbox`;
`dispatch` refuses a tool that `specs()` does not give. The tools work on
the same store commands the routes use, authored
`Author(kind="assistant", id=<turn id>)`. `run_script` (mode off) starts a
script run through the run manager and waits for the script's limit plus
30 s; in sandbox mode `RunManager.start_script` refuses with
`sandbox_mode`. No
tool reads or writes a file: Copilot does that with its own tools.

**A stage with no node.** A run finds its stages from the workflow folders
(`stage_folders`), not from the nodes, so a folder with no node still runs
(BUG-050). `get_canvas` gives each agent's `stages` in the order of
execution, `stages_not_on_canvas`, the ones with no node, and `stages_error`:
null, or why no run can start. A folder with no stage number
(`workflow_folders`) stops every run, because `stage_folders` refuses it, but
it hides no numbered folder from these lists. `remove_node` without
`delete_backing` keeps the folder; its result and its changelog say that the
stage still runs. `delete_stage` applies `DeleteStage`, the command of the
DELETE route, with the same live-run guard. `_delete_stage` accepts only the
exact name of a real numbered folder of the agent: `PurePosixPath` drops a `.`,
so `.` alone would name the workflow folder, and NTFS finds a name in another
case but the node stays. The tool also sets `must_be_undoable`: a file above the history
cap refuses the delete before anything goes, because undo could not restore
it. The refusal names the file and its size. The delete of a stage row does
not set it: that delete goes through, and its entry cannot be undone.

**What the UI gets (BUG-052).** `ProjectView` gives the same facts from the
same source (`_stage_listing` in `store.py`): an agent `NodeView` has
`stage_folders`, `stages_not_on_canvas` and `stages_error`, and
`agents_not_on_canvas` lists the agent folders with no node. `get_canvas`
compares these names exactly. A name that the app cannot use is left out of
the lists: `workflow_folders` counts it as a stray folder, so `stages_error`
says so and a run refuses it, and `agents_not_on_canvas_hidden` counts such
agent folders. An empty stage or agent folder made or removed outside the
app has no file event of its own, so `_reconcile_disk_change` gives a canvas
refresh with no history entry.
`_stage_stays` folds on purpose: it asks what stays on disk, not which folder
has a working node. `PlaceStage` (`POST .../stages/{folder}/node`) gives a
numbered folder its node. It changes only `canvas.json`, so a live run does
not stop it. When the one node on that folder is a stage node of the same
agent, spelled in another case, it repairs that node: the node keeps its id
and its edges. `frontend/src/canvas/stages.ts` `stageRows` merges the stage
nodes and these folders in stage order. A reorder sends `stage_folders`,
not the rows, so a stage node whose folder is gone has no up and down action.

**The exact agent name.** `require_agent` (`commands/agents.py`,
`ProjectStore.require_agent`) accepts only the name of a real folder under
`agents/`, as the disk spells it. `assert_no_live_run` compares names as text,
but NTFS also opens the folder for another case and for its 8.3 name. So the
check comes before the guard: in `RunManager`, in `add_node` and `delete_stage`,
in the routes that take an agent (`assert_free_agent` in `api/objects.py`, also
for the paths of the move route), and in the handlers of the agent, stage,
script and settings commands.

A node's path gets a stricter check: `require_exact_path`
(`commands/agents.py`) needs each component that exists to be in the listing
of its parent folder, in `_repoint_node`, `_place_file`, `_remove_node` (with
`delete_backing`) and on both paths of `_move_file`. A name that no folder has
passes, because a node can point at a missing path. `agent_of` folds the first
folder, because NTFS opens `Agents/x` for `agents/x`: the guards and
`_agents_touched` of undo and redo use it, and that check also reads the target
of a move. `_remove_node` also refuses `.` and `agents`, because such a delete
would take the project or every agent, and it refuses a folder under an input
or script node. `_drop_subtree` folds, because NTFS finds a node in another
case in the deleted folder. When a folder
has the name in another case (a rename in Explorer), the name stays refused,
and the error names the spelling on disk.

**The exact project and stage names (BUG-053).** `require_project`
(`commands/files.py`) does the same for a project id, by a listing of the
projects root: `project_root`, `_rename_project` and `_delete_project` use it.
`_require_stage_folder` (`commands/agents.py`) does it for a stage folder in
`_rename_stage` and `_create_script`. `require_run` (`commands/runs.py`) does
it for a run folder, in `DeleteRun` and in `resume`, which held a run under
its 8.3 name. `_status_for` gives "missing" for a node path with another
spelling, through listings cached for one view. `_repoint_node` keeps an agent
node on an agent folder path and a stage node on a stage folder path of its
parent. An input or script node must fit `_node_type_for`, the rule of
PlaceFile and MoveFile, and it cannot stand on a folder. An agent node takes
its stage nodes with it. When no other agent node stands on the target, the
nodes under the target are no collision, so a node that moved can move back.
A move that would put two nodes on one path is refused.

**The live-run guard under the lock.** A route or a tool does the check before
the lock. A `GuardedCommand` (`commands/base.py`) carries the same check in its
`guard` field, and the handler does it again under the lock, as for
`Revert.guard`, because a run can start while the command waits behind a copy.
`MoveFile` is such a command. `RenameProject` and `DeleteProject` have a
`ProjectGuard` with no argument, which checks for a live run and a live turn.
`DeleteRun` has a `RunGuard` (`RunManager.assert_run_not_held`), which sees a
run that is starting too.
These commands have it: `CreateStage`, `RenameAgent`, `DeleteAgent`,
`RenameStage`, `ReorderStages`, `DeleteStage` and `RemoveNode` (with
`delete_backing`). `MoveFile`, `RenameProject` and `DeleteProject` do the check
before the lock only.

**A held file in a folder delete.** `Tx.rmtree` captures each file first, and
it adds its ops only after the capture. When a program holds a file with share
mode 0, the capture stops there: nothing goes, and there is no entry.
`shutil.rmtree` stops at a file that a program holds open and leaves the rest.
`Tx.rmtree` then keeps only the ops of the paths that really went, and it takes
each path that stayed out of `over_cap`. So the partial entry is true and its
undo restores just that. A file above the cap that went still makes the entry
not reversible. A tool's error names the held file (`_failed_path`). For a
partial entry it also says that part of the folder went and if undo restores it.

**The prompt** (`assistant/prompt.py`): `INSTRUCTIONS` in sandbox mode and
`OPEN_INSTRUCTIONS` in mode off (identity, object model, house style — the
twelve rules of `.docs/conventions.md`, kept in sync by hand — and the
working agreement; they differ only in how a script is tested:
`SCRIPT_TEST_SANDBOX` runs it in the shell, with `$env:TEMP`, no network,
no `git` and no `node`; `SCRIPT_TEST_OPEN` uses `run_script`). The stage
prompt adds `SANDBOX_AGREEMENT` to its working agreement in sandbox mode
(`stage_prompt(sandbox=...)`). `turn_prompt` (the turn's
time limit and what to do with it, the snapshot of `get_canvas` as JSON,
the last `PRIOR_TURNS` = 10 turns as text, the user's message, the
attachments). Pure: no I/O.

**The record.** `store/transcript.py` holds `TurnRecord` (status, the
Copilot `model`, `user_text`, `attachments`, `reply_text`, `messages`,
`changes`, `changelog`, `reason`), `TurnView` (+ `steps`) and the `## Turn
<n>` format. `RecordAssistantTurn` appends a `transcript.jsonl` line and,
for a terminal record, the `transcript.md` section; `list_turns` keeps the
last line per turn and reads a `running` record with no live task as
`interrupted`. `GET …/assistant/turns` is paged (`before`, `limit` 1..50,
`has_more`; `list_turns_page` reads the file backwards). The live view is in
memory; the messages of an interrupted turn are only in `assistant.log`.

### History (SPEC.md §7)

**The log.** `store/history.py` holds `LogFile`, `BlobStore` (content-addressed;
a blob id that is not a sha raises `history_unavailable`) and `HistoryIndex`
(the in-memory entries per project; `derive` computes the `Cursor`). There
is no cursor file. `UNDOABLE_KINDS = {user, assistant, disk_edit}`: a run's
entries are on record and never captured. A trail write is never captured
too, with any author (see "The three handler tables"). Everything read from
`history/` is validated at load, and a bad line or entry is dropped, never
repaired. The revert's dry run refuses any op on a store-owned path. A
command that raises after `Tx` has written leaves a **partial entry**
(`failed` set), so the log never lags disk. A `disk_edit` entry records
`during_runs`.

**Revert.** `Revert(entries, later, force, redo)` in `store/revert.py`,
applied through `apply`: the dry run walks the ops on a simulated view and
collects `Conflict`s; `force` skips them into `skipped`; a formatting-only
`canvas.json` hand edit is skipped with a note (`_formatting_only`). Undoing
an agent's creation while its `runs/` holds runs is refused; `DeleteRun` is
the escape hatch.

**Turns.** `ProjectStore.turn_range` finds the turn's own entries (author
`assistant/<turn id>`: the `wocai` calls and the watcher's entries of the
turn) and selects the range from the first of them to the head; `undo_turn`
reverts it as one `Revert`, so history stays linear.

**The watcher.** `store/watcher.py` runs one `watchfiles.awatch` over the
projects root (native events on NTFS; `WOCAI_WATCH_FORCE_POLLING=1` polls
every `WOCAI_WATCH_POLL_MS`). The recording surface (`mirror.on_surface`):
`canvas.json`, `files/**`, and each agent's `soul.md`, `agent.json`,
`workflow/**` and `workspace/**`; not `runs/`, `history/`, `assistant/` or
temp names. `reconcile_project(project)` is the scan that the Assistant
service calls. `store/mirror.py` keeps the last-known sha, size and mtime of
every surface file and its bytes (up to 1 MiB) in the blob store.

**Caps and pruning.** Four `Defaults` fields, edited in Settings → History:
`history_max_entries` (2000), `history_max_bytes` (256 MiB),
`history_blob_cap_bytes` (8 MiB), `history_mirror_cap_bytes` (1 MiB).
`HistoryIndex.prune` runs after an `apply` that crosses a cap.

**The API and the panel.** `api/history.py`: `GET /history` (newest first,
at most 200, plus the cursor), `POST /history/undo`, `/redo` (`expect`,
`force`) and `/undo-turn`; `GET /history/turns/{id}` answers what "Undo
this turn" would revert. `HistoryControls`, `HistoryPanel`,
`ConflictDialog` and the per-turn undo in `TurnFooter`.

### The three handler tables

`store/commands/` registers commands in **three** tables, and
`ProjectStore.apply` picks whichever matches:

- `PROJECT_HANDLERS` — `CreateProject`, `RenameProject`, `DeleteProject`,
  `ImportProject`: the projects root, no canvas of their own.
- `CANVAS_HANDLERS` — the store loads `canvas.json`, hands it over for
  in-place mutation and writes it back (every object and graph command,
  `ImportFiles`, `UpdateAgentSettings`, `Revert`).
- `FILE_HANDLERS` — **write files and never load the canvas** (`WriteFile`,
  `SaveCopy`, `DeleteFile`, `AppendFile`, `AppendAssistantLog`,
  `RecordAssistantTurn`, `WriteTurnPrompt`, `CreateRunFolder`,
  `WriteRunState`, `DeleteRun`, `CopyRunFiles`, `ReconcileDiskChange`).

The third table exists because a stage appends one `run.log` line per
Copilot event. All three are reached only through `ProjectStore.apply`,
under the same per-project lock, with the same `Author`. Every handler
writes only through `Tx`. Trail writes (`TRAIL_COMMANDS`: `WriteRunState`,
`AppendAssistantLog`, `RecordAssistantTurn`, `WriteTurnPrompt`, and an
`AppendFile` onto a runtime-owned name in a run folder; the check is `_is_trail`
in `store/store.py`) produce no entry and no before-content copy, with any
author: the file is the record, and no entry cites a copy (BUG-049). These
files are not on the mirror's surface, so the watcher makes no copy of them
too. `CreateRunFolder`, `CopyRunFiles` and `DeleteRun` (`NEVER_UNDOABLE`) are
logged but never reversible.

### Export and import of a project (SPEC.md §3, §4, §11)

**Export** has two steps. `POST /api/projects/{id}/export` refuses while a
run (`run_in_progress`) or a turn (`turn_in_progress`) works in the project,
reserves a place in `ExportTickets` (one per project, two for the app, else
`export_busy`), and runs `ProjectStore.export_snapshot` under the project
lock, synchronously (no suspension inside the lock). `plan_export` walks the
app's parts through `confined`; `write_export` writes the zip from the bytes
it read, with `canvas.json` and each `agent.json` written again from the
parsed model, and the manifest of version 3. A content or a size that an
import would refuse is `export_refused`; the count limits give `warnings`.
The answer is a single-use token (128 bits, 10 minutes, bound to the
author) and the facts. `GET /api/exports/{token}` streams the file once
(cross-site refused); `DELETE` gives the slot back. There is no key scan.

**Import** is one request: `POST /api/project-imports` (its own body limit,
1,032 MiB; the body is a temporary file). `ProjectStore.import_project`
(one at a time, `import_busy`) runs `read_zip_directory`, `plan_import`
(every name, type and content rule; version 3 only) and `stage_import` (a
new `.wocai-staging/<hex>/` through `confined`, each entry read to its end,
`canvas.json` and `agent.json` written again, the mirror filled) in a
thread, then `ImportProject` through `apply` renames the staging folder
onto the first free id (`rename_with_retry`, which never replaces). The
answer names the new id and each agent's Copilot model (`ImportedAgentView`).

### Config and the Copilot settings (SPEC.md §8)

`store/config.py`'s `ConfigStore` reads `<config root>/app.json` strictly
(`AppSettings` and `Defaults` have `extra="forbid"`; ruling R23): a file
that does not parse, a key or a value that the app refuses gives
`invalid_config` (409) with the file and the field. `create_app` reads it,
so a bad file stops the start. `ConfigStore` is deliberately not routed
through `ProjectStore.apply`: config is not project state. `Defaults`:
`copilot_path`, `agent_model` and `assistant_model` (`CopilotModel`: at most
`COPILOT_MODEL_MAX_CHARS` = 100, no leading "-" and no whitespace, because
the text is the value of `--model`; `AgentSettings.model` and the agent
settings route use the same type), `stage_time_limit_minutes` (20, 1..600),
`turn_time_limit_minutes` (15, 1..120), `script_timeout_s` (120),
`script_output_cap_bytes` (65,536), and the four history caps.
`Defaults.sandbox` (`StrictBool` or None, `exclude=True`) is the mode of
SPEC §5: None (no key) and true are sandbox mode, false is mode off
(temporary, TASK-094 deletes it). `sandbox_mode()` gives it; `create_app`
reads it one time and gives it to `CopilotRunner`, so a change needs a
restart. Only a hand edit sets it: the API never gives it (`exclude`), a
`PUT /api/config/app` that carries it is refused with `sandbox_setting`
(400), and `save_app_settings` writes the key back as the file holds it
(and refuses with `invalid_config` when the file is not valid now, because
the key that it holds is not known). The frontend edits the other settings
in one draft (`settings/sharedSettings.ts`) across the
Copilot, Scripts and History sections. `AgentSettings` (in `agent.json`)
has `model` and `time_limit_minutes` with the same bounds.

### Errors (SPEC.md §12)

`main.py` maps error codes to HTTP status at the one envelope boundary
(`_STATUS_FOR_CODE`); a code missing from that table would silently become a
400.

| Code | Status | Raised when |
|---|---|---|
| `path_outside_project` | 400 | an absolute path, a link or junction at a component, a link loop, a path that resolves outside |
| `invalid_name` | 400 | a name Windows cannot use, `..`, a name over 255 characters or bytes, a path over 4096 bytes, a NUL in a script argument |
| `store_owned` | 400 | a write to `canvas.json`, `history/` or `assistant/` |
| `not_found` / `project_not_found` | 404 | a path inside a project / a project id |
| `name_conflict` | 409 | a name that exists; a resume that cannot be done |
| `invalid_edge` | 409 | an edge that the rules do not allow |
| `out_of_scope` | 403 | a `finish_stage` output that is not in the run folder |
| `run_in_progress` | 409 | a second workflow run of an agent, a resume, a delete, a structural edit, an undo on a touched agent, a rename, delete or export of the project while a run is live |
| `upstream_not_produced` | 409 | the wiring names an upstream Output with no file; no stage; a stage run with no source, or a gone source file |
| `turn_in_progress` | 409 | a second turn; an undo, a rename, a delete or an export during a turn |
| `nothing_to_undo`, `nothing_to_redo`, `history_conflict`, `history_out_of_date`, `history_unavailable` | 409 | the history (§7) |
| `forbidden_origin` | 403 | the Origin guard |
| `write_conflict` | 409 | a `PUT /file` whose `base_sha` does not match |
| `unsupported_media_type`, `file_too_large` | 415, 413 | `GET /raw`; a file over a limit |
| `backend_stopping` | 503 | a run start or resume after `RunManager.stop` began |
| `arguments_too_large` | 400 | script arguments over the caps (the route answers 422 first) |
| `invalid_config` | 409 | `app.json` or a user's `settings.json` that is not valid; a save of the settings over an `app.json` that is not valid |
| `sandbox_setting` | 400 | a `PUT /api/config/app` that carries `defaults.sandbox` (only a hand edit of `app.json` sets the mode) |
| `sandbox_mode` | 409 | a script run in sandbox mode (`RunManager.start_script`; the route, and `run_script` of mode off only) |
| `layout_too_large` | 413 | a layout over 65,536 bytes |
| `import_target`, `import_source` | 400 | a Files-panel import into or from a place that is not allowed |
| `import_too_large`, `import_too_many` | 413 | the import caps |
| `request_too_large` | 413 | `RequestSizeGuard` |
| `import_refused` | 400 | the upload is not a Wocai export of version 3, or an entry is refused |
| `export_refused`, `export_busy` | 409 | an export that an import would refuse; two exports wait |
| `export_no_space`, `import_no_space` | 507 | the disk is too full |
| `import_busy`, `import_blocked` | 409 | another import; the staging folder cannot be used |
| `copy_too_large` | 413 | a stage run's copy over 256 MiB a file or 1 GiB in all |
| `copy_source` | 400 | Save a copy of a source it does not accept |

`main.py` also translates `ENOENT`/`ENOTDIR` to `not_found` and
`EISDIR`/`EEXIST` to `name_conflict`. Anything else is left to surface as a
500. Paths in messages are named relative to the projects root. A
`PermissionError` that stays after the 10 tries of a store write is an
unmapped 500 (see "Known limits").

### WebSocket events

`/ws?project=<id>` carries `{type, seq, payload, author}` frames from `hub.py`,
after validating the project id and the origin before accepting the socket.
Types: `canvas.changed` (the whole project view), `file.changed` (one path),
`project.deleted`, `run.changed` (the whole `RunView`, authored
`agent_run/<run id>`), `assistant.changed` (the whole `TurnView`, emitted
once per Copilot event and at the start and end of a turn, authored
`assistant/<turn id>`), and `history.changed` (`{entry, cursor}`). `/ws`
with no `project` follows the user's topic `user:<author id>` and carries
`project.status` (`{project, status, changed_at}`), fed by
`RunManager.held_run_keys` and `AssistantService.live_projects`. The server
is authoritative; a reconnect resyncs. In the frontend, `api/ws.ts` gives
each frame to its store. When `applyRunEvent` or `applyAssistantEvent`
says that the frame ended a run or a turn (a new frame that takes it from
live to a terminal status), `ws.ts` calls `appStore.reloadRuntime`, which
reads `GET /api/runtime` again: `copilot_version` comes with the first
sandboxed start, and the tooltip of `SandboxState` shows it without a
reload of the page. No other frame reads the runtime. A failed read keeps
the last runtime view.

---

## Invariants

These are the load-bearing rules. `AGENTS.md` has their short form, as
instructions for a session.

1. **State is files.** If a file exists, the work it represents is done.
2. **One write path.** UI, inspector, the `wocai` command, the watcher and
   undo itself all mutate through the same API into `ProjectStore.apply`,
   each carrying an author. Inside the store, `Tx` is the one write surface.
   One import is the only write before `apply`: it fills a staging folder
   that nothing else sees, and the move of that folder is `ImportProject`
   through `apply`. Copilot's own file tools write to disk directly; the
   watcher brings those edits into the same path as disk edits.
3. **The project store is the only component of Wocai that touches disk** —
   the seam for the future database backend. Any `open()`, `pathlib` write
   or `os` filesystem call outside the store is a bug. Sanctioned
   exceptions: the script executor (`runtime/scripts.py`), the Copilot
   runner (`copilot/runner.py`), the Copilot check (`copilot/check.py`) and
   the sign-in (`copilot/login.py`) start child processes and write no file
   themselves (every byte in a child's folder is written by the child, and
   comes back through the file watcher); the runner reads an npm `.cmd`
   shim of Copilot to find the program that it runs; `store/config.py` owns
   the config root, outside every project; `api/static.py` reads the built
   UI (`frontend/dist`), and `wocai.settings` checks that the folder exists;
   the `wocai` command (`cli.py`) is a separate process that reads the files
   that its `@file` and `--args-file` values name, writes its request files
   in the `calls\` folder of its attempt or turn (`WOCAI_CALLS`), and reads
   and removes its answer files there. It does not import the store: the
   file names of the exchange are in `cli.py` and in the store, with a note
   to keep them equal.
4. **Path confinement applies to Wocai's API.** Every path in every API
   call and every `wocai` call is resolved and validated inside the owning
   project — resolved-path containment, not string matching, with links and
   name-surrogate reparse points refused at each existing component. Fail
   closed. The add-dirs of a stage and of a turn resolve inside the project.
   Copilot's own tools are limited only by Copilot (`--add-dir`, the deny
   rules), design U7.
5. **No secret written by Wocai.** Wocai holds no API key; config holds no
   key; a project folder gets no secret from Wocai. Copilot's environment
   holds the user's GitHub tokens; a script's environment does not.
6. **The canvas never lies.** A node's status is `ok`, `missing` or
   `placeholder`, computed fresh from disk on every read, never cached into
   `canvas.json`. `read_run` reports a stale `running` as `interrupted` at
   read time and never writes the correction back.
7. **Undoability follows the author, not the location.** `UNDOABLE_KINDS =
   {user, assistant, disk_edit}`; every write a run makes (also the files
   that Copilot writes in the workspace during the run) is authored
   `agent_run/<run id>` and is never reversible. Every write of one turn —
   its `wocai` calls and its direct edits — is authored `assistant/<turn
   id>`, the filter `undo_turn` groups on.
8. **Fail loudly, but only when the stage cannot continue.** Crashing
   scripts are Copilot's to fix. A run ends on `fail_stage`, `no_result`,
   `copilot_error`, `time_limit`, `internal_error`, a cancel or an
   interruption.
9. **Reports are the trail.** Every stage attempt appends its own section
   to `run-report.md`, truthfully, and the prompt file and the Copilot
   session of each attempt stay in the run folder.
10. **No orphan process.** Every Copilot process and every script runs in a
    Windows Job Object of its own, and the job ends after the run, at the
    time limit, at a cancel and when the app stops.

## Trust boundaries

- **Browser ↔ API** — the app listens on `127.0.0.1` only; the auth seam is
  inert (`current_author` is always `local`). `TrustedHostMiddleware`
  refuses a `Host` that is not loopback or in `WOCAI_ALLOWED_HOSTS`, and
  `api/guard.py`'s `OriginGuard` refuses a mutating request or a `/ws`
  upgrade whose `Origin` is not loopback or allowed (`403
  forbidden_origin`; a request with no `Origin` passes). The guards stay on
  this branch (the user's decision of 2026-10-27): without them a web page
  could start an Assistant turn or set `copilot_path`, and Copilot runs
  shell commands. The built UI is served by the same process, so the
  browser's origin is the app's own.
- **Copilot ↔ the app** — the `wocai` command uses no network: it writes
  request files in the `calls` folder of its own attempt
  (`<config root>/attempts/<random>/calls`), and the attempt's exchange
  answers them. A stage attempt reaches two tools, a turn twelve (thirteen
in mode off). There
  is no token: the folder names the attempt and so the author, and it goes
  when the attempt ends. A program that writes in that folder can only
  call the tools of that attempt, and a forged answer can only mislead the
  `wocai` of the same attempt. The folder is not an access control on this
  branch: there is no authentication, so any program on this computer,
  also Copilot's shell and every script, can call every route of the UI as
  the user. The folder only says who made a change; a change made through
  a UI route is not in "Undo this turn".
- **Documents ↔ Copilot (prompt injection)** — Copilot reads the files
  that the user wires in or attaches. Text in such a file can make Copilot
  run commands as the user (read files, use the GitHub sign-in, reach the
  network); a reply goes into the prompts of later turns. The user guide
  says to use only trusted documents.
- **Copilot ↔ the venv** — Copilot's shell and every script use the venv
  that the app runs in. The prompts say never to run pip or change a
  package; `PIP_NO_INDEX=1` stops a download, nothing more. The repair is a
  new `.venv` and `setup.ps1`.
- **Copilot ↔ filesystem** — `--allow-all-tools`: Copilot can do what the
  user can. Its limits are `--add-dir` and the `--deny-tool write(...)`
  rules; Wocai does not enforce them, and a deny rule applies only to
  Copilot's file tool: a shell command can write any file, also
  `canvas.json` and `history/`. The watcher records Copilot's edits on its
  surface, with the run or the turn as author. Scripts that Copilot starts
  from its shell get Copilot's environment (the GitHub tokens and
  `WOCAI_CALLS`); every script can read the stored sign-in (`gh auth
  token`). The projects root is resolved one time (`load_settings`), so
  the cwd, the prompt paths, `--share`, the add-dirs and the deny rules
  have one spelling, also through a junction or a mapped drive; it is
  outside the repo by default (`<user home>/Wocai/projects`), so Copilot
  does not load the repo's `AGENTS.md` or `.mcp.json`.
- **API ↔ filesystem** — `store/paths.py` is the enforcement point for all
  user- and Copilot-supplied paths of the API, and `store/confined.py` does
  every store read and write: path-based on Windows, a link or a
  name-surrogate reparse point (a junction, a mount point) at any existing
  component refused with `path_outside_project`; other reparse points (a
  OneDrive placeholder, a deduplicated file, an app execution alias) are
  ordinary files. The check is by name and the open comes after it: there
  is no race guard (`O_NOFOLLOW` and descriptor-relative access are not
  used on Windows), design U8. Writes are a temp file of fixed name length
  (`.wocai-<16 hex>.tmp`) plus `replace_with_retry` / `rename_with_retry`.
- **API ↔ browser, raw bytes.** `GET /projects/{p}/raw` reads through the
  store, sniffs the content, serves only `image/png|jpeg|gif|webp` with
  `nosniff`, `Content-Security-Policy: sandbox` and
  `Cross-Origin-Resource-Policy: same-site`, and bounds the read (20 MB).
- **Imports, moves, listings, request size.** An import writes only into
  `assert_import_target`'s folders and reads another project only through
  `assert_import_source`; the caps apply while the upload is read. A
  listing stops at 5,000 entries. `RequestSizeGuard` (innermost, after the
  Host and Origin guards): 256 MiB + 1 MiB for the upload route, 1,032 MiB
  for the project import route, 32 MiB for every other route. A name that
  the store cannot use is skipped by every scan and counted.
- **Project export and import.** The export reads through `confined`,
  follows no link, walks only the app's parts and writes each entry from
  bytes. The import refuses every entry that an export cannot hold, a link,
  a device, an encrypted entry, a method other than stored or deflate, a
  manifest that is not version 3, and the limits; it writes only through
  `confined` into a staging folder and moves it in one step. An imported
  project is code from its sender. The import dialog says so in one
  sentence that follows the sandbox mode (`importWarning` in
  `projects/transferText.ts`): in sandbox mode the scripts stay in the
  sandbox of each stage and turn, but what Copilot reads goes to the model;
  in mode off they can read and change the other projects and reach the
  internet. While the runtime loads, the dialog gives the mode-off words,
  the stronger warning.
- **The sign-in to Copilot** (`copilot/login.py`, SPEC §8, §11):
  `copilot login --device-code` runs not sandboxed, with the environment of
  the app, in the temporary folder, in a job of its own. Wocai shows the
  URL and the code that the configured program prints; it does not check
  that the program is Copilot, and it accepts only a `https://github.com/`
  URL. Wocai never holds a password or a token: the device secret and the
  token stay in Copilot's process and in the credential store of Windows.
  - The code is in the memory of the app while the sign-in waits, in the
    page of the browser, and on the clipboard of Windows after "Copy
    code". It is in no log, no file of Wocai and no message.
  - A person who sees the code can enter it with that person's own GitHub
    account: Copilot on this computer is then signed in to that account,
    and the next stages and turns use it. The only control is the line
    "Signed in as <login>", which the user must check. Do not show the code
    in a screen share.
  - The classic attack on a device code (the user approves a code that an
    attacker started) is not possible through a web page: the code comes
    from the app's own child process. It is possible only for someone who
    controls the configured program.
  - A page of another site cannot start or cancel a sign-in (the Origin
    guard) and cannot read the code (no CORS header; the Host guard). A
    page of another loopback origin can start and cancel a sign-in; it
    cannot read the code. A program on this computer can call the routes
    and read the code; a program of the same Windows user can also start
    `copilot login` itself.
- **Runtime ↔ scripts** — `LocalScriptExecutor`: the venv's Python, cwd =
  the run folder, a time limit, an output cap, a Job Object, no stdin, an
  environment without the GitHub tokens and `WOCAI_CALLS`. No memory cap
  (Windows has no `setrlimit`). Not a sandbox.

**Known limits** (SPEC §11):

- Copilot's environment holds the user's GitHub sign-in tokens
  (`COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN`,
  `GH_ENTERPRISE_TOKEN`, `GITHUB_ENTERPRISE_TOKEN` when they are set). A
  shell command of Copilot (`set`) can print one into `run.log`,
  `assistant.log`, a session file or a workspace file. There is no
  redaction. Do not export or share a project whose workspace holds such
  output.
- An edit made in VS Code during an Assistant turn is recorded as the
  turn's (design limit). The project is reconciled before each `wocai` call
  of a turn (one scan of the project per call).
- A store write that keeps failing with `PermissionError` after 10 tries
  50 ms apart (an antivirus or an indexer that holds the file) gives an
  error (an unmapped 500); the retry sleeps on the event loop (about
  0.45 s worst case).
- Windows long paths: a path longer than 260 characters needs
  `LongPathsEnabled` (or shorter names); else the write gives an error.
- The store refuses symlinks and name-surrogate reparse points (junctions)
  by name, with no race guard (above).
- A live turn sends at most the last 50 steps to the panel; an interrupted
  turn's messages are only in `assistant.log`.
- Whether Copilot keeps to the deny rules (absolute Windows paths, a
  folder rule for the files inside, a `*` pattern, a path with a space and
  parentheses, a path through a junction or a mapped drive) is known only
  after the probe. If it does not, an edit of `canvas.json` or an `agent.json` during
  a turn is still recorded and undone with the turn; an edit under
  `history/`, `assistant/` or `runs/` is not.
- With an agent run and a script run of one agent live at once, a
  workspace write can be attributed to the other run (both are records).

## Build phases (SPEC.md §15)

The main line built Phases 1 to 9 and the passes after Phase 9 (their plans
and exit records are in `.docs/plans/`, their tasks in `.docs/todo_done.md`).
Phase 8 (containers, environment, token economy) and the parts of other
phases that used the model engine are not on this branch. Phase 10 (users)
is deferred on the main line.

**The `copilot-local` branch** (design §16; plan
`.docs/plans/copilot-local.md`, Tasks 1–11; the ledger of rulings R1–R32 is
in `.superpowers/sdd/copilot-local/progress.md`, a local workspace):

1. **A working version on Windows** — Tasks 1–9: the store on Windows
   (path-based, junctions, the held-file retry), no Docker, no worker, local
   scripts in Job Objects, the Copilot runner and the event module, the
   tokens and the `wocai` command (on HTTP; the exchange replaced it on
   2026-11-09, sandbox design step 3), agent stages through Copilot, Assistant
   turns through Copilot, the Copilot settings with keys and models
   deleted, the interface for Copilot, and the PowerShell scripts with the
   probe. Built 2026-10-27.
2. **The docs and the e2e path** — Task 10 (the Playwright suite on Windows
   with the fake Copilot; built 2026-10-27) and Task 11, built 2026-10-27
   in two parts: 11a (this document, SPEC.md, the design and plan
   amendments, script arguments at most 32,000 characters) and 11b (the
   user guide, `AGENTS.md`,
   `.docs/copilot-connection.md`, the README files, the design-system
   component docs, `todo.md` and `todo_done.md`; the open work is TASK-085,
   TASK-086, BUG-046 and BUG-048).
3. **The connection at work** — the user's: the probe, the changes it
   shows, one demo workflow. Open.

## Testing strategy (SPEC.md §13)

- **No test spends a Copilot request.** `backend/tests/fake_copilot.py`
  stands in for `copilot` through `WOCAI_COPILOT_COMMAND` (`[<venv
  python>, fake_copilot.py]`). Script mode (`FAKE_COPILOT_SCRIPT`: a JSON
  list of actions, or `{"runs": [[…], […]]}` for one list per start):
  `emit`, `write`, `shell` (with the fake's environment, so a real `wocai`
  call works), `sleep`, `wait_for`, `child_sleep`, `stderr`, `exit`; the
  placeholders `{prompt_dir}`, `{run_dir}`, `{stage}`, `{run_id}`. Policy
  mode (`FAKE_COPILOT_POLICY=prompt`, the browser tests): reads the prompt
  file and acts (a stage writes `out.md` and runs `wocai finish-stage`; a
  turn "Add a stage <name> to <agent>" runs `wocai add-node`). It writes
  its argv to `argv.json` beside the prompt and the `--share` file when it
  stops.
- **The exchange in the tests.** A `wocai` subprocess reaches the app
  through files, so a test whose app runs on the test's event loop (an
  ASGI transport) needs no server: the exchange runs on the same loop. A
  test that runs `wocai` with `subprocess.run` (which blocks its thread)
  uses `tests/copilot_helpers.exchange_thread`. A test of the whole app
  with its lifespan starts it under uvicorn in a thread on a free
  127.0.0.1 port (`live_app`).
- **Backend** (`cd backend; ..\.venv\Scripts\python -m pytest -q`, about
  10 minutes, 1825 tests on 2026-10-27): the Copilot parts
  (`test_copilot_events.py`, `test_copilot_runner.py`,
  `test_copilot_exchange.py` — each rule of the exchange —,
  `test_attempts_store.py`, `test_copilot_check.py`,
  `test_copilot_login.py` — the sign-in with the `login` mode of the fake —,
  `test_copilot_stage.py`, `test_copilot_stage_runs.py` — a stage that
  finishes, fails, ends with no result, exits with an error, passes its
  time limit, a crashing script fixed by the "agent" —
  `test_copilot_turns.py` — direct edits and `wocai` calls of a turn and
  "Undo this turn"), `test_cli.py` (every command as a real subprocess),
  the executor and script runs (`test_local_scripts.py`,
  `test_script_runs.py`: the Job Object, a grandchild, the limits, the
  environment, the argument caps), the store on Windows
  (`test_confined_windows.py` with junctions from `tests/junctions.py`,
  `test_paths.py`, `test_name_limit.py`), the server recipe
  (`test_server.py`), the environment (`test_settings.py`), the PowerShell
  scripts and the probe (`test_scripts_ps1.py`), the e2e backend
  (`test_e2e_backend.py`), and the suites kept from the main line: the
  store, the canvas, history and undo, the watcher, runs and reports,
  stage runs and Save a copy, export and import, the API and its guards,
  the Assistant's toolset, prompt and service, and the phase exit
  integrations (`test_phase3_integration.py`,
  `test_phase4_integration.py`). `tests/conftest.py` points
  `WOCAI_CONFIG_ROOT` and `WOCAI_PROJECTS_ROOT` at a temporary folder before
  `wocai` is imported, so no test reads the repo's real folders, and sets
  `WOCAI_COPILOT_COMMAND` to a program that does not exist, so a test that
  does not give the fake Copilot never starts the real one.
- **Frontend** (`cd frontend; npm test`, `npx tsc -b`, `npm run lint`,
  `npm run build`): Vitest store, pure-logic and component tests (1244 on
  2026-10-27), the contrast test and the color-literal test.
  `frontend/src/api/generated.test.ts` and `backend/tests/test_openapi_dump.py`
  fail the moment `generated.ts` or `openapi.json` drifts.
- **Browser** (`cd frontend; npm run e2e`; prerequisites: `setup.ps1` was
  run and `npx playwright install chromium` one time): `e2e/run.mjs` starts
  `..\.venv\Scripts\python tests\e2e_backend.py` from `backend\` (the app
  on 127.0.0.1:8701, temporary roots in `%TEMP%\wocai-e2e-<random>`,
  removed at the end; the fake Copilot in policy mode), waits for
  `/api/health`, runs Playwright (Vite on 5174, proxied to 8701), then
  stops the backend. `npx playwright test` alone finds no backend. Extra
  arguments go to Playwright (`npm run e2e -- --grep happy`). The backend's
  log is `%TEMP%\wocai-e2e-backend.log`. Five specs, 18 tests:
  `happy-path.spec.ts` (four: the Copilot check and the picker; drop →
  agent → run → Output, stage run, Save a copy; a reply that survives a
  reload; a turn that adds a stage and "Undo this turn"),
  `redesign.spec.ts`, `project-transfer.spec.ts`, `focus.spec.ts`,
  `layout.spec.ts`.
- **Live check** — manual and explicit only: `probe-copilot.ps1` and one
  demo workflow on a work machine.

## Deployment (SPEC.md §10)

Windows only, no containers. `setup.ps1` prepares the computer (the venv
`.venv` with Python 3.12 or later, the backend and the document packages, the `wocai`
command, the UI build) and can run again at any time; it never copies
`config/` into `config-copilot/`. On a computer that refuses unsigned scripts,
`powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1` changes
the policy for that PowerShell process only. The option also sets
`PSExecutionPolicyPreference`, and each child process gets that variable, so
`start.ps1`, `dev.ps1` and `probe-copilot.ps1` remove it while Python runs, and
`Invoke-Step` of `setup.ps1` removes it during each step. Each puts it back in
a `finally` block: PowerShell reads the variable each time it loads a script,
and a typed script runs in the user's window. So a step starts no `.ps1` file:
`setup.ps1` runs `npm.cmd`, not `npm`, which can be an `npm.ps1`. The version
checks of `setup.ps1` (`py`, `node`, `copilot --version`) start no shell and
keep the variable, because `copilot` can be a `copilot.ps1`.
`start.ps1` runs `.venv\Scripts\python -m
wocai`: one process on `127.0.0.1:<WOCAI_PORT or 8700>` that serves the API
and `frontend/dist`. `wocai/__main__.py`'s `make_server` is the one recipe
(the Proactor loop policy, `loop="asyncio"`, `timeout_graceful_shutdown=3`);
`main.py`'s lifespan refuses another event loop (`_require_proactor_loop`),
because uvicorn's `--reload` and `--workers` choose the selector loop on
Windows, which cannot start subprocesses. `dev.ps1` runs the same server
with no UI (`WOCAI_STATIC_ROOT` empty, set inside Python because
PowerShell removes an empty variable); Vite on 5173 proxies `/api` and `/ws`
(`WOCAI_BACKEND`). There is no auto-reload. The pinned dependencies are
`backend/requirements.txt` (`uv pip compile … --python-platform windows
--python-version 3.12`; no hashes). On an `invalid_config` error at start,
fix or delete `config-copilot/app.json`.

The normal start is a double-click on `start.cmd` in File Explorer; `.\start.ps1`
in PowerShell is the other way. `start.cmd` runs `start.ps1` in the console that
the double-click opens, so a change of VS Code project window does not close it.
Do not run it in the integrated terminal of VS Code if you need the separate
console. Ctrl+C stops the app; if Windows asks to end the batch job, answer `Y`.
Its `pause` keeps the final output visible. In a console it waits for a key. With
stdin at NUL it ends at once, so the tests need no variable. It is the one script
with CRLF line endings (`*.cmd text eol=crlf` in `.gitattributes`). All other
scripts have LF, and `test_scripts_ps1.py` checks each rule.

The sign-in is Copilot's own: it keeps its sign-in, and Wocai needs no token copy
and no `gh`. "Sign in to Copilot" (Settings → Copilot and the Copilot check page)
starts `copilot login --device-code` and shows its URL and code; the user types
the username and the code in the browser. In a terminal, a managed account on
GitHub.com uses `copilot login --device-code`, a `*.ghe.com` account `copilot
login --host HOSTNAME` (`Wocai/USER-GUIDE.md`). A good version check and a stored
account do not prove the sign-in or the right to make model requests. Only an
Assistant message proves them, and it uses a request.

## Relationship to `archive/` (Req_Extractor)

`archive/extractor/` is the hand-run staged pipeline Wocai generalizes: numbered
stage folders with one `rules.md` each, a run folder whose file presence *is* the
state, `run-report.md` per run, flags for open judgment calls, and the "stop and
name the stage" rule. Read it for conventions worth carrying over — especially
`archive/extractor/pipeline.md` and `archive/extractor/stages/*/rules.md`, which
show the house style Wocai's Assistant is meant to teach. It is **read-only
reference**: never modified, never extended, never a runtime dependency.

## Out of scope for this branch (SPEC.md §16)

Users and sign-in, team mode, a database-backed store, isolation of
Copilot's work and of each script, other AI providers and an MCP server,
Linux and macOS, remote access, richer canvas objects, branching history,
scheduled runs. Open for the connection at work: the event map, the flags
and the deny rules as the probe shows them, the end of `copilot login` as a real
sign-in through the button shows it, and the attachment text for images.
