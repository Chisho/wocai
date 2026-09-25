# Phase 8A — Container workspace and VS Code link: design spec

Written 2026-09-25 from a brainstorm with the user and a probe on the user's
machine (Windows 11, Docker Desktop, VS Code 1.139, Dev Containers 0.469).
Status: **approved design**, not yet planned. Spec deltas: CR-009 (items
A1–A6). Phase 8 has four items with separate spec → plan → build cycles:
8A (this file), 8B worker container, 8C project environment, 8D token
economy. 8A depends on no other item.

## Goal

The projects live **inside Docker** (a named volume), not in a host folder.
"Open in VS Code" opens the file **inside the running container** through
the Dev Containers extension. There is one mode only: no host-path mode, no
user setting.

## Decisions (user rulings, 2026-09-25)

| Decision | Ruling |
|---|---|
| Storage in production | Named volume only. A host-folder choice returns with the remote-host work (§16). |
| Link mode | Container only. `vscode://file/…` and `host_projects_path` are removed everywhere. |
| Remote Docker host (TrueNAS and similar) | Later. The design must not block it. |
| Prerequisites for the user | Accepted. They go in `Wocai/USER-GUIDE.md`. |

## Probe results (2026-09-25)

- A named volume takes the owner of the image folder (`wocai`, uid 1000).
  The app creates projects in it with no change.
- In a named volume the watcher uses **native events**
  (`file watcher: native events`). Two saves from VS Code gave two
  `disk_edit` history entries, both reversible.
- Dev Containers attaches as uid 1000 under `cap_drop: ALL` and
  `no-new-privileges`. It installs the VS Code server in
  `/home/wocai/.vscode-server` (628 MB).
- The link below, opened by the OS protocol handler, opens the file in the
  container, after a confirmation dialog in VS Code.
- Test trap: a shell that runs inside the VS Code extension host has
  `ELECTRON_RUN_AS_NODE=1`. `Code.exe --open-url` then fails with exit code
  9 and does nothing. A browser click does not have this variable. A manual
  check must clear it.

## The link

```
vscode://vscode-remote/attached-container+<hex(container name)><container path>[:1]
```

- `<hex(container name)>`: the container name in UTF-8, as lowercase hex
  (`wocai` → `776f636169`).
- `<container path>`: the absolute path in the container, for example
  `/data/projects/demo/agents/extractor/soul.md`. Each path segment is
  percent-encoded (space, `#`, `?`, `%`).
- `:1` is added for a **file**. With no line suffix, VS Code opens the path
  as a **folder** (VS Code `getWindowOpenableFromProtocolUrl`: a path that
  ends with `:<digits>` is a file, any other path is a folder). A folder
  link has no suffix.
- If a window already has that folder open, VS Code only focuses it.

## Components

### Compose (production, `docker-compose.yml`)

- `container_name: wocai` and the environment variable
  `WOCAI_CONTAINER_NAME: wocai`. The two values must be equal; a comment
  says so.
- Volumes:
  - `wocai-projects:/data/projects` (named volume)
  - `./config:/data/config` (bind mount; the user puts a key file there
    from the host)
  - `wocai-home:/home/wocai` (named volume; keeps the VS Code server when
    the container is made again)
- `WOCAI_WATCH_FORCE_POLLING` is removed. The watcher uses native events.
- Everything else stays: ports, hardening, `init`, restart policy.

### Compose (development, `docker-compose.dev.yml`)

- The bind mounts stay (source code and `./projects`), so the tests and the
  e2e runner do not change.
- `container_name: wocai-dev` and `WOCAI_CONTAINER_NAME: wocai-dev`, so the
  link works in development too.
- The polling variable stays in the dev file (a Windows bind mount).

### Backend

- `wocai.settings`: `container_name` from `WOCAI_CONTAINER_NAME`. If the
  variable is not set, the value is `null`.
- The app info API returns `container_name` and `projects_root`
  (`/data/projects`). Regenerate `backend/openapi.json` and
  `frontend/src/api/generated.ts`.
- `host_projects_path` is removed from `AppSettings`
  (`backend/wocai/store/config.py`), from the settings API and from every
  test. No migration code: `AppSettings` is a pydantic model with the
  default `extra="ignore"`, so an old key in `app.json` is dropped on read
  with no error, and the next save does not write it.

### Frontend

- `frontend/src/vscode.ts` is the only place that makes a link:
  `vscodeUrl(target, projectId, relPath?, kind)`, where `target` is
  `{ containerName, projectsRoot }` and `kind` is `"file" | "folder"`.
  Taking one target object lets a later remote-host field join it with no
  change to the callers. No such field is added now.
- `OpenInVsCode` is always enabled when `container_name` is set. When it is
  `null` (the app runs outside Docker, for example in a unit test), the
  button is shown disabled, with the hint "Open in VS Code needs the app to
  run in Docker".
- The inline host-path dialog, the setup screen's host-path step and the
  Settings field are removed.

### Documentation

- New: `Wocai/USER-GUIDE.md`, the user documentation. First content:
  - Prerequisites: VS Code, the Dev Containers extension
    (`ms-vscode-remote.remote-containers`), Docker on the same machine as
    the browser.
  - The first-link confirmation dialog, and the VS Code setting that turns
    it off (`security.promptForRemoteFileProtocolHandling`).
  - Where the projects are (the `wocai-projects` volume) and how to see
    them: "Open in VS Code", or Docker Desktop's volume browser.
  - Backup and move: `docker cp wocai:/data/projects/<name> .` and a volume
    export (`docker run --rm -v wocai-projects:/v -v "$PWD":/b alpine tar
    …`).
  - How to move an existing `./projects` folder into the volume (commands
    only).
  - The first run and the model setup (moved from CLAUDE.md "How to Run"
    where it is user-facing).
- `.claude/CLAUDE.md` "How to Run": the volume, the removed polling line,
  a pointer to the user guide. Context Files list: add the user guide.
- `.docs/architecture.md`: the `vscode.ts` line, the settings contract.
- `.claude/rules/rules.md` "No Hardcoded User Paths": the sentence about
  the host projects path changes to "the container name, used only to
  render `vscode://vscode-remote/attached-container+…` links".
- `.claude/agents/frontend-developer.md`: the "Open in VS Code" line.

## Spec deltas (CR-009, items A1–A6)

- **A1** §3: "the mounted `projects/` volume" stays true; add that
  production uses a named volume.
- **A2** §4 "Open in VS Code" (lines 302–313): replace the host projects
  path text with the container link, the `:1` rule, the disabled state
  outside Docker.
- **A3** §10 Production: a named volume for projects, a volume for the
  home folder, no polling; the development text keeps the bind mounts.
- **A4** §10 "Accessing project files from the host": replace with
  "through the container" (Open in VS Code, `docker cp`, the volume
  browser); a host folder returns with the remote-host work.
- **A5** §14 step 2: remove "optionally set the host projects path".
- **A6** §16: add "Remote Docker host: a host-folder volume option, the
  Docker host in the VS Code link (Dev Containers over SSH, not yet
  probed), authentication and HTTPS".

## Error handling

- `container_name` null: button disabled with the hint (above).
- The container name in compose and in the variable differ: the link opens
  nothing. The user guide names this in "When the button does nothing".
- VS Code not installed or the extension missing: the browser shows its own
  "no application" message. The user guide lists the prerequisites.

## Tests

- `vscode.test.ts`: the hex name; `:1` only for files; no suffix for
  folders; percent-encoding of space, `#`, `?`, `%` in a segment; a Unicode
  project name; the project root link.
- `OpenInVsCode` component test: enabled with a name, disabled with the
  hint when `null`.
- Backend: the app info API returns `container_name` from the variable and
  `null` without it; the settings API no longer has `host_projects_path`.
- `npm run e2e` still passes (the dev compose keeps its bind mounts).
- Manual (exit record): production compose up; a click in the browser on
  "Open in VS Code" of a file opens that file in the container; a save from
  VS Code is a history entry; `docker compose down` and `up` again keeps
  the projects and the VS Code server.

## Out of scope

- Remote Docker host, host-folder storage, authentication, HTTPS (§16).
- Any change to how the Assistant or agents read files.
