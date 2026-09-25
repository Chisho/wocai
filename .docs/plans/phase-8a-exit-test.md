# Phase 8A — Container workspace and VS Code link: exit record

Run 2026-09-25 and 2026-09-26 on the user's machine (Windows 11, Docker
Desktop, VS Code with Dev Containers). Plan:
[`phase-8a-container-workspace.md`](phase-8a-container-workspace.md);
design: [`phase-8a-container-workspace-design.md`](phase-8a-container-workspace-design.md).
Branch `phase-8a`, commits `a1f6c21` to the housekeeping commit.

## Automated suites

| Suite | Command | Result |
|---|---|---|
| Backend | `docker compose -f docker-compose.dev.yml run --rm backend pytest -q` | 949 passed, 1 skipped |
| Frontend unit | `cd frontend && npm test` | 482 passed (44 files) |
| Frontend lint | `npm run lint` | clean |
| Frontend build | `npm run build` | built |
| Browser | `npm run e2e` | 3 passed (after the minor fixes) |
| Compose | `docker compose [-f docker-compose.dev.yml] config -q` | both valid |

## Production container

- `docker compose down`, `build`, `up -d`: the container `wocai` is
  healthy.
- Startup log: `file watcher: native events` (no polling).
- `GET /api/runtime` → `{"container_name":"wocai","projects_root":"/data/projects"}`.
- The project `test` was moved from `./projects` into the volume with the
  user guide's command. All 909 files are the same as the source.

## Manual check

| Step | What | Result |
|---|---|---|
| 1 | "VS Code" on the file `files/a b#1.md` (a space and a `#` in the name) opens that file inside `wocai` | **pass** (user) |
| 2 | "Open project in VS Code" opens the folder `/data/projects/exit-8a` | **pass** (user) |
| 3 | A save in VS Code gives a "changed on disk" history entry | **pass** (user; the edit "seems to work!" is in the file) |
| 4 | `docker compose down` then `up -d`: projects and the VS Code server stay | **pass**: both projects listed, the edit still in the file, `/home/wocai/.vscode-server` 628 MB before and after |

## Discrepancies

- **BUG-036** (fixed 2026-09-26): a project copied into the running app's
  volume made the watcher's change notice fail on the missing
  `canvas.json`. `read_canvas` now raises the named `PathError`, so the
  notice handles it. The user guide also stops the app before a copy.
- The user guide's first migration command used `cp -a`, which fails as
  uid 1000. Fixed to `cp -R` and tested on a scratch volume.

## Final review

code-reviewer, whole branch: no Critical finding; three Important findings
(stale docs, a stale comment, the missing `down -v` warning) and two
guide corrections, all fixed in `8daadfe`. The three minors were fixed on
2026-09-26 at the user's request: a failed runtime reload keeps the last
runtime (test in `appStore.test.ts`); the e2e backend names `wocai-e2e`
(checked by a third e2e test); the guide says to use PowerShell or a POSIX
shell for `${PWD}`. Recorded for 8B:
`wocai-home` lets a file a script writes under `$HOME` survive a rebuild
until scripts move to the worker.
