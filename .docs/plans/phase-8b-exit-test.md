# Phase 8B — Worker container and egress proxy: exit record

Run 2026-09-26 on the user's machine (Windows 11, Docker Desktop, VS Code
with Dev Containers). Plan:
[`phase-8b-worker-container.md`](phase-8b-worker-container.md);
design: [`phase-8b-worker-container-design.md`](phase-8b-worker-container-design.md).
Branch `phase-8b`, commits `23e315e` to the housekeeping commit.

## Automated suites

| Suite | Command | Result |
|---|---|---|
| Backend | `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q` | 1011 passed, 1 skipped |
| Frontend unit | `cd frontend && npm test` | 482 passed (44 files) |
| Frontend lint | `npm run lint` | clean |
| Frontend build | `npm run build` | built (the known chunk-size warning) |
| Browser | `npm run e2e` | 3 passed |
| Compose | `docker compose [-f docker-compose.dev.yml] config -q` | both valid |

## Production upgrade

The user ran `docker compose down`, `docker volume rm wocai-home` and
`docker compose up -d --build`. Result: `wocai` and `wocai-worker`
healthy, `wocai-egress` up; `wocai-home` new (created 15:03 UTC); startup
log `file watcher: native events`.

## Isolation checks

| Check | Result |
|---|---|
| Worker mounts | `/home/wocai /data/projects /run/wocai` only — **pass** |
| `/data/config` in the worker | an empty folder, no `models.json` — **pass** (the design says an empty folder since final fix A8; the plan's Task 7 text "does not exist" is older) |
| App processes in the worker | none: `docker-init` and `python -m wocai.worker` only — **pass** (the plan's `grep -c` counts 2: the `sh -c` and `grep` command lines match themselves) |
| `https://pypi.org/simple/` | 200 — **pass** |
| `host.docker.internal:8700`, `wocai:8700`, `192.168.1.1` | 403 from the proxy — **pass**; repeated after the BUG-037 fix, same result |

## Manual check

Checks 2, 3 and 5 were run by Claude through the Chrome DevTools MCP and
the shell, with the user's approval to spend tokens on the configured model
(z.ai / `glm-5.3-flash`). Project `exit-8b`; the Assistant built the agent
`scripter` (stages `10-hello`, `20-sleep`); run `20260926-150854`.

| Step | What | Result |
|---|---|---|
| 1 | http://localhost:8700 lists the projects | **pass** (user) |
| 2 | A stage runs a script that prints a line and writes a file | **pass**: `run_script` on `workspace/hello.py`, exit code 0, stdout `hello from the worker` in `run.log` and the report; `hello.py` and `hello.txt` shown as stage outputs. A file written from inside the worker to `files/from-worker.txt` appeared in the unplaced tray within seconds, with a "changed on disk" history entry |
| 3 | Cancel during a script that sleeps 60 s | **pass**: `sleep.py` seen running in the worker; after Cancel the run is `cancelled` ("Cancelled by the user"), and the worker's process list holds no script |
| 4 | "Open in VS Code" opens inside `wocai-worker` | **pass** (user, from the user's own Chrome, at file and project level); the server installed in `/home/wocai/.vscode-server`. From the DevTools MCP's Chrome the link did nothing: that Chrome inherits `ELECTRON_RUN_AS_NODE=1` from the VS Code extension host, so `Code.exe --open-url` exits 9 — the test trap in the 8A design, not an app defect |
| 5 | `docker compose down` in about 4 s | **fail, fixed** (BUG-037): 12.2 s; `wocai-egress` was killed at 10 s (exit 137). After the fix: about 7.5 s, every container exits cleanly (app 3.8 s, worker 0.6 s, proxy 3.0 s, stopped one after the other) |

## Discrepancies

- **BUG-037** (fixed 2026-09-26): squid waits `shutdown_lifetime` (30 s by
  default) on SIGTERM, so Docker killed `wocai-egress` at 10 s and `down`
  took 12 s. `docker/egress/squid.conf` sets `shutdown_lifetime 1 seconds`;
  the proxy exits 0 in 3 s. The expected `down` time is now "about 8 s"
  (three containers stop in sequence); `.claude/CLAUDE.md` and the design
  say so.
- The plan's Task 7 isolation text ("`/data/config` does not exist", "`0`
  app processes" by `grep -c`) is older than final fix A8 and counts the
  check's own processes; the results above read the full output.
