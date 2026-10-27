# Copilot Local Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wocai on native Windows, with GitHub Copilot CLI as the only AI: each agent stage and each Assistant turn is a `copilot -p` subprocess, and the `wocai` shell command is how Copilot changes the project.

**Architecture:** The store, history, watcher, canvas, run folders, reports and the whole interface stay. The model engine (adapter, tool loop, masking, compaction, keys, prices), the worker container, the per-project environments and Docker are deleted. One `CopilotRunner` starts Copilot; a stage executor and the Assistant service use it; the `wocai` CLI calls one token-checked route that dispatches to the existing Assistant toolset or to a small stage toolset.

**Tech Stack:** Python 3.12, FastAPI, uvicorn (Proactor loop), pydantic 2, watchfiles; React 19, Vite, Zustand, vitest, Playwright; PowerShell 5.1 scripts.

**Spec:** [`copilot-local-design.md`](copilot-local-design.md) (approved 2026-10-27). Read it first; section numbers below (§n) are the design's.

**Amended 2026-10-27, after the build.** This plan is the record of what was planned. The build changed these points (the design's §17, "Changes after approval", has the full list; the rulings are in the ledger, `.superpowers/sdd/copilot-local/progress.md`):

- The Host and Origin guards stay (the user's decision): Task 7 did not delete `api/guard.py`, the guard middleware, `test_origin_guard` or the `WOCAI_ALLOWED_HOSTS` line of `conftest.py`.
- Script arguments: at most 32,000 characters in total (the user's decision), not 65,536.
- R18: `finish_stage` needs no output (Task 5).
- R19: a stage's add-dirs include `workflow/<stage>/scripts` when it exists; the deny rules are absolute paths and include that folder (Task 5).
- R23: the default config root is `<repo>/config-copilot/`, and `app.json` is read strictly (`invalid_config`) (Task 7).
- R29: `python -m wocai` stops within 3 s (`make_server`, Task 10).

## Global Constraints

- Branch `copilot-local` only. `main` never changes. Never commit `.mcp.json`. Explicit `git add` paths. LF line endings. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Windows 11, PowerShell 5.1, Python 3.12, one venv at `<repo>\.venv`. No Docker anywhere: not in code, scripts, tests or docs.
- Every test runs natively on Windows with `.venv\Scripts\python -m pytest` (from `backend/`) and spends no Copilot request. The fake Copilot (Task 3) stands in for `copilot`.
- No dead code, no legacy paths, no backward compatibility (`.claude/rules/rules.md`): a replaced part is deleted, with its tests.
- The app binds `127.0.0.1:8700` only. No Host or Origin guard (U8). (Amended 2026-10-27: the guards stay, the user's decision.)
- Uvicorn never runs with `--reload` or `--workers` (the selector loop cannot start subprocesses); the app forces `asyncio.WindowsProactorEventLoopPolicy`.
- The prompt never travels on a command line through `cmd.exe`: it is a file, and `-p` carries a short fixed text (§8.1).
- Copilot flags live in one function (`copilot_args`), the JSON-event mapping in one module (`wocai/copilot/events.py`) (§8.1).
- Default stage time limit 20 minutes; default turn time limit 15 minutes (§9.1).
- Document packages in `requirements-docs.txt`: `pypdf`, `python-docx`, `openpyxl`, `pandas` (§6).
- Each new module starts with a docstring naming what it does and the design section it implements (§14).
- ASD-STE100 for all user-facing text and docs.

## Review Focus

1. **Copilot ends without `finish-stage`** (it answers in prose and exits 0): the stage must fail with `ended_by: "no_result"` and a reason that quotes the last Copilot message — never hang, never "finished". Test in Task 5.
2. **A `wocai` call after its stage or turn ended** (a background shell of Copilot that outlives it): the token is dead, the call gets 401 `token_expired`, nothing is recorded. Test in Task 4.
3. **Paths with spaces and non-ASCII names** (`D:\Users\Ana Maria\Wocai`, `raport ştiinţific.pdf`) in the prompt file, `--add-dir` and the CLI: everything works. Tests in Tasks 3 and 5 use such a project root.
4. **Copilot not installed / not logged in / blocked flag** (exit code ≠ 0, a message on stderr): the stage fails `copilot_error` with that stderr text; the Assistant turn fails with it; Settings "Check Copilot" says what is wrong. Tests in Tasks 5, 6 and 7.
5. **Stop or time limit while Copilot runs a long child process** (a script started by Copilot): the whole process tree ends, the run records `cancelled` or `time_limit`, no orphan `python.exe` stays. Test in Task 3 (the fake Copilot starts a sleeping child).

---

## File map

**Created (backend)**
- `backend/wocai/__main__.py` — `python -m wocai`: sets the Proactor policy, runs uvicorn on 127.0.0.1:8700.
- `backend/wocai/copilot/__init__.py`
- `backend/wocai/copilot/runner.py` — `CopilotRunner`, `copilot_args`, the process-tree kill.
- `backend/wocai/copilot/events.py` — JSON line → `CopilotEvent`.
- `backend/wocai/copilot/tokens.py` — `TokenRegistry`.
- `backend/wocai/copilot/stage.py` — `StageToolset` (finish/fail), `stage_prompt`, `run_copilot_stage`.
- `backend/wocai/copilot/check.py` — `check_copilot` for Settings and first run.
- `backend/wocai/api/copilot.py` — `GET /copilot/tools`, `POST /copilot/call`, `POST /copilot/check` (POST since the final review).
- `backend/wocai/cli.py` — the `wocai` console script.
- `backend/wocai/runtime/scripts.py` — `LocalScriptExecutor`, `ScriptLimits`, `ScriptResult`.
- `backend/wocai/tooltypes.py` — `ToolSpec`, `ToolCall`, `ToolResult` (moved from `wocai/models/types.py`).
- `backend/tests/fake_copilot.py`, `backend/tests/copilot_helpers.py`.
- Root: `setup.ps1`, `start.ps1`, `dev.ps1`, `probe-copilot.ps1`, `requirements-docs.txt`, `AGENTS.md`.
- `backend/requirements.txt` (pinned for Windows; replaces `requirements.lock`).
- `.docs/copilot-connection.md`.

**Deleted**
- `Dockerfile`, `docker-compose.yml`, `docker-compose.dev.yml`, `docker/`, `.dockerignore`, `backend/requirements.lock`.
- `backend/wocai/worker/`, `backend/wocai/models/`, `backend/wocai/runtime/{worker_client,environment,loop,masking,compaction,tools,scope,context}.py`, `backend/wocai/store/keyscan.py`, `backend/wocai/store/commands/environment.py`, `backend/wocai/api/{environment,guard}.py`.
- The tests named in each task.
- Frontend: listed in Task 8.

**Changed (main ones)**: `settings.py`, `main.py`, `api/deps.py`, `store/confined.py`, `store/store.py`, `store/commands/files.py`, `store/export.py`, `store/config.py`, `store/runstate.py`, `store/commands/agents.py`, `store/watcher.py`, `store/transcript.py`, `runtime/runs.py`, `runtime/report.py`, `assistant/{service,prompt,tools}.py`, `api/{config,me,runs,assistant}.py`, `pyproject.toml`, `tests/conftest.py`.

---

## Part 1 — A working version on Windows

### Task 1: The venv, and the store on Windows

**Files:**
- Modify: `backend/wocai/store/confined.py` (whole module, same public API), `backend/wocai/store/store.py:1794-1860`, `backend/wocai/store/commands/files.py:190-262`, `backend/wocai/store/export.py:429-524`, `backend/wocai/store/config.py:208-230`, `backend/wocai/store/user_config.py` (its `os.replace`), `backend/tests/conftest.py`
- Delete: `backend/tests/test_store_symlink_race.py`; in other test files, the tests that make symlinks, FIFOs or hard links (grep `symlink_to\|os.symlink\|mkfifo\|os.link`), except the ones rewritten below
- Test: `backend/tests/test_confined_windows.py`

**Interfaces:**
- Produces: `confined` keeps every public function and signature it has today (`lstat`, `kind`, `is_file`, `is_dir`, `exists`, `folder_exists`, `listdir`, `scan_capped`, `count_capped`, `files_capped`, `walk`, `walk_files`, `walk_files_capped`, `open_file`, `read_bytes`, `read_text`, `temp_name_for`, `write_bytes`, `write_stream`, `write_stream_new`, `write_text`, `append_bytes`, `mkdir`, `ensure_folder`, `create_file`, `make_folder`, `unlink`, `rmdir`, `rmtree`, `rename`). New: `replace_with_retry(src: Path, dst: Path) -> None`.

- [ ] **Step 1: Make the venv.** From the repo root: `py -3.12 -m venv .venv`, then `.venv\Scripts\python -m pip install -e "backend[dev]"`. Add `.venv/`, `projects/`, `config/`, `.tmp/` to `.gitignore`.
- [ ] **Step 2: Remove the autouse worker fixture** from `tests/conftest.py` (keep the `WOCAI_ALLOWED_HOSTS` line until Task 7). Tests that need the worker fail until Task 2 deletes them; that is expected.
- [ ] **Step 3: Write the failing tests** in `test_confined_windows.py`:
  - `test_write_and_read_round_trip(tmp_path)`: `write_text(root, "files/a b/ţ.md", "x")`, then `read_text` gives `"x"`.
  - `test_dotdot_refused`, `test_absolute_refused`, `test_drive_letter_refused`: `write_text(root, "..\\x", …)`, `"C:/x"`, `"/x"` raise `PathError` with code `path_escape` (the code today's checks use).
  - `test_junction_refused(tmp_path)`: make a junction with `subprocess.run(["cmd", "/c", "mklink", "/J", str(root/"files"/"j"), str(outside)])`; `write_text(root, "files/j/x.md", "x")` raises `PathError`; `outside` stays empty.
  - `test_replace_retries_while_held(tmp_path)`: a thread holds the target open for 200 ms (`open(dst, "rb")`); `replace_with_retry(src, dst)` succeeds after it closes.
  - `test_replace_gives_up(tmp_path, monkeypatch)`: `os.replace` always raises `PermissionError`; `replace_with_retry` raises it after the last try.
- [ ] **Step 4: Run them:** `cd backend; ..\.venv\Scripts\python -m pytest tests/test_confined_windows.py -v`. Expected: import error (O_NOFOLLOW) or FAIL.
- [ ] **Step 5: Rewrite `confined.py` path-based.** Each function resolves `root / relpath` after the existing `_parts` check (no `..`, not absolute, no drive, names from `store/paths.py`), then refuses when any existing component from `root` down is a link or a reparse point (`os.lstat(p).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT`, or `p.is_symlink()`) with today's link refusal message. Writes: temp file beside the target (`temp_name_for`), then `replace_with_retry`. `replace_with_retry` tries `os.replace` up to 10 times, 50 ms apart, on `PermissionError` only. No race protection (U8); delete `_open_at`, `_open_folder`, `_check_linked` and every `dir_fd` use. Change the module docstring: it says Windows, path-based, and why the race guard went (U8).
- [ ] **Step 6: Port the three other `dir_fd` sites** (`store.py` staging, `commands/files.py` import rename, `export.py` export area) to `confined` functions or plain paths with the same checks. Replace each bare `os.replace` in `config.py` and `user_config.py` with `replace_with_retry`.
- [ ] **Step 7: Run the store tests:** `..\.venv\Scripts\python -m pytest tests/test_confined_windows.py tests/test_paths.py tests/test_tx.py tests/test_history_log.py tests/test_undo_redo.py tests/test_move_file.py tests/test_import.py tests/test_canvas.py tests/test_mirror.py tests/test_watcher.py -q`. Expected: PASS (delete or rewrite a test only when it makes a link, FIFO or hard link; name each one in the commit message).
- [ ] **Step 8: Commit** — `git add` the changed files and `.gitignore`; message `copilot-local 1: the store on Windows, path-based`.

### Task 2: No Docker, no worker, no project environments; local scripts

**Files:**
- Create: `backend/wocai/runtime/scripts.py`, `backend/wocai/__main__.py`, `backend/requirements.txt`, `requirements-docs.txt`, `backend/tests/test_local_scripts.py`, `backend/tests/test_settings.py`
- Modify: `backend/wocai/settings.py`, `backend/wocai/main.py`, `backend/wocai/runtime/runs.py` (`_drive_script`, the `ensure_ready` calls, `_refuse_during_sync`), `backend/wocai/assistant/tools.py` (`_tool_run_script`; delete `_tool_sync_environment` and its spec), `backend/wocai/api/{deps,projects,history,transfer}.py`, `backend/wocai/api/runtime.py` (`RuntimeView` loses `container_name`; `projects_root` is the absolute Windows path, `str(settings.projects_root.resolve())`, for the `vscode://file/` links of Task 8), `backend/wocai/store/{layout,store}.py` (`ENV_DIR`, scaffold), `backend/wocai/store/watcher.py` (env-log rules), `backend/wocai/store/export.py` and `project_import.py` (no `environment/`), `backend/pyproject.toml`
- Delete: Docker files (file map), `backend/wocai/worker/`, `runtime/worker_client.py`, `runtime/environment.py`, `store/commands/environment.py`, `api/environment.py`, `backend/requirements.lock`, `tests/{worker_harness,env_helpers,wheels}.py`, `tests/test_worker_*.py`, `tests/test_environment_*.py`, `tests/test_wheels.py`, `tests/test_phase8c_assistant.py`
- Test: `test_local_scripts.py`, `test_settings.py`, the script-run tests in `tests/test_script_runs.py` (moved off the worker)

**Interfaces:**
- Produces: `class ScriptLimits(BaseModel)` with `timeout_s: float`, `output_cap_bytes: int` (no memory cap: Windows has no `setrlimit`); `class ScriptResult(BaseModel)` with today's fields (`exit_code, stdout, stderr, duration_s, timed_out, killed, stdout_truncated, stderr_truncated`); `class LocalScriptExecutor` with `async def run(self, *, project_root: Path, script: Path, cwd: Path, args: list[str], limits: ScriptLimits) -> ScriptResult`.
- Produces: `async def kill_tree(proc: asyncio.subprocess.Process) -> None` in `runtime/scripts.py` (used by Task 3): `taskkill /PID <pid> /T /F`, then `await proc.wait()`.
- Produces: `Settings` fields `projects_root`, `config_root`, `static_root`, `exports_root`, `venv_scripts: Path`, `copilot_command: tuple[str, ...] | None` (from `WOCAI_COPILOT_COMMAND`, a JSON array; tests set it to the fake Copilot). Deleted fields: `container_name`, `worker_socket`, `watch_force_polling` stays.
- Produces: `python -m wocai` (and `[project.scripts] wocai-server = "wocai.__main__:main"`).

- [ ] **Step 1: Write the failing tests.**
  - `test_settings.py::test_defaults_are_under_the_repo`: with no `WOCAI_*` set, `load_settings().projects_root == REPO / "projects"`, `config_root == REPO / "config"`, `exports_root == REPO / ".tmp" / "exports"`, `static_root == REPO / "frontend" / "dist"` when that folder exists, else `None`; `REPO` is `Path(wocai.__file__).parents[2]`.
  - `test_local_scripts.py`: `test_runs_with_venv_python` (a script prints `sys.executable`; it is inside `.venv`); `test_cwd_and_args` (prints `os.getcwd()` and `sys.argv[1:]` with an argument `"a b"`); `test_timeout_kills_tree` (the script starts a child `python -c "import time; time.sleep(60)"` and sleeps; `timeout_s=1`; result `timed_out is True`; after the call, `psutil`-free check: `tasklist /FI "PID eq <child pid>"` has no row — the child writes its pid to a file); `test_output_cap` (prints 200 KiB; `stdout_truncated is True`, `len(stdout) <= cap`); `test_env_has_systemroot` (prints `os.environ["SYSTEMROOT"]`, non-empty).
- [ ] **Step 2: Run them** — expected FAIL (no module).
- [ ] **Step 3: Implement `runtime/scripts.py`.** `asyncio.create_subprocess_exec(<venv python>, script, *args, cwd=cwd, env=<os.environ copy with PATH = venv_scripts first>, stdout=PIPE, stderr=PIPE, creationflags=CREATE_NEW_PROCESS_GROUP)`; read both streams up to the cap; `asyncio.wait_for` with `timeout_s`; on timeout `kill_tree`. Docstring: design §8.2 "Script runs".
- [ ] **Step 4: Implement `settings.py`** defaults and `wocai/__main__.py`: `asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())`, then `uvicorn.run("wocai.main:app", host="127.0.0.1", port=int(os.environ.get("WOCAI_PORT", "8700")), loop="asyncio")`.
- [ ] **Step 5: Wire it.** `main.py` builds `LocalScriptExecutor` in place of `WorkerClient`; delete `EnvironmentManager` and every `ensure_ready`/`_refuse_during_sync`/environment route and hub topic; the scaffold no longer writes `environment/`; export and import no longer carry `environment/`; the watcher drops the `environment/logs` rules; `pyproject.toml` drops the `worker` extra and adds `[project.scripts]`.
- [ ] **Step 6: Make `backend/requirements.txt`**: `uv pip compile backend/pyproject.toml --extra dev --python-platform windows --python-version 3.12 -o backend/requirements.txt` (uv is a tool of the developer machine only; the header says this command). Write `requirements-docs.txt` with `pypdf`, `python-docx`, `openpyxl`, `pandas`, unpinned major versions (`pypdf>=5`, …).
- [ ] **Step 7: Delete** the Docker files, the worker, the environment code and the tests in the Files list. Move the script-run tests in `test_script_runs.py` to `LocalScriptExecutor`.
- [ ] **Step 8: Run** `..\.venv\Scripts\python -m pytest tests/test_local_scripts.py tests/test_settings.py tests/test_script_runs.py tests/test_scaffold.py tests/test_export_api.py tests/test_import_api.py -q` — PASS. The model-loop tests still fail; Task 5 deletes them.
- [ ] **Step 9: Commit** — `copilot-local 2: no Docker, no worker, no project environments; local scripts`.

### Task 3: The Copilot runner, the event module and the fake Copilot

**Files:**
- Create: `backend/wocai/copilot/{__init__,runner,events}.py`, `backend/tests/fake_copilot.py`, `backend/tests/copilot_helpers.py`, `backend/tests/test_copilot_runner.py`, `backend/tests/test_copilot_events.py`

**Interfaces:**
- Consumes: `kill_tree` (Task 2), `Settings.copilot_command`, `Settings.venv_scripts`.
- Produces:
  - `class CopilotEvent(BaseModel)`: `kind: Literal["message", "tool", "output", "final", "error", "raw"]`, `text: str`, `detail: str | None = None`.
  - `def parse_line(line: str) -> CopilotEvent` in `events.py`. A line that is not JSON, or JSON of an unknown type, gives `kind="raw"` with the line as text. The known types come from the public examples; the module docstring lists them and says that `.docs/copilot-connection.md` tells how to change them from the probe report.
  - `def copilot_args(*, prompt_file: Path, model: str | None, add_dirs: list[Path], deny_writes: list[str], share_file: Path) -> list[str]` in `runner.py`: `["-p", PROMPT_POINTER.format(path=prompt_file), "--output-format", "json", "--no-ask-user", "--no-color", "--allow-all-tools", *["--add-dir", str(d)] per dir, *["--deny-tool", f"write({p})"] per path, "--share", str(share_file)]`, plus `["--model", model]` when set. `PROMPT_POINTER = "Read the file {path} and do the job it describes. Follow it exactly."`
  - `class CopilotRun(BaseModel)`: `exit_code: int | None`, `final: str | None`, `last_message: str | None`, `stderr: str`, `timed_out: bool`, `cancelled: bool`.
  - `class CopilotRunner` with `__init__(self, *, command: tuple[str, ...] | None, venv_scripts: Path)` and `async def run(self, *, cwd: Path, args: list[str], env: dict[str, str], time_limit_s: float, on_event: Callable[[CopilotEvent], Awaitable[None]]) -> CopilotRun`. `command` None → `shutil.which("copilot")`; a found `.cmd`/`.bat` is run as `[node, <its index.js>]` when the shim names one, else refused with a clear error ("Copilot CLI is installed as a script that Wocai cannot start safely; set its path in Settings"). `env` is added to a copy of `os.environ`; `PATH` gets `venv_scripts` first. On `asyncio.CancelledError` → `kill_tree` and re-raise; on the time limit → `kill_tree`, `timed_out=True`.
- `tests/fake_copilot.py`: a program that reads the JSON action list from the file in `FAKE_COPILOT_SCRIPT` and does each action in order: `{"emit": {...}}` (print one JSON line), `{"write": "<path>", "text": "..."}`, `{"shell": ["wocai", "finish-stage", ...]}` (subprocess, output printed as an event), `{"sleep": s}`, `{"child_sleep": s}` (start a child python that sleeps and write its pid to `child.pid`), `{"exit": code}`, `{"stderr": "..."}`. It also writes its own argv to `argv.json` in cwd, and checks that `-p` is present and that the file named in it exists.
- `tests/copilot_helpers.py`: `def fake_command() -> tuple[str, ...]` (venv python + `fake_copilot.py`), `def write_script(tmp_path, actions) -> Path`.

- [ ] **Step 1: Write the failing tests.**
  - `test_copilot_events.py`: `test_message_event`, `test_tool_event`, `test_final_event` (one sample line each, from the format the module documents); `test_not_json_is_raw` (`parse_line("hello")` → `kind="raw"`, `text="hello"`); `test_unknown_type_is_raw`.
  - `test_copilot_runner.py` (project root with a space and `ş` in its name, Review Focus 3): `test_args` (`copilot_args(...)` equals the exact list above for two add-dirs and one deny path); `test_events_in_order` (fake emits message, tool, final; `on_event` gets the three; `CopilotRun.final` is the final text); `test_exit_code_and_stderr` (fake writes stderr and exits 3; `exit_code == 3`, `stderr` holds the text); `test_time_limit_kills_tree` (Review Focus 5: `child_sleep 60` then `sleep 60`, `time_limit_s=2`; `timed_out`; the child pid is gone); `test_cancel_kills_tree` (same, the task is cancelled after 1 s; `CancelledError` raised; the child pid is gone); `test_path_has_venv_first` (fake runs `shell ["where", "python"]`; the first line is in `.venv\Scripts`); `test_missing_copilot` (`command=None` and an empty `PATH`: `run` raises `CopilotMissing` with the message "Copilot CLI was not found…").
- [ ] **Step 2: Run them** — FAIL.
- [ ] **Step 3: Implement `events.py`, `runner.py`, the fake and the helpers.** Read stdout line by line while the process runs; keep the last `message` text and the `final` text; read stderr whole (capped at 64 KiB).
- [ ] **Step 4: Run them** — PASS.
- [ ] **Step 5: Commit** — `copilot-local 3: the Copilot runner, the event module and the fake Copilot`.

### Task 4: Tokens, the call route and the `wocai` command

**Files:**
- Create: `backend/wocai/copilot/tokens.py`, `backend/wocai/api/copilot.py`, `backend/wocai/cli.py`, `backend/wocai/tooltypes.py`, `backend/tests/test_copilot_tokens.py`, `backend/tests/test_copilot_api.py`, `backend/tests/test_cli.py`
- Modify: `backend/pyproject.toml` (`[project.scripts] wocai = "wocai.cli:main"`), `backend/wocai/api/__init__.py` (router), `backend/wocai/main.py` (`app.state.tokens`), every import of `ToolSpec`/`ToolCall`/`ToolResult` (→ `wocai.tooltypes`)

**Interfaces:**
- Produces:
  - `class Grant(BaseModel)`: `project: str`, `author: Author`, `kind: Literal["stage", "turn"]`, `toolset: Any` (excluded from dumps) — the toolset is `StageToolset` (Task 5) or `AssistantToolset`.
  - `class TokenRegistry`: `def issue(self, grant: Grant) -> str` (`secrets.token_urlsafe(32)`), `def revoke(self, token: str) -> None`, `def resolve(self, token: str) -> Grant` (raises `PathError("token_expired", "This wocai call belongs to a stage or turn that has ended.")` for an unknown token).
  - Routes (no `current_author`; the grant is the author):
    - `GET /copilot/tools` (header `X-Wocai-Token`) → `[{"name", "description", "parameters"}]` of the grant's toolset.
    - `POST /copilot/call` body `{"name": str, "arguments": dict}` → `{"ok": bool, "content": str}` from `toolset.dispatch(ToolCall(id="cli", name=..., arguments=json.dumps(arguments)))`. 401 `token_expired` on a dead token.
  - `wocai` CLI (`cli.py`, stdlib only: `argparse`, `urllib.request` with `ProxyHandler({})` so `HTTP_PROXY` is never used; env `WOCAI_URL`, `WOCAI_TOKEN`):
    - `wocai tools` — names and one line each.
    - `wocai help <tool>` — the description and parameters.
    - `wocai <tool-with-dashes> [--<param> value]... [--args-file f.json]` — options are built from the tool's JSON schema: `string`/`integer`/`number`/`boolean` → one value; `array` of scalars → repeat the option; any `object` or nested value → JSON text. A string or JSON value that starts with `@` is read from that file (UTF-8), so long text never goes on the command line. Prints `content`; exit 0 when `ok`, 1 when not, 2 for a usage error, 3 when the app cannot be reached or the token is dead.

- [ ] **Step 1: Write the failing tests.**
  - `test_copilot_tokens.py`: issue/resolve round trip; `resolve` after `revoke` raises `token_expired`; two tokens differ.
  - `test_copilot_api.py`: with a test toolset that has one tool `echo(text: string)`: `GET /copilot/tools` lists it; `POST /copilot/call` gives `{"ok": true, "content": "hi"}`; a dead token → 401 with code `token_expired` and no history entry (Review Focus 2); no token → 401.
  - `test_cli.py` (runs the CLI with `subprocess` against a live `uvicorn` on a free port in a thread, with the same test toolset): `wocai tools` lists `echo`; `wocai echo --text "a b ş"` prints `a b ş`, exit 0; `wocai echo` (missing `--text`) exit 2; a dead token exit 3 with the app's message; `HTTP_PROXY=http://127.0.0.1:9` set and the call still works.
- [ ] **Step 2: Run them** — FAIL.
- [ ] **Step 3: Implement** `tooltypes.py` (move the three classes unchanged), `tokens.py`, `api/copilot.py`, `cli.py`. Reinstall the package (`pip install -e backend --no-deps`) so `wocai.exe` exists in `.venv\Scripts`.
- [ ] **Step 4: Run them** — PASS.
- [ ] **Step 5: Commit** — `copilot-local 4: tokens, the call route and the wocai command`.

### Task 5: Agent stages through Copilot; the model engine deleted

**Files:**
- Create: `backend/wocai/copilot/stage.py`, `backend/tests/test_copilot_stage.py`, `backend/tests/test_copilot_stage_runs.py`
- Modify: `backend/wocai/runtime/runs.py` (`_drive`, `_run_stage`, `_preflight`, `_ENDED_BY`, `RunManager.__init__`), `backend/wocai/store/runstate.py`, `backend/wocai/runtime/report.py`, `backend/wocai/store/commands/agents.py` (`AgentSettings`, `Budgets`), `backend/wocai/store/store.py` (scaffold `agent.json`), `backend/wocai/store/transfer_format.py` (format version +1), `backend/wocai/main.py`
- Delete: `backend/wocai/models/`, `runtime/{loop,masking,compaction,tools,scope,context}.py`; tests `test_agent_loop`, `test_agent_scope`, `test_agent_tools`, `test_masking*`, `test_compaction*`, `test_reasoning`, `test_output_cut`, `test_model_adapter`, `test_mock_openai`, `test_stage_context`, `test_phase2_integration`, `fake_llm.py`, `mock_openai.py`, `loop_helpers.py`; rework `test_run_manager.py`, `test_stage_runs.py`, `test_run_report.py`, `test_live_run_guards.py`, `run_fixtures.py` to the fake Copilot

**Interfaces:**
- Consumes: `CopilotRunner`, `copilot_args`, `CopilotEvent` (Task 3); `TokenRegistry`, `Grant` (Task 4); `LocalScriptExecutor` (Task 2).
- Produces:
  - `EndedBy = Literal["finish_stage", "fail_stage", "no_result", "copilot_error", "time_limit", "internal_error"]` in `runstate.py`. `Budget`, `MaskRecord`, `CompactionRecord`, `StageCompaction`, the usage, cache and masking fields of `StageState`/`RunState` are deleted. `StageState` gains `session_file: str | None` (the `--share` file, run-folder relative) and `time_limit_s: int`.
  - `AgentSettings`: `model: str | None` (the Copilot model, free text, ≤ 100 characters), `time_limit_minutes: int | None = Field(default=None, gt=0, le=600)`, `outputs`. `Budgets` deleted.
  - `class StageToolset` in `copilot/stage.py`: `specs()` → `finish_stage(outputs: array[string], report: string)` and `fail_stage(tried: string, needed: string)`; `dispatch` records one `StageResult` (`status: Literal["finished","failed"]`, `outputs`, `report`, `reason`) with today's `finish_stage` checks (each output inside the run folder and present; a second result is refused: "The stage already has a result."). (Amended 2026-10-27, ruling R18: no output is required; `outputs` is optional, and a missing value is no file. The planned "at least one" check was deleted.) `result: StageResult | None`.
  - `def stage_prompt(*, soul, rules, agent, stage_folder, position, run_folder, manifest, previous) -> str` — Markdown with the content `build_stage_context` gives today (move `Manifest`, `Deliverable`, `PreviousAttempt` here), plus a "How to finish" part: run `wocai finish-stage --outputs <path> --outputs <path> --report @report.md` or `wocai fail-stage --tried "…" --needed "…"`, and "Do not stop before one of the two commands succeeded."
  - `async def run_copilot_stage(*, runner, tokens, base_url, project, project_root, agent, run_id, stage, prompt, model, time_limit_s, author, on_event) -> StageOutcome` where `StageOutcome(BaseModel)`: `status: Literal["finished","failed"]`, `ended_by: EndedBy`, `outputs: list[str]`, `report: str | None`, `reason: str | None`. It writes `prompt.md` into `<run folder>/<stage folder>/`, issues a stage token (author = the run's runtime author), runs Copilot with cwd = workspace, `add_dirs` = workspace, run folder, the folders of the inputs and upstream outputs, `deny_writes` = `canvas.json`, `agents/<agent>/agent.json`, `history`, and `share_file` = `<run folder>/<stage folder>/copilot-session.md`; revokes the token in `finally`. Ending: toolset result → that; else timed out → `time_limit`, reason "The stage passed its time limit of N min."; else exit code ≠ 0 → `copilot_error`, reason = stderr's last line (or "Copilot CLI exited with code N."); else → `no_result`, reason "Copilot ended without `wocai finish-stage`. Its last message: «…»" (cut at 300 characters).
  - `run.log` lines from events: `message` → kind `message`, `tool` → `tool`, `output` → `output`, `raw` → `raw`, `error` → `error`; each `<stage> <text>`, through the existing `log_line`.

- [ ] **Step 1: Write the failing tests.**
  - `test_copilot_stage.py` (unit, fake Copilot): `test_finish` (fake runs `wocai finish-stage --outputs <run>/out.md --report @report.md` after writing both files; outcome finished, outputs `[…/out.md]`); `test_finish_missing_output_then_fixed` (first call names a missing file: the CLI prints the refusal, exit 1; fake writes the file and calls again; finished); `test_fail` (`fail-stage`; failed, `ended_by == "fail_stage"`, reason holds tried and needed); `test_no_result` (Review Focus 1: fake emits a message "All done!" and exits 0; `no_result`, reason contains `All done!`); `test_copilot_error` (Review Focus 4: stderr "Error: not logged in", exit 1; `copilot_error`, reason `Error: not logged in`); `test_time_limit`; `test_token_dead_after` (Review Focus 2: fake starts a background `wocai finish-stage` delayed 3 s and exits; the late call exits 3, no result recorded); `test_prompt_file_saved` (the run folder has `10-x/prompt.md` with the soul, the rules and "wocai finish-stage"); `test_args_add_dirs` (the fake's `argv.json` has `--add-dir` for the workspace and the run folder, and `--deny-tool write(canvas.json)`).
  - `test_copilot_stage_runs.py` (integration through the HTTP API, Phase-2 style): a two-stage agent where stage 10's script crashes first and the fake "fixes" it (writes a new script, runs it, finishes) and stage 20 reads stage 10's output (Review Focus 3 project path); the run ends `finished`, `run-report.md` has both sections, `run.log` has the events, each stage folder has `copilot-session.md` (the fake writes the `--share` file), the agent's Output resolves. A resume after a `fail_stage` runs only the failed stage and the prompt names the previous attempt. A stage run (`kind: "stage"`) works.
- [ ] **Step 2: Run them** — FAIL.
- [ ] **Step 3: Implement `copilot/stage.py`.**
- [ ] **Step 4: Change `runs.py`.** `RunManager.__init__` takes `runner: CopilotRunner`, `tokens: TokenRegistry`, `base_url: str` in place of `models`. `_drive` reads the time limit (`settings.time_limit_minutes or app default`) and the model (`settings.model or app default`) per stage, calls `run_copilot_stage`, maps `StageOutcome` onto the stage as `outcome` is mapped today, keeps the `internal_error` arm, deletes the worker and model arms. `_preflight` no longer checks a model entry. `RunState.model` becomes `str | None` (the Copilot model of the run's first stage). `report.py`: the stage section has the time and how it ended, no spend.
- [ ] **Step 5: Delete** the model engine and its tests (Files list); rework the run tests to the fake Copilot.
- [ ] **Step 6: Run** the full suite: `..\.venv\Scripts\python -m pytest -q`. Expected: only the Assistant and config tests that Tasks 6 and 7 change fail; list them in the commit message.
- [ ] **Step 7: Commit** — `copilot-local 5: agent stages through Copilot; the model engine deleted`.

### Task 6: Assistant turns through Copilot

**Files:**
- Modify: `backend/wocai/assistant/service.py`, `backend/wocai/assistant/prompt.py`, `backend/wocai/assistant/tools.py` (delete `read_file`, `write_file`, `list_files`, `remember`, `forget` and their specs), `backend/wocai/store/transcript.py` (delete `usage`, `cache_reported`, `context_tokens`, `compactions`, `model` stays as the Copilot model), `backend/wocai/store/watcher.py` (turn author), `backend/wocai/main.py`, `backend/wocai/api/assistant.py`, `backend/wocai/store/user_config.py` (delete the app-wide memory), `backend/wocai/store/paths.py` (`ASSISTANT_MEMORY` deleted)
- Delete: tests `test_assistant_memory`, the memory parts of `test_user_config`/`test_me_api`
- Test: `backend/tests/test_copilot_turns.py`; rework `test_assistant_service.py`, `test_assistant_api.py`, `test_assistant_prompt.py`, `test_assistant_*_tools.py`, `test_phase3_integration.py`, `test_phase4_integration.py`, `test_undo_turn.py`, `test_watcher.py`

**Interfaces:**
- Consumes: Tasks 3 and 4; `AssistantToolset` (its `dispatch`, `snapshot`, `changes`).
- Produces:
  - `ProjectWatcher.__init__(…, live_turn_for: Callable[[str], str | None])`: a path that is not a live run's workspace, during a live turn, gets `Author(kind="assistant", id=<turn id>)` (§8.3).
  - `def turn_prompt(*, instructions: str, snapshot: dict, prior: list[TurnRecord], user_text: str, attachments: list[str]) -> str` in `prompt.py`: the instructions (today's system prompt, rewritten for Copilot: Copilot's own tools for text files; `wocai <tool>` for structure and runs; numbered stages with gaps; never edit `canvas.json`, `agent.json`, `history/`, `runs/`; never edit a running agent's workspace), the snapshot as JSON, the last `PRIOR_TURNS = 10` turns (user text and reply), the message, the attachment paths.
  - `AssistantService.__init__(…, runner, tokens, base_url, …)` (no `models`, no `config` key checks, no memory). A turn: the prompt file `assistant/turns/<turn id>.md`; cwd = project root; `add_dirs = [project root]`; `deny_writes = ["canvas.json", "agents/*/agent.json", "history"]`; env `WOCAI_URL`, `WOCAI_TOKEN`, `WOCAI_PROJECT`; `time_limit_s` from Settings (default 900); the steps from events (`tool` → a step, the working line); the reply = `final` or `last_message`; `changes` = the toolset's changes plus the turn's watcher entries (from `turn_range`); stop → the runner's cancel.
  - `TurnView.status` ends `finished`, `failed` (with the Copilot error or the time limit), `cancelled`.

- [ ] **Step 1: Write the failing tests** in `test_copilot_turns.py` (fake Copilot, through the API):
  - `test_turn_builds_an_agent`: the fake runs `wocai add-node --type agent --name extractor`, writes `agents/extractor/soul.md` directly, runs `wocai add-node --type stage --agent extractor --name extract`, emits a final "Done."; the turn ends `finished`, reply "Done.", the canvas has the agent, `soul.md` has the text.
  - `test_undo_turn_removes_all`: after it, `POST …/history/undo-turn` removes the agent, the direct `soul.md` edit and the stage: the project is as before.
  - `test_direct_edit_has_turn_author`: the history entry of the `soul.md` edit has `author.kind == "assistant"` and the turn id.
  - `test_run_workspace_edit_is_the_run`: during a live run of agent A, the fake writes `agents/A/workspace/x.txt`; the entry belongs to the run, not the turn.
  - `test_turn_copilot_error` (Review Focus 4): stderr + exit 1 → turn `failed`, reason the stderr line.
  - `test_turn_stop`: Stop during `sleep 30` → `cancelled` within 5 s, no orphan child.
  - `test_turn_prompt_has_history`: the second turn's prompt file has the first turn's user text and reply.
  - `test_attachment_paths_in_prompt`.
- [ ] **Step 2: Run them** — FAIL.
- [ ] **Step 3: Implement** the watcher hook, `turn_prompt`, the service changes, the transcript and memory deletions.
- [ ] **Step 4: Run** `..\.venv\Scripts\python -m pytest -q` — PASS except the config tests of Task 7.
- [ ] **Step 5: Commit** — `copilot-local 6: Assistant turns through Copilot`.

### Task 7: Settings for Copilot; keys, models, prices and guards deleted

**Files:**
- Create: `backend/wocai/copilot/check.py`, `backend/tests/test_copilot_check.py`
- Modify: `backend/wocai/store/config.py` (`Defaults`, `AppSettings`), `backend/wocai/api/config.py`, `backend/wocai/api/me.py`, `backend/wocai/store/user_config.py` (`UserSettings.assistant_model` deleted), `backend/wocai/main.py` (no guard middleware), `backend/wocai/api/files.py`, `backend/wocai/store/export.py` (no key scan), `backend/tests/conftest.py` (delete the `WOCAI_ALLOWED_HOSTS` line), `backend/openapi.json`
- Delete: `backend/wocai/api/guard.py`, `backend/wocai/store/keyscan.py`, tests `test_origin_guard`, `test_key_scan`, `test_redaction`, the model and key parts of `test_config_api`/`test_config_store`/`test_me_api`

**Interfaces:**
- Produces:
  - `Defaults`: `copilot_path: str | None = None`, `agent_model: str | None = None`, `assistant_model: str | None = None`, `stage_time_limit_minutes: int = Field(default=20, gt=0, le=600)`, `turn_time_limit_minutes: int = Field(default=15, gt=0, le=120)`, `script_timeout_s`, `script_output_cap_bytes`, the three history caps. Deleted: the budgets, `script_memory_cap_mb`, masking, compaction, models, prices, keys, `redactor`, `contains_secret` (each caller loses the call).
  - `async def check_copilot(command: tuple[str, ...] | None) -> CopilotCheck` with `CopilotCheck(BaseModel)`: `found: bool`, `path: str | None`, `version: str | None`, `message: str`. It runs only `<copilot> --version` (timeout 20 s); never a prompt. The login check is added after the probe (`.docs/copilot-connection.md` says how).
  - `POST /copilot/check` (POST since the final review, so the Origin guard covers it) → `CopilotCheck`. `GET/PUT /config/app` keep their shape with the new `Defaults`.
- [ ] **Step 1: Write the failing tests:** `test_copilot_check.py` — `test_found` (fake answers `--version` with `1.2.3`; `found`, `version == "1.2.3"`), `test_not_found` (message names `winget install GitHub.Copilot` and `npm install -g @github/copilot`), `test_hangs` (fake sleeps; the check returns `found=False` with "did not answer in 20 s" — use a 1 s test timeout parameter). `test_config_api.py` — `PUT /config/app` with `stage_time_limit_minutes: 0` → 422 naming the field; a valid PUT round-trips; the old keys (`masking`) → 422 (extra forbidden).
- [ ] **Step 2: Run them** — FAIL.
- [ ] **Step 3: Implement**; delete the guards, keys and models; regenerate `openapi.json` with `python -m wocai.api.schema`.
- [ ] **Step 4: Run** the full backend suite — PASS, all of it. Then `grep -rn "masking\|compaction\|ModelEntry\|api_key\|worker\|docker" backend/wocai` gives nothing but unrelated words (check each hit).
- [ ] **Step 5: Commit** — `copilot-local 7: Copilot settings; keys, models, prices and guards deleted`.

### Task 8: The interface

**Files:**
- Delete: `frontend/src/assistant/{ContextMeter,ContextMeter.test,ModelPicker,ModelPicker.test,MemoryDrawer,meter,provider}.ts(x)`, `frontend/src/money{,.test}.ts`, `frontend/src/runs/CacheRate.tsx`, `frontend/src/environment/` (whole), `frontend/src/settings/{ModelForm,ModelForm.test,ModelsSection,AssistantSection,modelForm,modelForm.test,masking,masking.test,compaction,compaction.test}.ts(x)`, `frontend/src/setup/` (whole; replaced)
- Create: `frontend/src/settings/CopilotSection.tsx` (+ test), `frontend/src/setup/CopilotCheck.tsx` (+ test)
- Modify: `frontend/src/api/generated.ts` (`npm run gen:api`), `assistant/{Composer,TurnFooter,TurnItem,format,AssistantPanel}.tsx`, `runs/{RunsPanel,StageTimelineView,stageTimeline}.ts(x)`, `store/runStore.ts` (`spendLabel`, `hitRateLabel` deleted), `settings/{SettingsSheet,SharedSections,rails}.ts(x)`, `inspector/AgentSettings.tsx` and `agentSettingsForm.ts`, `console/` (the new line kinds `message`, `tool`, `output`, `raw`), `shell/` (no Environment panel in the layout, the default layout and "Reset layout"), `vscode.ts` (+ test), `App.tsx` (first-run check)

**Interfaces:**
- Consumes: the regenerated API types (Tasks 5–7): `AgentSettings.model`, `time_limit_minutes`; `Defaults` of Task 7; `CopilotCheck`; `StageState.ended_by` values; `StageState.session_file`.
- Produces: `vscodeFileLink(absPath: string): string` → `vscode://file/D:/a%20b/x.md` (forward slashes, drive kept, each segment percent-encoded).

- [ ] **Step 1: Write the failing tests:** `vscode.test.ts` — `vscodeFileLink("D:\\Ana Maria\\p\\x.md") === "vscode://file/D:/Ana%20Maria/p/x.md"`; `CopilotSection.test.tsx` — it shows the found version, and "Check Copilot" calls `POST /copilot/check`; `CopilotCheck.test.tsx` — not found shows both install commands and a "Check again" button; `AgentSettings` test — the Copilot model field and the time limit field save `{model, time_limit_minutes}`; `StageTimelineView` test — a stage shows its time and "Ended without finish-stage" for `no_result`, "Copilot error" for `copilot_error`, "Time limit" for `time_limit`, and a "Copilot session" link when `session_file` is set; `TurnFooter` test — it shows the time only.
- [ ] **Step 2: Run** `cd frontend; npm test` — FAIL.
- [ ] **Step 3: Implement** the deletions and changes. Remove every import of the deleted files; the Console renders the new kinds with today's styles (tool lines use `text-secondary`, R15).
- [ ] **Step 4: Run** `npm test`, `npx tsc -b`, `npm run lint`, `npm run build` — all green.
- [ ] **Step 5: Commit** — `copilot-local 8: the interface for Copilot`.

### Task 9: The scripts for testers, and the probe

**Files:**
- Create: `setup.ps1`, `start.ps1`, `dev.ps1`, `probe-copilot.ps1`, `backend/tests/test_scripts_ps1.py`

**Interfaces:** none for code; the scripts call `python -m wocai`, `pip`, `npm`, `copilot`.

- `setup.ps1`: stop with a clear message when `py -3.12` or `node` is missing; make `.venv` if absent; `pip install -r backend\requirements.txt -r requirements-docs.txt`; `pip install -e backend --no-deps`; `npm ci` and `npm run build` in `frontend`; print `copilot --version` or the two install commands. Re-runnable. No admin rights. `$ErrorActionPreference = "Stop"`.
- `start.ps1`: refuses when `frontend\dist` or `.venv` is missing (says "Run setup.ps1 first"); runs `.venv\Scripts\python -m wocai`; prints `Open http://localhost:8700`.
- `dev.ps1`: the backend as in `start.ps1` with `WOCAI_STATIC_ROOT=""`, and tells the developer to run `npm run dev` in `frontend`.
- `probe-copilot.ps1`: asks "This uses a few Copilot requests. Continue? (y/n)"; makes a temp folder; runs, each with a 5-minute limit, and writes `copilot-probe-report.md` in the repo root with the raw outputs: `copilot --version`; a `-p` run in JSON that writes `hello.txt` and answers "done" (all JSON lines kept); the exit code of that run; a run with a bad flag (exit code, stderr); a run that tries to write outside its `--add-dir` (did the file appear?); a run with `--deny-tool write(blocked.txt)` that tries to write `blocked.txt`, and one with `--deny-tool write(sub/*)` (did the files appear?); a run with `--share` (did the file appear?); a run with `--model gpt-5` (did it start?); a run with `COPILOT_GITHUB_TOKEN=invalid` and `COPILOT_HOME` set to an empty temp folder (how a missing login shows); a run that is stopped after 5 s (its exit code). Each part has a heading and says what to look for.
- [ ] **Step 1: Write the failing test** `test_scripts_ps1.py`: each `.ps1` parses (`powershell -NoProfile -Command "[System.Management.Automation.Language.Parser]::ParseFile('<f>', [ref]$null, [ref]$e); $e.Count"` prints `0`); `start.ps1` without `frontend\dist` (a temp copy of the repo layout with only the script) exits non-zero and prints `setup.ps1`.
- [ ] **Step 2: Run it** — FAIL.
- [ ] **Step 3: Write the four scripts.**
- [ ] **Step 4: Run it** — PASS. Then run `setup.ps1` and `start.ps1` for real on this machine; open `http://localhost:8700`; the picker shows; Settings → Copilot shows "not found" (Copilot is not installed here). Record the result in the commit message.
- [ ] **Step 5: Commit** — `copilot-local 9: setup, start, dev and probe scripts`.

## Part 2 — Docs and the browser test

### Task 10: The e2e happy path, native

**Files:**
- Modify: `frontend/playwright.config.ts`, `frontend/e2e/run.mjs`, `backend/tests/e2e_backend.py`, the e2e specs that touch removed parts (models, setup, environment)

**Interfaces:** `e2e_backend.py` starts the app on 8701 with a temp root and `WOCAI_COPILOT_COMMAND` = the fake Copilot, whose script makes the stage write `out.md` and call `wocai finish-stage`.

- [ ] **Step 1:** Change `run.mjs` to start `..\.venv\Scripts\python tests\e2e_backend.py` (no Docker); keep Vite on 5174.
- [ ] **Step 2:** Change the specs: the setup flow becomes the Copilot check page (the fake answers `--version`); the happy path is: drop an input → add an agent with one stage → Run → the Output appears and opens; an Assistant turn with the fake adds a stage and "Undo this turn" removes it.
- [ ] **Step 3: Run** `cd frontend; npm run e2e` — all specs PASS.
- [ ] **Step 4: Commit** — `copilot-local 10: the e2e path on Windows with the fake Copilot`.

### Task 11: The docs and the Copilot instructions

**Files:**
- Modify: `Wocai/SPEC.md`, `Wocai/USER-GUIDE.md`, `.docs/architecture.md`, `.claude/CLAUDE.md`, `.claude/rules/rules.md`, `.docs/todo.md`, `.docs/conventions.md` (if it names model tools), `.claude/agents/*.md` (the worker, Docker and model-adapter parts)
- Create: `AGENTS.md`, `.docs/copilot-connection.md`, `README.md` (short: what this branch is, the three commands)

- [ ] **Step 1: SPEC.md** — a new amendment paragraph at the top (2026-10-27, the branch, "approved with the design"); delete the sections and sentences about the worker, Docker, the egress proxy, project environments, models, keys, prices, the loop, masking, compaction, prompt caching, reasoning, the context meter and the guards; write the Copilot parts: §5 a stage through Copilot (prompt file, `wocai finish-stage`, the five endings, the session file, the time limit), §6 the Assistant through Copilot, a new section for the `wocai` command and its tokens, §8 the Copilot settings, §10 the Windows start, §11 the simplified safety (U7, U8), §13 the tests with the fake Copilot. A `grep -n "worker\|docker\|masking\|compaction\|api_key\|egress" Wocai/SPEC.md` finds only sentences that say these are not in the branch.
- [ ] **Step 2: USER-GUIDE.md** — prerequisites, `setup.ps1`, `start.ps1`, the Copilot login, where the projects are, backup (copy the `projects` folder), export and import, "Check Copilot", the probe.
- [ ] **Step 3: architecture.md, CLAUDE.md, rules.md** — the component map and the invariants of the branch (path confinement for the API only; one provider; no worker; tests on Windows with the fake Copilot); "How to Run" with the PowerShell commands.
- [ ] **Step 4: AGENTS.md** — for a Copilot CLI session that continues the work: what the branch is; how to run the app and the tests (exact commands); the rules (copied from `rules.md`, with a line that `.claude/rules/rules.md` is the source); the map of the docs; "To change how Wocai reads Copilot's output, follow `.docs/copilot-connection.md`".
- [ ] **Step 5: `.docs/copilot-connection.md`** — numbered steps: 1 run `probe-copilot.ps1`; 2 for each part of the report, what it means and which file and function to change (`events.py` `parse_line` and its tests for the event types; `copilot_args` for a blocked flag; `fake_copilot.py` so the tests use the real format; `check.py` for the login check); 3 run the tests (exact command); 4 run one demo workflow; 5 record the Copilot version in `README.md`.
- [ ] **Step 6: todo.md** — a TASK entry for this branch's work (done items to `todo_done.md`), the probe as the open item for the user.
- [ ] **Step 7: Commit** — `copilot-local 11: docs and Copilot instructions`.

## Part 3 — The connection at work (the user)

Not tasks for the builder: the user runs `probe-copilot.ps1` on a work machine and follows `.docs/copilot-connection.md`, then one demo workflow.
