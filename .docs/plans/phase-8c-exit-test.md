# Phase 8C — Project environment, script runs, Assistant script tools: exit record

Run 2026-09-27 on the user's machine (Windows 11, Docker Desktop). The
checks in the browser used the Chrome DevTools MCP, with the user's
approval. Plan:
[`phase-8c-project-environment.md`](phase-8c-project-environment.md) (rulings
R1–R11); design:
[`phase-8c-project-environment-design.md`](phase-8c-project-environment-design.md).
Branch `phase-8c`, commits `b7c054e` to the housekeeping commit. Built task
by task, with a code review after each task, security reviews of Tasks 2
and 6, one final whole-branch review and one fix wave.

## Automated suites

| Suite | Command | Result |
|---|---|---|
| Backend | `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q` | 1238 passed, 1 skipped |
| Frontend unit | `cd frontend && npm test` | 533 passed (50 files) |
| Frontend lint | `npm run lint` | clean |
| Frontend build | `npm run build` | built (the known chunk-size warning) |
| Browser | `npm run e2e` | 3 passed |
| Compose | `docker compose [-f docker-compose.dev.yml] config -q` | both valid |

No test uses the network: uv runs offline against local wheels built in
the test session.

## Old projects (R1)

With the user's approval, before the upgrade: `exit-8a` and `exit-8b` were
deleted through the API (204 each), and the one `run.json` of `test`
(`agents/zip-unpacker/runs/20260924-001943`) got `"kind": "agent"`.

## Production upgrade

The user ran `docker compose up -d --build`. Result:

- `wocai` and `wocai-worker` are healthy, and `wocai-egress` is up.
- `/data/envs` is mounted on the worker only. The app has `/data/projects`, `/data/config` and `/run/wocai`.
- `import pandas` in the app gives `ModuleNotFoundError`.
- The worker has `uv 0.12.19`.
- The startup log says `file watcher: native events`.
- The project `test` reads `missing`, as expected for a project from before 8C.

## Manual checks

| # | What | Result |
|---|---|---|
| 1 | A new project starts its first Sync from PyPI through the proxy (R2) | **pass**: `exit-8c` was `ready` in about 10 s. `requirements.txt` has the header and 8 pins. The log names every step, and the proxy log shows the PyPI requests. |
| 2 | Copy mode: an edit in one venv does not reach another | **pass**: `pypdf/__init__.py` of `exit-8c` and of `test` have different inodes and a link count of 1. A line added to one did not appear in the other. The line was removed after the check. |
| 3 | A change to `requirements.in` refuses a run until a Sync | **pass**: after `tqdm` was added the state was `stale`, and a script run got 409 `environment_not_ready` ("press Sync"). The Sync then added `tqdm==4.70.1` and kept the numpy and pandas pins. |
| 4 | Script run | **pass**: `hello.py one` printed `numpy 2.5.3 from /data/envs/venvs/exit-8c`. The run folder holds `stdout.txt`, `stderr.txt` and the `## Script` section. `made` is `["made.txt"]`. |
| 5 | The Assistant, live model (z.ai `glm-5.3-flash`, 26,355 tokens) | **pass**: the Assistant wrote `check_requests.py`, added `requests`, called `sync_environment` (`requests==2.34.2` and 4 dependencies; the other pins stayed), called `run_script` and reported `2.34.2`. The Environment panel showed READY, the live log, and three logs with Open, Delete and VS Code. "Undo this turn" reverted `requirements.in`, `requirements.txt` and the script in one step. The sync log stays (it is a record), and the state was then `not_built`, which is correct. |
| 6 | The worker's process limit during an Update next to a 100-thread script | **pass**: the worker had 118 of 256 tasks. The Update of `test` ended ok, the script ended with exit code 0, and the log has no resource error. |
| 7 | Deleting a project removes its venv (R9) | **pass**: after `DELETE /api/projects/exit-8c`, `/data/envs/venvs` holds only `test`. |

Disk use: one venv with the default list is **121 MB**, and the uv cache was
124 MB after the first project. The user guide now gives the measured figure.

## Discrepancies

None was found in the exit checks. The reviews found defects, which were
fixed before the exit check. The ones that changed the design are
recorded in CR-009 (C13, C15, C17, C18) and in the plan's rulings:

- uv links in copy mode, not hardlink.
- Venv folder names are flat.
- A Sync keeps the existing pins, and an Update moves every pin and rebuilds the venv.
- Size caps and named refusal codes.
- A configured key in a script's path or arguments is refused.
- `made` has a cap.
- An install that a run start begins never runs under a live run, and it writes only its log.
- Undo, Redo and "Undo this turn" are refused during a sync only when they touch `environment/` or the syncing turn.
- The client applied the 16 KiB line cap to the result frame too, so every Sync of a pins file over about 16 KiB failed. This was found and fixed in the final fix wave.

## Parked minor findings (for later)

- A configured key that a 16 KiB log-line cut splits is not redacted.
- One refusal text says "pins changed" when the venv is gone for another reason.
- Compiled pins are not held to the 256 KiB read cap.
- A narrow window remains in which a Sync pressed during a rename, delete or undo is not refused. In the worst case this leaves an orphan venv.
- Environment events carry the author `environment-install` also for a user's Sync.
- The inspector does not debounce `GET /environment` calls.

Each one has a line in the SDD ledger with its ruling.
