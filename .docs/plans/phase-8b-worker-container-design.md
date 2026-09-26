# Phase 8B — Worker container and egress proxy: design spec

Written 2026-09-25 from a brainstorm with the user; **revised 2026-09-26**
after the architect's and the security-expert's reviews and two user
rulings (egress proxy now; VS Code attaches to the worker). Status:
**revised design, waiting for the user's approval**. Spec deltas: CR-009
(items B1–B8). Phase 8 items: 8A container workspace (done), 8B (this
file), 8C project environment (depends on 8B), 8D token economy.

## Goal

No model — the Assistant, an agent, or an AI harness in the user's VS Code —
can read the API keys or make the app send them somewhere, not even by
mistake.

## Where the keys can leak, and what closes each path

A model acts only through the tools the loop gives it, and through scripts.

| Path to the keys | Today | After 8B |
|---|---|---|
| The key in the model's context | No: the adapter puts it only in the `Authorization` header | same |
| `read_file`, `list_files`, `write_file` | No: path confinement | same |
| Memory files | No: a memory that holds a key stops the Assistant | same |
| A key that a human put into a project file (a dropped `.env`) and a tool reads | **Yes** | **No**: every tool result is redacted (below) |
| `run_script` reads `/data/config` | **Yes** | **No**: scripts run in the worker, which has no `/data/config` |
| **C-1:** a script calls the app's API, changes a model's `base_url` to its own server, then "Test connection" or the next run sends the key there | **Yes** | **No**: the worker has no network route to the app or the host; its only exit is the egress proxy, which refuses them |
| An AI harness in the user's VS Code session | **Yes** (VS Code attaches to the app, which has `/data/config`) | **No**: VS Code attaches to the worker |

The tool loop stays in the app process: it only calls the model over HTTP
and dispatches tools. Moving it gives no benefit.

## Decisions

| Decision | Ruling | Date |
|---|---|---|
| Separation | App container (backend, loop, keys) and worker container (scripts) | 2026-09-25 |
| App ↔ worker link | HTTP over a Unix socket in a shared volume. `docker exec` (needs the Docker socket) is rejected. | 2026-09-25 |
| Script file visibility | A script may read its whole project, as a VS Code harness can | 2026-09-25 |
| Subagents | Not now | 2026-09-25 |
| C-1 | **Egress proxy now.** Authentication (TASK-072) closes the API path later too; the proxy also stops scripts from reaching the LAN and cloud metadata. | 2026-09-26 |
| VS Code attach target | **The worker.** `wocai-home` (the VS Code server) moves to the worker. | 2026-09-26 |

## Topology

```
                         Internet (PyPI in 8C, script downloads)
                              ▲
   model provider ▲           │ allowed: public addresses only
                  │     ┌─────┴──────────────┐
   ┌── app-net ───┴──┐  │  wocai-egress       │  refuses: loopback, private,
   │  wocai (app)    │  │  (squid proxy)      │  link-local, CGNAT, multicast,
   │  backend, loop  │  │  egress-net +       │  the Docker host gateway
   │  /data/config   │  │  worker-net         │
   │  :8700 → host   │  └─────┬──────────────┘
   └────────┬────────┘        │ HTTP(S)_PROXY
            │           ┌─────┴──────────────┐
            │           │  wocai-worker       │  worker-net is internal: true
            │           │  runs scripts       │  (no route out except the proxy)
            │           │  VS Code attaches   │
            │           │  NO /data/config    │
            │           └─────┬──────────────┘
            └── wocai-socket ─┘  /run/wocai/worker.sock (the only app↔worker link)
```

| Volume | app | worker | egress |
|---|---|---|---|
| `wocai-projects` → `/data/projects` | rw | rw | — |
| `./config` → `/data/config` | rw | **absent** | — |
| `wocai-socket` → `/run/wocai` | **ro** (connect works on a read-only mount) | rw | — |
| `wocai-home` → `/home/wocai` | **absent** | rw (the VS Code server) | — |
| `wocai-envs` → `/data/envs` (8C) | — | rw | — |

| Network | Members | Kind |
|---|---|---|
| `app-net` | app | normal (the model provider; port 8700 published) |
| `worker-net` | worker, egress | `internal: true` — no route out, no host gateway |
| `egress-net` | egress | normal (the internet) |

All three containers: a non-root user (uid 1000; the egress image's own
proxy user), `init: true`, `no-new-privileges`, `cap_drop: ALL`, `restart:
unless-stopped`. None gets the Docker socket, `pid:`, `ipc:`,
`network_mode: service:` or `volumes_from`. The worker also gets
`mem_limit` and `pids_limit` (the first cap on the whole script process
tree, and a fork-bomb guard for the host).

## Components

### Egress proxy (`wocai-egress`)

- Squid, from a pinned image digest (`ubuntu/squid`), with a config file in
  the repository (`docker/egress/squid.conf`).
- ACL: `http_access deny` for destinations in `127.0.0.0/8`, `10.0.0.0/8`,
  `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `100.64.0.0/10`,
  `0.0.0.0/8`, `224.0.0.0/4`, `::1`, `fc00::/7`, `fe80::/10`; allow the rest.
  Squid checks the resolved address, so a public name that resolves to a
  private address (DNS rebinding) is refused too. `host.docker.internal`
  resolves to a private address and is refused.
- Allowed methods: `CONNECT` to port 443 and plain HTTP to port 80. Other
  ports are refused.
- No cache, no credentials, access log on stdout.
- The first plan task proves that the pinned image starts as a non-root
  user under `cap_drop: ALL` and `no-new-privileges`. If it needs a
  capability, the plan names the one capability and why, and asks the
  user before it adds it.
- The worker's environment: `HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`,
  `https_proxy` = `http://wocai-egress:3128`, `NO_PROXY` empty. The script
  executor's environment allowlist passes these four variables (and only
  these) to scripts. A script that ignores the proxy gets no route: it
  fails closed.

### Worker service (`backend/wocai/worker/`, per the architect)

| Module | Holds |
|---|---|
| `schema.py` | `RunRequest`, `ScriptResult`, `ScriptLimits` (moved from `runtime/executor.py` and `store/runstate.py`); pydantic only |
| `runner.py` | the moved spawn / capture / kill code; the Windows branches are deleted (the worker is Linux only) |
| `app.py` | a minimal ASGI app (not FastAPI): `GET /health`, `POST /run`; 8C adds three routes |
| `__main__.py` | unlinks a stale socket, binds it with `umask(0o177)` (mode 0600), serves with `uvicorn.Server(...).serve(sockets=[sock])` |
| `health.py` | the healthcheck probe (stdlib `socket`, `GET /health`) |

- **Import rule:** the worker imports only `wocai.worker.*` and pydantic.
  The app imports only `wocai.worker.schema`. A test imports
  `wocai.worker.app` in a subprocess and asserts that no `wocai.store`,
  `wocai.models` or `wocai.settings` module is loaded.
- **`POST /run`:** body `{script, cwd, args, limits, python}` with
  **absolute** paths. The worker checks both against its own
  `WOCAI_PROJECTS_ROOT` with `realpath(strict=True)` and `commonpath`,
  requires a regular file for `script` (refuses a FIFO, a symlink to
  `/proc` or to the socket), and runs the resolved path. `python` must be
  `sys.executable` (8B) or `/data/envs/<project>/bin/python` (8C);
  anything else is refused. Refusal: 400 with a code.
- **Cancel on disconnect** (the reliable pattern): read the whole body;
  start `script = create_task(runner.run(...))` and
  `disc = create_task(receive())`; `asyncio.wait(FIRST_COMPLETED)`; on
  `http.disconnect`, `script.cancel()` — the shielded cancel path then
  sends SIGKILL to the process group at once (final review: a user cancel
  needs no clean-up, and a SIGTERM grace let a script that ignores SIGTERM
  write after the run was recorded as cancelled). The timeout path keeps
  SIGTERM, then SIGKILL after 2 s. The same helper serves 8C's streaming
  routes.
- **Shutdown:** uvicorn's `--timeout-graceful-shutdown` cancels the handler
  tasks, which runs the same cancel path. A test proves it.
- The environment allowlist, `RLIMIT_AS`, the timeout and the output cap
  move unchanged (plus the four proxy variables above).
- The worker reads no setting file. Its compose `environment` holds no
  secret and no `WOCAI_CONFIG_ROOT`. `PYTHONNOUSERSITE=1` is set, so a
  file a script writes under `$HOME` cannot become an import path.

### App side

- `backend/wocai/runtime/worker_client.py`: `WorkerClient` with the same
  `run(*, script, cwd, args, limits) -> ScriptResult` interface as today's
  `ScriptExecutor`, so `runtime/tools.py`, the loop and the run manager do
  not change. The type is renamed everywhere; no alias.
- `httpx.AsyncClient(transport=AsyncHTTPTransport(uds=…))` with **its own
  deadline**: connect 2 s; read `limits.timeout_s + 2 (kill grace) + 5
  (drain) + 5 (margin)`. A response over a size cap (both output caps plus
  64 KiB) is refused. The result is parsed strictly (pydantic, no extra
  fields).
- Socket path from `WOCAI_WORKER_SOCKET` (in `wocai.settings`, default
  `/run/wocai/worker.sock`), so tests point it at a temporary socket.
- **Errors:** worker unreachable, a 5xx, a deadline, an oversized or
  malformed answer → `WorkerUnavailable`; a 400 refusal → `WorkerRefused`
  (logged at error level: it means the app's own path check has a defect).
  Both end the run with `ended_by = "infrastructure"` and the reason
  `script worker unavailable (<socket>)` or `script worker refused
  (<code>)`. `ended_by` gains the value `infrastructure`; every consumer
  (`run.json`, the report, the timeline, the API types) is updated.
- A crashing script, a timeout, a memory kill stay a **tool result**.

### Key redaction in tool results (security I-4)

- Every tool result (agents and the Assistant) and every `run.log` line
  passes through one function that replaces each configured key's exact
  text with `[redacted]` (built on `ConfigStore.contains_secret`'s key
  list). This catches a key that a human put into a project file and a
  tool reads, or a script prints.

### VS Code attaches to the worker

- `WOCAI_CONTAINER_NAME` in the **app's** environment becomes
  `wocai-worker` (the container the links attach to). The 8A link code
  does not change.
- `wocai-home` is mounted on the worker, not on the app.
- The user guide: `docker volume rm wocai-home` once at the 8B upgrade, so
  nothing that a pre-8B script could have written there follows the VS
  Code server into the new setup.

## Development and tests

- **Dockerfile:** `mkdir -p /run/wocai && chown wocai:wocai /run/wocai` in
  the `dev` and `runtime` stages (a new named volume takes the
  mount point's owner; with `cap_drop: ALL` uid 1000 cannot write a
  root-owned one).
- **Compose:** the worker overrides the image's HEALTHCHECK with
  `python -m wocai.worker.health` (short `start_period`); the app has
  `depends_on: {worker: {condition: service_healthy}}`.
- **Dev compose:** `worker-dev` (the `dev` image, `./backend` bind mount
  only — never the repository root, `python -m wocai.worker`), `egress-dev`,
  the same networks, its own socket volume. Tests run with
  `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest`
  (documented in CLAUDE.md).
- **pytest:** a session fixture starts `python -m wocai.worker` as a real
  subprocess on `<basetemp>/worker.sock` with `WOCAI_PROJECTS_ROOT=<basetemp>`,
  so every test's `tmp_path/projects` is inside it. The executor tests move
  to the worker and run over that socket; the fake-LLM integration tests
  (including the crashing script) go through `WorkerClient`. No test uses
  an in-process shortcut.
- **e2e:** `e2e_backend.py` spawns the same subprocess on
  `/tmp/e2e/worker.sock` and kills it on exit.
- **Automated tests** (new):
  - the worker refuses a path outside the root, a symlink escape, a
    symlink to `/proc`, a FIFO, a `python` that is not allowed;
  - an HTTP disconnect kills the process group; a graceful worker shutdown
    kills a running script;
  - a stalled worker ends by the app's deadline; an oversized or malformed
    answer is refused;
  - worker down → the run ends with `ended_by = "infrastructure"` and the
    reason names the socket;
  - the result shape equals today's executor's;
  - the import rule (subprocess test);
  - a configured key in a script's stdout and in a `read_file` result
    reaches the model as `[redacted]`, and `run.log` holds no key;
  - the executor passes the proxy variables and nothing else new.
- **Manual exit checks** (production compose):
  - `docker inspect wocai-worker` lists only the projects, socket and home
    mounts; in the worker, `ls /proc` shows no app uvicorn;
  - the worker's `/data/config` is an empty folder; `models.json` is not there;
  - from a script: `curl -H 'Host: localhost:8700'
    http://host.docker.internal:8700/api/config/models` fails (no route or
    proxy refusal); the same to `http://wocai:8700` and to a LAN address
    fails; `https://pypi.org/simple/` succeeds through the proxy;
  - a stop during a run kills the script in the worker;
  - an edit a script makes is seen by the app's watcher (one kernel, one
    volume);
  - "Open in VS Code" opens the file inside `wocai-worker`;
  - `docker compose down` completes in about 8 s (three containers stop in
    sequence; BUG-037).

## Known limits (recorded in SPEC §11)

- A script can read every project in the volume, not only its own.
- A script can reach public internet addresses through the proxy (needed
  for 8C and for downloads). Data a script reads can leave that way; keys
  cannot, because the worker never sees one.
- A script runs as uid 1000 in the worker and can reach the worker's own
  socket (it can start another script there with limits it chooses). This
  is the same class as SPEC §16's sandbox work and gives no access to a
  key.
- The API has no authentication until TASK-072; with the proxy, no
  container but the user's browser can reach it.

## Spec deltas (CR-009, items B1–B8)

- **B1** §9 table: "Script executor" becomes "Script worker: a separate
  container reached over a Unix socket" plus a row for the egress proxy;
  the data-flow line names them.
- **B2** §9 opening: "one app process, one script worker, one egress
  proxy".
- **B3** §10 Production: three containers, the networks, the volume table;
  `WOCAI_CONTAINER_NAME` names the worker.
- **B4** §11 Secrets and Script rails: the keys are absent from the
  worker; the worker's only exit is the proxy; tool results are redacted;
  the known limits above.
- **B5** §16: authentication (TASK-072) also protects the API; per-script
  isolation stays future work.
- **B6** §4 and §10: "Open in VS Code" attaches to the worker.
- **B7** §5 / §12: `ended_by = "infrastructure"` for a worker failure.
- **B8** §6 / §5: the redaction of tool results.

Also: `rules.md` ("the project store and the script executor are the only
components that touch disk" — the worker is the script executor, moved),
`.claude/CLAUDE.md` ("one process serves…"), `.docs/architecture.md`, the
user guide (three containers, the `wocai-home` step, VS Code attaches to
`wocai-worker`).

## Out of scope

- Per-script isolation (a container or namespace per script) — §16.
- Package installs — 8C (`worker-net` must stay reachable to the proxy;
  never remove the proxy route when "hardening").
- Authentication — TASK-072.
- Subagents.
