# Phase 8B — Worker container: design spec

Written 2026-09-25 from a brainstorm with the user. Status: **approved
design**, not yet planned. Spec deltas: CR-009 (items B1–B5). Phase 8 items:
8A container workspace, 8B (this file), 8C project environment (depends on
8B), 8D token economy. 8B uses the `wocai-projects` volume from 8A.

## Goal

No model — the Assistant or an agent — can read the API keys, not even by
mistake. Scripts run in a **second container** that has no `/data/config`.

## Why the scripts, and only the scripts, move

A model acts only through the tools that the loop gives it. Today:

| Path to the keys | Today | After 8B |
|---|---|---|
| The key in the model's context | No: the adapter puts it only in the HTTP `Authorization` header | same |
| `read_file`, `list_files`, `write_file` | No: path confinement accepts only paths in the project and the agent's scopes | same |
| Memory files | No: a memory that holds a configured key stops the Assistant | same |
| `run_script` | **Yes**: a script is real code, runs as the backend's user and can open `/data/config/models.json` | **No**: the worker has no `/data/config` |

So the tool loop stays in the app process (it only makes HTTP calls to the
model and dispatches tools). Moving the loop gives no benefit and adds a
network hop.

## Decisions (user rulings, 2026-09-25)

| Decision | Ruling |
|---|---|
| Separation | Two containers: app (backend, loop, keys) and worker (scripts). |
| App ↔ worker link | Approach 1: HTTP over a Unix socket in a shared volume. `docker exec` (needs the Docker socket) is rejected; a file job queue gives no benefit. |
| Networks | Two Docker networks. The worker is not on the app's network. |
| Script file visibility | A script may read its whole project, as a VS Code harness can. Accepted for now. |
| Agents starting agents (subagents) | Not now. |

## Topology

```
                 Internet (model provider; PyPI in 8C)
                     ▲                  ▲
                     │ NAT via host     │ NAT via host
   ┌─────────── app-net ────┐   ┌──── worker-net ────────┐
   │  wocai (app)           │   │  wocai-worker          │
   │  backend, loop, UI     │   │  runs scripts          │
   │  /data/config (keys)   │   │  NO /data/config       │
   │  127.0.0.1:8700 → host │   │  no published port     │
   └──────────┬─────────────┘   └──────────┬─────────────┘
              └──── wocai-socket volume ───┘
                    /run/wocai/worker.sock
```

| Volume | app | worker |
|---|---|---|
| `wocai-projects` → `/data/projects` | rw | rw |
| `./config` → `/data/config` | rw | **absent** |
| `wocai-home` → `/home/wocai` | rw | absent |
| `wocai-socket` → `/run/wocai` | rw | rw |
| `wocai-envs` → `/data/envs` (8C) | absent | rw |

Both containers: the `runtime` image, uid 1000, `init: true`,
`no-new-privileges`, `cap_drop: ALL`. The worker's command is
`python -m wocai.worker`. The app has `depends_on: worker` with
`condition: service_healthy`. The worker's healthcheck calls `GET /health`
over the socket. The worker does not get the Docker socket.

## Components

### Worker service (`backend/wocai/worker/`)

- A small ASGI app served by uvicorn on the Unix socket
  (`--uds /run/wocai/worker.sock`). At start it sets the socket's mode to
  `0600`.
- `GET /health` → `{"ok": true}`.
- `POST /run` with `{script, args, cwd, limits, python}`. The body of the
  answer is the result: exit code, stdout and stderr (capped), the
  truncation flags, the duration, how it ended (`exit`, `timeout`,
  `killed`). `python` is the interpreter path; 8B sends the worker's own
  interpreter, 8C sends the project venv's.
- **Cancel:** if the client closes the connection while the script runs,
  the worker kills the script's process group (SIGTERM, then SIGKILL after
  2 s). This is the current executor logic, moved.
- **Path check (second line):** the worker resolves `cwd` and `script` and
  refuses (400, `path_outside_projects`) unless both are under
  `/data/projects` with no symlink escape. The app's confinement stays the
  first line.
- The environment allowlist, the memory limit (`RLIMIT_AS`), the timeout
  and the output cap move from `backend/wocai/runtime/executor.py`
  unchanged.
- It imports nothing from `wocai.store.config` and reads no setting file.
  The limits come in each request.

### App side (`backend/wocai/runtime/`)

- `WorkerClient` replaces the in-process executor. It has the **same**
  `run()` interface and result type, so `runtime/tools.py`, the loop and
  the run manager do not change.
- It uses `httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=…))`.
  Cancelling the awaiting task closes the request, which kills the script
  (above).
- Socket path from `WOCAI_WORKER_SOCKET` (default
  `/run/wocai/worker.sock`).
- `main.py` builds one `WorkerClient` where it builds the executor today.

### Rules and SPEC wording

- The rule "the project store and the script executor are the only
  components that touch disk" stays true: the worker is the script
  executor, moved to another process. The worker writes nothing except
  what the script writes.

## Error handling

- Worker not reachable (socket missing, connection refused, a 5xx):
  `run_script` returns an infrastructure error, and the run **fails
  loudly** with the reason `script worker unavailable` and the socket path.
  This follows the rule "a run fails on infrastructure breakage".
- A script crash, a timeout, a memory kill: a **tool result**, as today.
- The worker refuses a path: an infrastructure error (it means the app's
  own check has a defect), logged at error level.

## Development and tests

- `docker-compose.dev.yml`: a `worker-dev` service (the `dev` image, the
  source bind mount, `python -m wocai.worker`), the socket volume, the same
  networks.
- **pytest:** a fixture starts the real worker ASGI app with uvicorn on a
  temporary socket in the test process. The executor tests move to the
  worker and run over that socket. The fake-LLM integration tests
  (including the deliberately crashing script) use a `WorkerClient` on
  the same fixture. No test uses an in-process shortcut.
- `backend/tests/e2e_backend.py` starts a worker on a temporary socket
  next to its backend. `npm run e2e` passes unchanged.
- New tests: worker refuses a path outside `/data/projects` and a symlink
  escape; cancel kills the process group; worker down → the run fails
  with `script worker unavailable`; the result shape equals the old
  executor's.
- Manual (exit record), with the production compose:
  - a script that opens `/data/config/models.json` gets
    `FileNotFoundError`;
  - a script cannot resolve the name `wocai`;
  - a stop during a run kills the script in the worker;
  - `docker compose down` completes in about 4 s, as today.

## Known limits (recorded in SPEC §11)

- Since 8A, `/home/wocai` is the volume `wocai-home` (it keeps the VS Code
  server). Until 8B moves scripts out, a script runs as the same uid in the
  app container, so a file it writes under `$HOME` survives a rebuild. 8B
  removes this path for scripts (the worker has no `wocai-home`); the
  security-expert rules on it when 8B is planned.
- On Docker Desktop a container can reach ports the host publishes
  (`host.docker.internal:8700`); on Linux it can reach the host's LAN
  address when the port is published to the LAN. So a script can call the
  app's API. No API returns a key, so the keys stay safe; but a script can
  change a project outside the "agent run" author. The fix belongs to the
  authentication work (§16).
- Scripts have full internet access (needed for 8C installs and useful for
  scripts). Limiting it is later work.
- A script can read every project in the volume, not only its own.

## Spec deltas (CR-009, items B1–B5)

- **B1** §9 table: "Script executor" becomes "Script worker: a separate
  container, reached over a Unix socket; subprocess runner with cwd lock,
  timeout, memory cap, output capture". The data flow line names it.
- **B2** §9 opening: "One backend process" → "one app process and one
  script worker".
- **B3** §10 Production: two containers from one image, the networks and
  the volume table.
- **B4** §11 Secrets and Script rails: the keys are not in the worker; the
  known limits above.
- **B5** §16: "Remote host: authentication closes the published-port
  path"; "network limits for scripts".

## Out of scope

- Per-script isolation (a container or namespace per script) — §16.
- Package installs — 8C.
- Subagents.
