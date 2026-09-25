# Phase 8C — Project environment, script runs, Assistant script tools: design spec

Written 2026-09-25 from a brainstorm with the user and web research (uv).
Status: **approved design**, not yet planned. Spec deltas: CR-009 (items
C1–C8). Phase 8 items: 8A container workspace, 8B worker container, 8C
(this file, **depends on 8B**), 8D token economy.

## Goal

The Assistant works like a normal coding harness: it writes a script,
prepares the packages the script needs, runs the script and reads the
output. Agents run in the environment that the Assistant (or the human)
prepared, and cannot change it. Humans have the same actions through the
UI.

## Principle (user ruling, recorded for later phases)

**Every object that can run has a Run action, for the human and for the
Assistant, through the same path, and the result is a real run folder.**
Phase 8 builds only the **script run**. A **stage run** and a **chain run**
go to the backlog (see "Backlog" below).

## Decisions (user rulings, 2026-09-25)

| Decision | Ruling |
|---|---|
| Who changes packages | The Assistant and the human. Agents do not install. |
| Scope of one environment | One per project. All agents and the Assistant in the project use it. |
| How packages are changed | The file controls; a Sync action applies it. No imperative `install_package`. |
| Two files | `requirements.in` (wanted) and `requirements.txt` (exact pins, made by Sync). |
| Installer | `uv` (`uv pip compile`, `uv venv`, `uv pip sync`). |
| Sync output | Visible to the human and the Assistant. Each sync writes a log file. |
| Where a test of a script runs | A real run folder: a new run kind, `script`, with no LLM. |
| Curated packages | Move out of the image into the default `requirements.in` of a new project. |

## On disk

```
projects/<project>/
  environment/
    requirements.in        # wanted packages — human and Assistant edit it; undoable
    requirements.txt       # exact pins — written by Sync; undoable (author: who pressed Sync)
    logs/<timestamp>.log   # one per sync — a record, not undoable, deletable
  agents/<agent>/runs/<run-id>/   # a script run uses the same folder shape as an agent run

/data/envs/<project>/      # the venv — NOT state; worker-only volume `wocai-envs`
/data/envs/.uv-cache/      # uv cache, same volume, so uv can hardlink
```

- `requirements.txt` starts with a header line
  `# wocai: requirements.in sha256=<hex>`. It says which `.in` the pins
  came from.
- The venv holds `/data/envs/<project>/.wocai-synced` with the sha256 of
  the `requirements.txt` it was installed from.
- A new project gets `environment/requirements.in` from the scaffold:
  `numpy`, `pandas`, `openpyxl`, `pillow`, `pypdf` (one per line, no pins).
- The venv is made with `uv venv --python /usr/local/bin/python3.12`
  (no `--system-site-packages`), so a script sees only the project's
  packages, not the backend's.
- `UV_CACHE_DIR=/data/envs/.uv-cache`, `UV_LINK_MODE=hardlink` (the cache
  and the venvs share one volume).

## Environment states

| State | Rule |
|---|---|
| `missing` | no `requirements.in` |
| `stale` | no `requirements.txt`, or its header hash ≠ sha256 of `requirements.in` |
| `not_built` | pins are current, but the venv is missing or its `.wocai-synced` ≠ sha256 of `requirements.txt` |
| `failed` | the last sync failed (its log is named) |
| `syncing` | a sync is live |
| `ready` | pins current and the venv matches them |

The app derives the state from the files and one worker call
(`GET /env/<project>` returns the venv's `.wocai-synced` hash or `null`).

## Actions

### Sync

1. Refuse if a run (agent or script) is live in the project:
   `environment_busy`, naming the run.
2. If `requirements.in` is missing, write the default list first (as the
   scaffold does).
3. If the state is `stale`: the worker runs `uv pip compile
   requirements.in` (output to the answer, not to disk).
4. The worker runs `uv venv` (if needed) and `uv pip sync` from the pins.
5. The worker streams the log lines to the app while it works, then
   returns the status, the pins text and the full log.
6. The **app** writes `requirements.txt` (only if it changed) and
   `logs/<timestamp>.log` through the project store — one write path. The
   pins write is a history entry with the author of the Sync. The log is
   written as a record (like run files).
7. `environment.changed` WebSocket events carry the state and the log
   lines as they come.

### Update

The same as Sync, but step 3 always runs, with `--upgrade`, so every pin
moves to the newest allowed version.

### At the start of a run (agent or script)

- `missing` or `stale` → the run refuses to start: "environment not
  synced — press Sync (Environment panel)", with the last log's path if a
  sync failed. This is the existing "name what must run first" rule.
- `failed` → refuse, the same way.
- `not_built` → the worker installs from the pins automatically (same
  versions, so it is safe), writes a log, then the run starts. If that
  install fails, the run refuses to start and names the log.
- `syncing` → refuse: "a sync is running".
- `ready` → start.

### Script run (new run kind)

- Where: **Run** on any `.py` file under `agents/<agent>/` (stage scripts
  or workspace). The run folder is `agents/<agent>/runs/<run-id>/`.
- `run.json` gets a field `kind`: `"agent"` (every existing run) or
  `"script"`. A script run records: the script path, the arguments, the
  exit code, how it ended, the duration, the limits.
- `run-report.md`: one section `## Script — <date>` with the command line,
  the exit code, how it ended, the duration and the files the script made.
- `stdout.txt` and `stderr.txt`: the full streams, within the output cap.
- cwd is the run folder. The interpreter is the project venv's.
- A script run can run while an agent run of the same agent is live. The
  "one live run per agent" rule applies to agent runs only.
- **A script run never changes an Output.** Outputs follow the latest
  successful **agent** run, or their pin. A pin cannot point at a script
  run.
- Files the script made surface in the unplaced-files tray, as a run's do.
- It is deleted like any run. It is not undoable.

## Assistant tools (16 → 18)

- `run_script(path, args=[])`: starts a script run and waits for it.
  Returns: the run id, the exit code, how it ended, the **last 4,000
  characters** of stdout and of stderr, the paths of `stdout.txt`,
  `stderr.txt` and the files the script made. For more, the Assistant uses
  `read_file` with paging.
- `sync_environment(update=false)`: runs Sync (or Update) and waits.
  Returns: the state, the **last 4,000 characters** of the log, the log
  path, and a one-line diff of the pins (added, removed, changed).
- The Assistant edits `requirements.in` with `write_file`, as any file.
- The system prompt teaches: edit `requirements.in`, then
  `sync_environment`, then `run_script`, read the output, fix, repeat;
  one full agent run at the end.
- Agents get **no** new tool. Their `run_script` uses the project venv.
  Their read scope gains `environment/requirements.txt`, so an agent can
  see what is installed.

## Worker additions (on top of 8B)

- `POST /env/sync` `{project, update}`: NDJSON stream of log lines, then a
  final object `{status, pins, log}`.
- `GET /env/{project}`: `{synced_hash | null}`.
- `DELETE /env/{project}`: removes the venv (the app calls it when a
  project is deleted).
- `POST /run` gets `python` = `/data/envs/<project>/bin/python`.
- Index settings from the worker's environment: `WOCAI_UV_INDEX_URL`,
  `WOCAI_UV_FIND_LINKS`, `WOCAI_UV_OFFLINE` (tests use a local wheel
  folder). Proxy variables for uv only.
- `uv` is added to the image as a pinned, hashed wheel in
  `backend/requirements.lock` (uv is published on PyPI as a wheel), so it
  uses the existing hashed install.
- The image drops the `scripts` extra: pandas and the others leave the
  app.

## UI

- **Environment panel** (dockview): the state badge; `requirements.in`
  and `requirements.txt` (open in file windows); **Sync** and **Update**;
  the live log of the current sync; a list of past logs (open, delete).
- **Run** button on script rows in the agent node and in `.py` file
  windows under an agent. A small dialog asks for the arguments (one line,
  shell-like split). On start, the run opens in the run monitor.
- The runs list shows a `script` badge on script runs.
- "Open in VS Code" on the environment folder and on each log.

## Error handling

- A sync fails: state `failed`; the log names the uv error; the Assistant
  gets the tail. uv's messages are short, which saves tokens.
- The worker is down: Sync and Run fail with `script worker unavailable`
  (8B).
- A package with a C build step fails to build: the log says so. The user
  guide notes that the image has no compiler; wheels only.
- The volume is full: the uv error reaches the log.

## Tests (no network)

- A fixture folder of small local wheels (built in the test session);
  the worker runs with `WOCAI_UV_FIND_LINKS=<folder>` and
  `WOCAI_UV_OFFLINE=1`.
- Sync: `missing` → default `.in` written; `stale` → compile + install;
  pins header hash; `ready`.
- Update: the pins move to the newer local wheel.
- A package that does not exist: `failed`, the log names it.
- Run start: refuses on `missing`, `stale`, `failed`, `syncing`;
  auto-installs on `not_built`; refuses when that install fails.
- Sync refused during a live run; a run refused during a sync.
- Script run: the folder, `run.json` `kind: "script"`, the report section,
  the streams; a crashing script gives exit code ≠ 0 and a complete
  record; Outputs ignore a script run; a pin to a script run is refused;
  a script run and an agent run of the same agent run together.
- Assistant (fake LLM): edit `.in` → `sync_environment` → `run_script` →
  read `stdout.txt`; the tool results carry at most 4,000 characters per
  stream; undo of the turn reverts both `requirements.in` and
  `requirements.txt`.
- The venv has no backend package: `import fastapi` fails in a script.
- Project delete removes the venv.
- Frontend: the Environment panel states and buttons; the Run dialog; the
  `script` badge.

## Spec deltas (CR-009, items C1–C8)

- **C1** §3: `environment/` in the layout and the contract (the venv is
  not state).
- **C2** §4: the Environment panel; the Run button on scripts; the
  `script` badge.
- **C3** §5 Run lifecycle: the environment check at run start; the script
  run kind; Outputs ignore script runs.
- **C4** §5 or a new §5 subsection: the principle "every runnable object
  has a Run action, same path for human and Assistant".
- **C5** §6: the two new Assistant tools and the teaching in the prompt.
- **C6** §9: "Ships in the image for agent scripts" is replaced by the
  project environment and its default list.
- **C7** §11: scripts and syncs have internet access; the image has no
  compiler.
- **C8** §13: tests use local wheels, never the network.

## Backlog (to `.docs/todo.md` when 8C is planned)

- Stage run: a new run folder that takes the earlier stages' outputs from
  a source run (default: the latest successful one), refuses and names the
  stage that must run first when none has them, and records the source
  run in the report.
- Chain run: this agent, then each agent downstream.
- Agents installing packages (the user is not sure; revisit after use).

## Out of scope

- Other script languages.
- A per-agent environment.
- Network limits for scripts (§16).
