# Phase 8A — Container Workspace and VS Code Link: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The projects live in a named Docker volume, and "Open in VS Code" opens the file inside the running container, with no user setting.

**Architecture:** The backend reads the container name from `WOCAI_CONTAINER_NAME` and returns it with the projects root on a new `GET /api/runtime` route. The frontend keeps it in the app store, and one function in `frontend/src/vscode.ts` builds a `vscode://vscode-remote/attached-container+<hex>/…` link from it. The host-path setting, its dialog and its form fields are removed everywhere. Compose moves the projects to a named volume and adds a volume for the VS Code server.

**Tech Stack:** Python 3.12, FastAPI, pydantic, pytest + httpx; React + TypeScript, Zustand, Vitest + Testing Library; Docker Compose.

**Spec:** [`.docs/plans/phase-8a-container-workspace-design.md`](phase-8a-container-workspace-design.md)

## Global Constraints

- Language of every doc and comment you write: ASD-STE100 (`.claude/CLAUDE.md`).
- No backward compatibility, no fallback path, no dead code (`.claude/rules/rules.md`). `host_projects_path` is removed from every file, not deprecated.
- Link form, exact: `vscode://vscode-remote/attached-container+<hex(container name)><container path>` plus `:1` for a file, nothing for a folder.
- `<hex(container name)>`: the UTF-8 bytes of the name as lowercase hex (`wocai` → `776f636169`).
- Each path segment is percent-encoded with `encodeURIComponent`; `.`, `..` and empty segments are dropped.
- Production: `container_name: wocai` and `WOCAI_CONTAINER_NAME: wocai`. Development: `wocai-dev` for both.
- Volumes have fixed names (`name:`), so no compose project prefix is added: `wocai-projects`, `wocai-home`.
- Tests: backend `docker compose -f docker-compose.dev.yml run --rm backend pytest`; frontend `cd frontend && npm test`. Integration tests spend no tokens.
- Commits: the user decides at execution time whether each task commits. If commits are off, skip the commit steps.

## Review Focus

1. **A file or folder name with a space, `#`, `?`, `%` or non-ASCII letters** — the link must open exactly that file. Pinned by the encoding tests in Task 2.
2. **The app runs outside Docker** (no `WOCAI_CONTAINER_NAME`) — every button shows disabled with a hint; no broken link. Pinned in Task 1 (API returns `null`) and Task 3 (component).
3. **`WOCAI_CONTAINER_NAME` set to an empty or blank value** — the same as unset. Pinned in Task 1.
4. **An `app.json` written before this change still holds `host_projects_path`** — the app reads it with no error and the next save drops the key. Pinned in Task 1.
5. **`GET /api/runtime` fails while settings and models load** — the rest of the app still loads; only the buttons are disabled. Pinned in Task 3 (`appStore.test.ts`).

---

## File Structure

| File | Change | Responsibility |
|---|---|---|
| `backend/wocai/settings.py` | modify | `container_name` from the environment |
| `backend/wocai/api/deps.py` | modify | `get_settings` dependency |
| `backend/wocai/api/runtime.py` | create | `GET /api/runtime` → `RuntimeView` |
| `backend/wocai/api/__init__.py` | modify | include the runtime router |
| `backend/wocai/store/config.py` | modify | drop `host_projects_path` |
| `backend/tests/test_runtime_api.py` | create | runtime route tests |
| `backend/tests/test_config_api.py` | modify | old key is dropped |
| `backend/openapi.json`, `frontend/src/api/generated.ts` | regenerate | API types |
| `frontend/src/vscode.ts` | rewrite | `vscodeUrl`, `VscodeTarget`, `PathKind` |
| `frontend/src/vscode.test.ts` | rewrite | link tests |
| `frontend/src/api/runTypes.ts`, `frontend/src/api/client.ts` | modify | `RuntimeView`, `getRuntime` |
| `frontend/src/store/appStore.ts` (+ test) | modify | load and hold `runtime` |
| `frontend/src/vscode/OpenInVsCode.tsx` (+ test) | rewrite | the link or the disabled state |
| `frontend/src/store/hostPathDialogStore.ts` | delete | no dialog any more |
| `frontend/src/inspector/displayPath.ts` | modify | `vscodeKindFor(type)` |
| callers: `App.tsx`, `RunLinks.tsx`, `Inspector.tsx`, `FileWindow.tsx`, `canvas/nodes/AgentNode.tsx` | modify | pass `kind` |
| `frontend/src/settings/Settings.tsx`, `frontend/src/setup/Setup.tsx` | modify | remove the host-path field |
| test fixtures: `App.test.tsx`, `AssistantPanel.test.tsx`, `setup/setup.test.ts`, `store/appStore.test.ts` | modify | remove `host_projects_path` |
| `frontend/src/app.css` | modify | remove the dialog rules |
| `docker-compose.yml`, `docker-compose.dev.yml` | modify | volumes, names |
| `Wocai/USER-GUIDE.md` | create | user documentation |
| `Wocai/SPEC.md`, `.claude/CLAUDE.md`, `.claude/rules/rules.md`, `.claude/agents/frontend-developer.md`, `.docs/architecture.md`, `.docs/todo.md`, `.docs/todo_done.md` | modify | docs |
| `.docs/plans/phase-8a-exit-test.md` | create | exit record |

---

### Task 1: Backend — runtime route, no host path

**Files:**
- Modify: `backend/wocai/settings.py`
- Modify: `backend/wocai/api/deps.py`
- Create: `backend/wocai/api/runtime.py`
- Modify: `backend/wocai/api/__init__.py`
- Modify: `backend/wocai/store/config.py:106-110`
- Create: `backend/tests/test_runtime_api.py`
- Modify: `backend/tests/test_config_api.py`
- Regenerate: `backend/openapi.json`, `frontend/src/api/generated.ts`

**Interfaces:**
- Consumes: nothing new.
- Produces: `Settings.container_name: str | None`; `GET /api/runtime` → `{"container_name": str | null, "projects_root": str}` (schema name `RuntimeView`); `AppSettings` without `host_projects_path`; `components['schemas']['RuntimeView']` in `generated.ts`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_runtime_api.py`:

```python
"""GET /api/runtime (Phase 8A): what the frontend needs to build an "Open in
VS Code" link into the container — the container name and the projects root
as the container sees it."""

from pathlib import Path

import httpx
import pytest

from wocai.main import create_app


@pytest.fixture
def roots(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    return tmp_path


async def _runtime() -> dict:
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/runtime")
    assert response.status_code == 200
    return response.json()


async def test_the_container_name_comes_from_the_environment(roots, monkeypatch):
    monkeypatch.setenv("WOCAI_CONTAINER_NAME", "wocai")
    body = await _runtime()
    assert body == {"container_name": "wocai", "projects_root": (roots / "projects").as_posix()}


async def test_no_variable_means_no_container(roots, monkeypatch):
    monkeypatch.delenv("WOCAI_CONTAINER_NAME", raising=False)
    assert (await _runtime())["container_name"] is None


@pytest.mark.parametrize("blank", ["", "   "])
async def test_a_blank_variable_counts_as_unset(roots, monkeypatch, blank):
    monkeypatch.setenv("WOCAI_CONTAINER_NAME", blank)
    assert (await _runtime())["container_name"] is None


async def test_the_name_is_trimmed(roots, monkeypatch):
    monkeypatch.setenv("WOCAI_CONTAINER_NAME", "  wocai-dev ")
    assert (await _runtime())["container_name"] == "wocai-dev"
```

Append to `backend/tests/test_config_api.py` (add `import json` at the top of the file):

```python
async def test_app_settings_have_no_host_projects_path(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
    assert "host_projects_path" not in current


async def test_an_old_host_projects_path_key_is_read_without_error_and_dropped_on_save(app_and_mock):
    http, _, tmp_path = app_and_mock
    app_file = tmp_path / "config" / "app.json"
    async with http:
        current = (await http.get("/api/config/app")).json()
        app_file.write_text(json.dumps({**current, "host_projects_path": "D:/old"}), encoding="utf-8")
        read = await http.get("/api/config/app")
        assert read.status_code == 200
        assert "host_projects_path" not in read.json()
        saved = await http.put("/api/config/app", json=read.json())
    assert saved.status_code == 200
    assert "host_projects_path" not in json.loads(app_file.read_text(encoding="utf-8"))
```

- [ ] **Step 2: Run the tests to make sure they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_runtime_api.py tests/test_config_api.py -k "runtime or container or blank or trimmed or host_projects_path" -v`
Expected: the runtime tests FAIL with 404; `test_app_settings_have_no_host_projects_path` FAILS (the key is present).

- [ ] **Step 3: Add `container_name` to the settings**

In `backend/wocai/settings.py`, add the field after `allowed_hosts` in `Settings`:

```python
    container_name: str | None
    """The name of the Docker container the app runs in (Phase 8A), from
    `WOCAI_CONTAINER_NAME`. The frontend builds "Open in VS Code" links into
    that container with it. None outside Docker: the buttons are disabled."""
```

and in `load_settings()`, after `allowed_hosts=…`:

```python
        container_name=os.environ.get("WOCAI_CONTAINER_NAME", "").strip() or None,
```

- [ ] **Step 4: Add the dependency and the route**

In `backend/wocai/api/deps.py`, add the import `from wocai.settings import Settings` and:

```python
def get_settings(request: Request) -> Settings:
    return request.app.state.settings
```

Create `backend/wocai/api/runtime.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from wocai.api.deps import get_settings
from wocai.settings import Settings

router = APIRouter()


class RuntimeView(BaseModel):
    """What the frontend needs for "Open in VS Code" (Phase 8A, SPEC §4):
    the container to attach to, and the projects root as the container sees
    it. `container_name` is None when the app does not run in Docker."""

    container_name: str | None
    projects_root: str


@router.get("/runtime")
async def runtime(settings: Settings = Depends(get_settings)) -> RuntimeView:
    return RuntimeView(
        container_name=settings.container_name,
        projects_root=settings.projects_root.as_posix(),
    )
```

In `backend/wocai/api/__init__.py`, add `runtime` to the import list and `router.include_router(runtime.router)` after `history.router`.

- [ ] **Step 5: Remove `host_projects_path`**

In `backend/wocai/store/config.py`, delete the line `    host_projects_path: str | None = None` from `class AppSettings` (line 109) and any docstring sentence in that class that names it.

Run: `grep -rn "host_projects_path" backend/wocai` — Expected: no output.

- [ ] **Step 6: Run the tests to make sure they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_runtime_api.py tests/test_config_api.py -v`
Expected: all PASS.

- [ ] **Step 7: Regenerate the API types**

Run:
```bash
docker compose -f docker-compose.dev.yml run --rm backend python -m wocai.api.schema > backend/openapi.json
cd frontend && npm run gen:api
```
Expected: `backend/openapi.json` has `RuntimeView` and `/api/runtime`, and no `host_projects_path`; the same for `frontend/src/api/generated.ts`.

- [ ] **Step 8: Run the whole backend suite**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest`
Expected: all PASS (including `test_openapi_dump.py`).

- [ ] **Step 9: Commit**

```bash
git add backend/wocai/settings.py backend/wocai/api/deps.py backend/wocai/api/runtime.py backend/wocai/api/__init__.py backend/wocai/store/config.py backend/tests/test_runtime_api.py backend/tests/test_config_api.py backend/openapi.json frontend/src/api/generated.ts
git commit -m "8A: GET /api/runtime with the container name; drop host_projects_path"
```

---

### Task 2: Frontend — the link function

**Files:**
- Rewrite: `frontend/src/vscode.ts`
- Rewrite: `frontend/src/vscode.test.ts`

**Interfaces:**
- Consumes: nothing from Task 1 (pure function).
- Produces:
  ```ts
  export interface VscodeTarget { containerName: string; projectsRoot: string }
  export type PathKind = 'file' | 'folder'
  export function vscodeUrl(target: VscodeTarget, projectId: string, relpath: string, kind: PathKind): string
  ```
  `hasHostPath`, `hostPathProblem`, `vscodeFileUrl` and `openVscodeLink` no longer exist.

- [ ] **Step 1: Write the failing tests**

Replace `frontend/src/vscode.test.ts` with:

```ts
import { describe, expect, it } from 'vitest'

import { vscodeUrl, type VscodeTarget } from './vscode'

const target: VscodeTarget = { containerName: 'wocai', projectsRoot: '/data/projects' }
const PREFIX = 'vscode://vscode-remote/attached-container+776f636169'

describe('vscodeUrl', () => {
  it('encodes the container name as lowercase UTF-8 hex', () => {
    expect(vscodeUrl({ ...target, containerName: 'wocai-probe' }, 'demo', '', 'folder')).toBe(
      'vscode://vscode-remote/attached-container+776f6361692d70726f6265/data/projects/demo',
    )
  })

  it('adds :1 to a file, so VS Code opens it as a file', () => {
    expect(vscodeUrl(target, 'demo', 'agents/extractor/soul.md', 'file')).toBe(
      `${PREFIX}/data/projects/demo/agents/extractor/soul.md:1`,
    )
  })

  it('adds nothing to a folder, so VS Code opens it as a folder', () => {
    expect(vscodeUrl(target, 'demo', 'agents/extractor', 'folder')).toBe(`${PREFIX}/data/projects/demo/agents/extractor`)
  })

  it('links the project root when there is no relpath', () => {
    expect(vscodeUrl(target, 'demo', '', 'folder')).toBe(`${PREFIX}/data/projects/demo`)
  })

  it('percent-encodes space, #, ? and % in a segment', () => {
    expect(vscodeUrl(target, 'demo', 'files/a b#1?x%2.csv', 'file')).toBe(
      `${PREFIX}/data/projects/demo/files/a%20b%231%3Fx%252.csv:1`,
    )
  })

  it('encodes a non-ASCII project name and file name', () => {
    expect(vscodeUrl(target, 'Café', 'files/naïve.md', 'file')).toBe(
      `${PREFIX}/data/projects/Caf%C3%A9/files/na%C3%AFve.md:1`,
    )
  })

  it('drops ., .. and empty segments from every part', () => {
    expect(vscodeUrl({ ...target, projectsRoot: '/data//projects/' }, 'demo', '../a/./b//c.md', 'file')).toBe(
      `${PREFIX}/data/projects/demo/a/b/c.md:1`,
    )
  })

  it('hex-encodes a non-ASCII container name as UTF-8 bytes', () => {
    expect(vscodeUrl({ ...target, containerName: 'é' }, 'demo', '', 'folder')).toBe(
      'vscode://vscode-remote/attached-container+c3a9/data/projects/demo',
    )
  })
})
```

- [ ] **Step 2: Run the tests to make sure they fail**

Run: `cd frontend && npx vitest run src/vscode.test.ts`
Expected: FAIL — `vscodeUrl` is not exported.

- [ ] **Step 3: Write the implementation**

Replace `frontend/src/vscode.ts` with:

```ts
/** Splits a path on `/` and drops empty, `.` and `..` segments — never
 *  resolves against a parent, just refuses to carry one into the link. */
function segments(path: string): string[] {
  return path.split('/').filter((segment) => segment !== '' && segment !== '.' && segment !== '..')
}

/** The UTF-8 bytes of `value` as lowercase hex: the form the Dev Containers
 *  extension reads after `attached-container+`. */
function hex(value: string): string {
  return Array.from(new TextEncoder().encode(value), (byte) => byte.toString(16).padStart(2, '0')).join('')
}

/** Where the app runs: the container to attach to, and the projects root as
 *  the container sees it (`GET /api/runtime`). One object, so a later field
 *  (a remote Docker host) joins it with no change to the callers. */
export interface VscodeTarget {
  containerName: string
  projectsRoot: string
}

export type PathKind = 'file' | 'folder'

/**
 * "Open in VS Code" (SPEC §4, Phase 8A): a link that opens the path inside
 * the running container through the Dev Containers extension. VS Code opens
 * a `vscode-remote` path as a file only when it ends with `:<line>`, and as
 * a folder otherwise — so a file gets `:1` and a folder gets nothing. Every
 * segment is percent-encoded, so a `#` or `?` in a name cannot cut the link
 * into a fragment or a query. `projectId` and `relpath` are paths the server
 * named; `.`/`..` segments are dropped anyway, defense in depth.
 */
export function vscodeUrl(target: VscodeTarget, projectId: string, relpath: string, kind: PathKind): string {
  const parts = [...segments(target.projectsRoot), ...segments(projectId), ...segments(relpath)].map(
    encodeURIComponent,
  )
  const suffix = kind === 'file' ? ':1' : ''
  return `vscode://vscode-remote/attached-container+${hex(target.containerName)}/${parts.join('/')}${suffix}`
}
```

- [ ] **Step 4: Run the tests to make sure they pass**

Run: `cd frontend && npx vitest run src/vscode.test.ts`
Expected: all PASS. (`OpenInVsCode.tsx` does not compile yet; Task 3 fixes it. Do not run the whole suite here.)

- [ ] **Step 5: Commit**

```bash
git add frontend/src/vscode.ts frontend/src/vscode.test.ts
git commit -m "8A: vscodeUrl builds a Dev Containers link into the container"
```

---

### Task 3: Frontend — the button, the store, no host-path UI

**Files:**
- Modify: `frontend/src/api/runTypes.ts:25`
- Modify: `frontend/src/api/client.ts:174`
- Modify: `frontend/src/store/appStore.ts`, `frontend/src/store/appStore.test.ts`
- Rewrite: `frontend/src/vscode/OpenInVsCode.tsx`, `frontend/src/vscode/OpenInVsCode.test.tsx`
- Delete: `frontend/src/store/hostPathDialogStore.ts`
- Modify: `frontend/src/inspector/displayPath.ts`
- Modify: `frontend/src/App.tsx:213`, `frontend/src/runs/RunLinks.tsx:50`, `frontend/src/inspector/Inspector.tsx:136`, `frontend/src/windows/FileWindow.tsx:407`, `frontend/src/canvas/nodes/AgentNode.tsx:292-300,433`
- Modify: `frontend/src/settings/Settings.tsx:308-321`, `frontend/src/setup/Setup.tsx:28,63,126-137`
- Modify: `frontend/src/App.test.tsx:57`, `frontend/src/assistant/AssistantPanel.test.tsx:18`, `frontend/src/setup/setup.test.ts:10`
- Modify: `frontend/src/app.css`

**Interfaces:**
- Consumes: `components['schemas']['RuntimeView']` (Task 1); `vscodeUrl`, `PathKind` (Task 2).
- Produces: `RuntimeView` type; `api.getRuntime(): Promise<RuntimeView>`; `useAppStore` field `runtime: RuntimeView | null`; `<OpenInVsCode projectId relpath? kind label? />`; `vscodeKindFor(type: NodeType): PathKind`.

- [ ] **Step 1: Write the failing store test**

Replace `frontend/src/store/appStore.test.ts` with:

```ts
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api/client', () => ({
  api: {
    getAppSettings: vi.fn(),
    listModels: vi.fn(),
    getRuntime: vi.fn(),
  },
}))

import { api } from '../api/client'
import { useAppStore } from './appStore'

describe('appStore', () => {
  beforeEach(() => {
    useAppStore.setState({ settings: null, models: [], runtime: null, loaded: false })
    vi.mocked(api.getAppSettings).mockResolvedValue({ version: 1, assistant_model: null, defaults: {} as never })
    vi.mocked(api.listModels).mockResolvedValue({ models: [] })
    vi.mocked(api.getRuntime).mockResolvedValue({ container_name: 'wocai', projects_root: '/data/projects' })
  })

  it('loads settings and models together and marks itself loaded', async () => {
    await useAppStore.getState().load()
    expect(useAppStore.getState().loaded).toBe(true)
    expect(useAppStore.getState().settings?.assistant_model).toBeNull()
  })

  it('stays loaded with the last known state when a reload fails', async () => {
    await useAppStore.getState().load()
    vi.mocked(api.getAppSettings).mockRejectedValue(new Error('down'))
    await useAppStore.getState().load()
    expect(useAppStore.getState().loaded).toBe(true)
    expect(useAppStore.getState().settings).not.toBeNull()
  })

  it('loads the runtime beside the settings', async () => {
    await useAppStore.getState().load()
    await vi.waitFor(() =>
      expect(useAppStore.getState().runtime).toEqual({ container_name: 'wocai', projects_root: '/data/projects' }),
    )
  })

  it('still loads settings and models when the runtime call fails', async () => {
    vi.mocked(api.getAppSettings).mockResolvedValue({ version: 1, assistant_model: 'm', defaults: {} as never })
    vi.mocked(api.getRuntime).mockRejectedValue(new Error('down'))
    await useAppStore.getState().load()
    expect(useAppStore.getState().settings?.assistant_model).toBe('m')
    expect(useAppStore.getState().loaded).toBe(true)
    await vi.waitFor(() => expect(vi.mocked(api.getRuntime)).toHaveBeenCalled())
    expect(useAppStore.getState().runtime).toBeNull()
  })

  it('still loads when the api has no getRuntime at all (a test double elsewhere)', async () => {
    const saved = api.getRuntime
    ;(api as { getRuntime?: unknown }).getRuntime = undefined
    try {
      await useAppStore.getState().load()
      expect(useAppStore.getState().loaded).toBe(true)
    } finally {
      ;(api as { getRuntime?: unknown }).getRuntime = saved
    }
  })
})
```

- [ ] **Step 2: Write the failing component test**

Replace `frontend/src/vscode/OpenInVsCode.test.tsx` with:

```tsx
import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'

import { useAppStore } from '../store/appStore'
import { OpenInVsCode } from './OpenInVsCode'

const PREFIX = 'vscode://vscode-remote/attached-container+776f636169/data/projects/demo'

describe('OpenInVsCode', () => {
  beforeEach(() => {
    useAppStore.setState({ runtime: { container_name: 'wocai', projects_root: '/data/projects' } })
  })

  it('links a file into the container with :1', () => {
    render(<OpenInVsCode projectId="demo" relpath="agents/a/soul.md" kind="file" label="VS Code" />)
    expect(screen.getByRole('link', { name: 'VS Code' })).toHaveAttribute('href', `${PREFIX}/agents/a/soul.md:1`)
  })

  it('links a folder with no suffix', () => {
    render(<OpenInVsCode projectId="demo" relpath="agents/a" kind="folder" label="VS Code" />)
    expect(screen.getByRole('link', { name: 'VS Code' })).toHaveAttribute('href', `${PREFIX}/agents/a`)
  })

  it('is disabled with a hint when the app does not run in Docker', () => {
    useAppStore.setState({ runtime: { container_name: null, projects_root: '/data/projects' } })
    render(<OpenInVsCode projectId="demo" relpath="agents/a" kind="folder" label="VS Code" />)
    expect(screen.queryByRole('link')).toBeNull()
    const label = screen.getByText('VS Code')
    expect(label).toHaveAttribute('aria-disabled', 'true')
    expect(label).toHaveAttribute('title', 'Open in VS Code needs the app to run in Docker')
  })

  it('is disabled while the runtime is not loaded', () => {
    useAppStore.setState({ runtime: null })
    render(<OpenInVsCode projectId="demo" kind="folder" label="VS Code" />)
    expect(screen.queryByRole('link')).toBeNull()
  })
})
```

- [ ] **Step 3: Run them to make sure they fail**

Run: `cd frontend && npx vitest run src/store/appStore.test.ts src/vscode/OpenInVsCode.test.tsx`
Expected: FAIL (`getRuntime` and `runtime` do not exist; `kind` is not a prop).

- [ ] **Step 4: API type and client**

In `frontend/src/api/runTypes.ts`, after the `AppSettings` line:

```ts
export type RuntimeView = Wire<components['schemas']['RuntimeView']>
```

In `frontend/src/api/client.ts`, import `RuntimeView` with the other `runTypes` imports and add after `getAppSettings`:

```ts
  getRuntime: () => request<RuntimeView>('/api/runtime'),
```

- [ ] **Step 5: The store**

Replace `frontend/src/store/appStore.ts` with:

```ts
import { create } from 'zustand'

import { api } from '../api/client'
import type { AppSettings, ModelView, RuntimeView } from '../api/runTypes'

/**
 * The app settings, the model list and the runtime, loaded once and shared:
 * the setup flow, the Settings screen, the agent pane, the history panel's
 * footer (BUG-016) and every "Open in VS Code" button read here instead of
 * each fetching for itself. The server is authoritative: this holds the last
 * response, never a draft — Settings keeps its own draft and writes the
 * saved response back through `setSettings`.
 */
interface AppState {
  settings: AppSettings | null
  models: ModelView[]
  /** Where the app runs (Phase 8A). Null until loaded, or when the call
   *  failed: then only the "Open in VS Code" buttons are disabled. */
  runtime: RuntimeView | null
  /** True once a load has completed at least once, even when a later one fails. */
  loaded: boolean
  load: () => Promise<void>
  setSettings: (settings: AppSettings) => void
  reloadModels: () => Promise<void>
}

export const useAppStore = create<AppState>((set) => ({
  settings: null,
  models: [],
  runtime: null,
  loaded: false,

  load: async () => {
    // The runtime is loaded on its own: a failure there — including a call
    // that throws before it returns a promise — must not keep the settings
    // and the models from loading.
    void Promise.resolve()
      .then(() => api.getRuntime())
      .then((runtime) => set({ runtime }))
      .catch(() => set({ runtime: null }))
    try {
      const [settings, models] = await Promise.all([api.getAppSettings(), api.listModels()])
      set({ settings, models: models.models, loaded: true })
    } catch {
      // The picker and the first-run bar already report an outage; the
      // store keeps what the server last said.
      set((state) => ({ loaded: state.loaded || state.settings !== null }))
    }
  },

  setSettings: (settings) => set({ settings }),

  reloadModels: async () => {
    const models = await api.listModels()
    set({ models: models.models })
  },
}))
```

- [ ] **Step 6: The component**

Replace `frontend/src/vscode/OpenInVsCode.tsx` with:

```tsx
import { useAppStore } from '../store/appStore'
import { vscodeUrl, type PathKind } from '../vscode'

/**
 * "Open in VS Code" (SPEC §4, Phase 8A): a plain `<a href="vscode://…">`
 * into the running container — the browser's own click handling, nothing
 * programmatic. There is no setting: the backend names the container
 * (`GET /api/runtime`). When the app does not run in Docker, or the runtime
 * has not loaded, the label shows disabled with the reason as its title.
 */
export function OpenInVsCode({
  projectId,
  relpath = '',
  kind,
  label = 'Open in VS Code',
}: {
  projectId: string
  relpath?: string
  kind: PathKind
  label?: string
}) {
  const runtime = useAppStore((s) => s.runtime)
  if (!runtime?.container_name) {
    return (
      <span
        className="vscode-link vscode-link-disabled"
        aria-disabled="true"
        title="Open in VS Code needs the app to run in Docker"
      >
        {label}
      </span>
    )
  }
  const target = { containerName: runtime.container_name, projectsRoot: runtime.projects_root }
  return (
    <a className="vscode-link" href={vscodeUrl(target, projectId, relpath, kind)} title={relpath || projectId}>
      {label}
    </a>
  )
}
```

Delete `frontend/src/store/hostPathDialogStore.ts`.

- [ ] **Step 7: Run the two test files to make sure they pass**

Run: `cd frontend && npx vitest run src/store/appStore.test.ts src/vscode/OpenInVsCode.test.tsx`
Expected: all PASS.

- [ ] **Step 8: The kind helper and the callers**

In `frontend/src/inspector/displayPath.ts`, add (import `PathKind` from `'../vscode'`):

```ts
/** Whether `displayPathFor(node)` names a folder or a file, for "Open in VS
 *  Code" (Phase 8A): an agent and a stage name their folder; an input, a
 *  script and an Output name a file. */
export function vscodeKindFor(type: NodeType): PathKind {
  return type === 'agent' || type === 'stage' ? 'folder' : 'file'
}
```

Change each caller:

| File | New element |
|---|---|
| `App.tsx:213` | `<OpenInVsCode projectId={projectId} kind="folder" label="Open project in VS Code" />` |
| `runs/RunLinks.tsx:50` | `<OpenInVsCode projectId={projectId} relpath={folder} kind="folder" label="Open run folder in VS Code" />` |
| `inspector/Inspector.tsx:136` | `<OpenInVsCode projectId={projectId} relpath={headerPath} kind={vscodeKindFor(node.type)} label="VS Code" />` (import `vscodeKindFor` from `./displayPath`) |
| `windows/FileWindow.tsx:407` | `<OpenInVsCode projectId={projectId} relpath={path} kind="file" label="VS Code" />` |
| `canvas/nodes/AgentNode.tsx:299` | `<OpenInVsCode projectId={projectId} relpath={stage.path} kind="folder" label="VS Code" />` |
| `canvas/nodes/AgentNode.tsx:433` | `<OpenInVsCode projectId={projectId ?? ''} relpath={node.path} kind="folder" label="VS Code" />` |

In `AgentNode.tsx` lines 292–296, replace the comment with:

```tsx
                {/* D12: the stage's own folder — stopPropagation keeps a
                    click on the link from also selecting the stage row, the
                    way every other embedded control here already does. */}
```

- [ ] **Step 9: Remove the host-path fields**

`frontend/src/settings/Settings.tsx`: delete the `<label className="settings-field">` block whose span is `Host projects path` and the `<p className="settings-hint">` right after it (lines 308–321).

`frontend/src/setup/Setup.tsx`:
- delete `const [hostPath, setHostPath] = useState<string>(settings?.host_projects_path ?? '')` (line 28);
- in `saveAssistant`, delete the line `host_projects_path: hostPath.trim() || null,` (line 63);
- delete the `<label className="settings-field">` block whose span is `Host projects path (optional)` and the `<p className="settings-hint">` right after it (lines 126–137).

Remove the line `host_projects_path: null,` from `App.test.tsx:57`, `assistant/AssistantPanel.test.tsx:18` and `setup/setup.test.ts:10`.

- [ ] **Step 10: Remove the dialog CSS**

In `frontend/src/app.css`:
- line 121: change the selector list `p code,\n.vscode-dialog-hint code {` to `p code {`;
- delete the rules `.vscode-link-button`, `.vscode-link-button:hover:not(:disabled)`, `.vscode-dialog-anchor`, `.vscode-dialog`, `.vscode-dialog input`, `.vscode-dialog-hint`, `.vscode-dialog-error`, `.vscode-dialog-actions` and their comments;
- change the comment above `.vscode-link-disabled` to `/* The app does not run in Docker (Phase 8A): the label, quiet. */`;
- in the selector list at the old line 2881, delete `.file-window-titlebar > .vscode-dialog-anchor` (keep `.file-window-titlebar > .vscode-link`); in the rule after it, change `button:not(.vscode-link-button)` to `button`.

Run: `grep -rn "host_projects_path\|hostPath\|HostPath\|vscode-dialog\|vscode-link-button\|vscodeFileUrl\|openVscodeLink" frontend/src frontend/e2e`
Expected: no output.

- [ ] **Step 11: Run the whole frontend check**

Run: `cd frontend && npm test && npm run lint && npm run build`
Expected: all PASS, no type error.

- [ ] **Step 12: Commit**

```bash
git add -A frontend/src
git commit -m "8A: Open in VS Code links into the container; remove the host-path setting and dialog"
```

---

### Task 4: Compose, user guide, SPEC and docs

**Files:**
- Modify: `docker-compose.yml`, `docker-compose.dev.yml`
- Create: `Wocai/USER-GUIDE.md`
- Modify: `Wocai/SPEC.md` (§3, §4, §10, §14, §16)
- Modify: `.claude/CLAUDE.md`, `.claude/rules/rules.md`, `.claude/agents/frontend-developer.md`, `.docs/architecture.md`

**Interfaces:**
- Consumes: `WOCAI_CONTAINER_NAME` (Task 1).
- Produces: the container `wocai` (production) / `wocai-dev` (development); volumes `wocai-projects`, `wocai-home`.

- [ ] **Step 1: Production compose**

Replace `docker-compose.yml` with:

```yaml
# Production (SPEC §10): one image, one process, UI and API at
# http://localhost:8700. The projects live in the named volume
# `wocai-projects`; "Open in VS Code" opens them inside this container
# (Wocai/USER-GUIDE.md). Development uses docker-compose.dev.yml instead.
services:
  wocai:
    build:
      context: .
      dockerfile: Dockerfile
      target: runtime
    image: wocai:latest
    # The two names must be equal: the UI builds its "Open in VS Code" links
    # from WOCAI_CONTAINER_NAME, and VS Code attaches by container name.
    container_name: wocai
    environment:
      WOCAI_CONTAINER_NAME: wocai
      WOCAI_PROJECTS_ROOT: /data/projects
      WOCAI_CONFIG_ROOT: /data/config
      # Host names the app answers to, beyond loopback — see `ports` below.
      # WOCAI_ALLOWED_HOSTS: "wocai.lan"
    ports:
      # Localhost only (SPEC §11). To reach the app from another machine,
      # change the left side to 0.0.0.0 AND add the name or address that
      # machine uses to WOCAI_ALLOWED_HOSTS above (a comma list, added to
      # localhost, 127.0.0.1 and [::1]): the app refuses any other Host
      # header, and any state change or socket from a page on another
      # origin. There is no authentication in v1.
      - "127.0.0.1:8700:8700"
    volumes:
      # A named volume delivers native file events, so the watcher needs no
      # polling (checked 2026-09-25).
      - wocai-projects:/data/projects
      # Bind mount: put a key file here from the host (`api_key_file`).
      - ./config:/data/config
      # Keeps the VS Code server (about 630 MB) when the container is made
      # again.
      - wocai-home:/home/wocai
    restart: unless-stopped
    # Hardening (security M-6). tini as PID 1 reaps the orphan a script may
    # leave behind; uvicorn on 8700 as uid 1000 needs no capability and may
    # never gain one.
    init: true
    security_opt:
      - no-new-privileges:true
    cap_drop:
      - ALL

volumes:
  wocai-projects:
    name: wocai-projects
  wocai-home:
    name: wocai-home
```

- [ ] **Step 2: Development compose**

In `docker-compose.dev.yml`, under `backend:`, add after `target: dev` block (at service level):

```yaml
    # The two names must be equal (see docker-compose.yml).
    container_name: wocai-dev
```

and add as the first entry of `environment:`:

```yaml
      WOCAI_CONTAINER_NAME: wocai-dev
```

Keep the bind mounts and the polling line.

- [ ] **Step 3: Check that the e2e runner and pytest still start**

Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest tests/test_health.py -q`
Expected: PASS (`run` makes its own container name, so `container_name` does not collide).

Run: `cd frontend && npm run e2e`
Expected: PASS.

- [ ] **Step 4: Write the user guide**

Create `Wocai/USER-GUIDE.md`:

````markdown
# Wocai — User Guide

This guide tells you what you need to use Wocai, and how to find your
projects. The design spec is `Wocai/SPEC.md`.

## What you need

- **Docker** (Docker Desktop on Windows and macOS).
- **VS Code** and its **Dev Containers** extension
  (`ms-vscode-remote.remote-containers`), on the **same machine** as your
  browser and Docker. The "Open in VS Code" buttons use them.

## Start Wocai

```
docker compose up -d
```

Open http://localhost:8700. With no model configured, the setup screen
opens: add one model, test the connection, choose the Assistant's model,
create the first project.

## Where your projects are

Your projects are **inside Docker**, in the volume `wocai-projects`. They
are not in a folder on your disk. To see them:

- Press **Open in VS Code** on a project, an agent, a stage, a file or a
  run. VS Code opens that item inside the container `wocai`.
- In Docker Desktop, open **Volumes → wocai-projects**.

### The first time you open a link

VS Code asks for permission to open a remote file. Select **Allow**. To
stop this question, set `security.promptForRemoteFileProtocolHandling` to
`false` in the VS Code settings.

The first attach also installs the VS Code server in the container. This
takes about one minute. The server stays in the volume `wocai-home`.

### When the button does nothing

- Make sure that VS Code and the Dev Containers extension are installed.
- Make sure that the container runs: `docker ps` shows `wocai`.
- If you changed the container name in `docker-compose.yml`, change
  `WOCAI_CONTAINER_NAME` to the same name.
- A disabled button with the hint "needs the app to run in Docker" means
  that the app does not run in Docker.
- Known limit: a **folder** whose name ends with a colon and a number (for
  example `data:2`) opens as a file. Rename the folder.

## Back up and move projects

Copy one project out of the container:

```
docker cp wocai:/data/projects/<project> ./<project>
```

Back up all projects into one file:

```
docker run --rm -v wocai-projects:/data:ro -v "${PWD}:/backup" alpine tar czf /backup/wocai-projects.tgz -C /data .
```

Restore that file into the volume (as uid 1000, the app's user):

```
docker run --rm -u 1000:1000 -v wocai-projects:/data -v "${PWD}:/backup" alpine tar xzf /backup/wocai-projects.tgz -C /data
```

## Move an old `./projects` folder into the volume

Before this version, projects were in a `./projects` folder next to
`docker-compose.yml`. To move them:

```
docker compose up -d
docker run --rm -u 1000:1000 -v wocai-projects:/data -v "${PWD}/projects:/src:ro" alpine sh -c "cp -a /src/. /data/"
docker compose restart
```

Then make sure that the projects show in the picker, and delete the old
folder.

## Models and keys

Keys stay in `./config` on your disk. They never go into a project. You can
give a key inline in Settings, or put it in a file in `./config` and name
that file (`api_key_file`).

Note for z.ai: a GLM Coding Plan key works only on
`https://api.z.ai/api/coding/paas/v4`.
````

- [ ] **Step 5: SPEC deltas A1–A6 (CR-009)**

In `Wocai/SPEC.md`:

**A1, §3** — after the sentence "A project is one folder under the mounted `projects/` volume." add: "In production that volume is the named Docker volume `wocai-projects` (§10)."

**A2, §4** — replace the paragraph that starts "**Open in VS Code:** the container knows only container paths" (lines 302–313) with:

```markdown
**Open in VS Code:** the buttons open the item inside the running
container, through VS Code's Dev Containers extension. The backend names
the container (`WOCAI_CONTAINER_NAME`, returned by `GET /api/runtime` with
the projects root); there is no setting. The link is
`vscode://vscode-remote/attached-container+<hex of the container name>`
followed by the container path, each segment percent-encoded, plus `:1` for
a file (VS Code opens a path that ends with `:<line>` as a file, any other
path as a folder). The buttons are in the header, the inspector, the agent
node, stage rows, file windows and run rows. When the app does not run in
Docker they are disabled, with the reason as their title. The prerequisites
are in `Wocai/USER-GUIDE.md`.
```

**A3, §10 Production** — replace the bullets "**Run:** `docker compose up`, two bind mounts: …" and "The production compose file sets `WOCAI_WATCH_FORCE_POLLING=1`, …" with:

```markdown
- **Run:** `docker compose up`. The container is named `wocai`
  (`WOCAI_CONTAINER_NAME` must be equal). Mounts:
  - `wocai-projects:/data/projects` — a named volume with all project
    folders; it delivers native file events, so the watcher does not poll
  - `./config:/data/config` — a bind mount for app config incl. model keys
  - `wocai-home:/home/wocai` — keeps the VS Code server between containers
```

In §10 Development, add after the first bullet: "- The dev container is named `wocai-dev`; its projects stay a bind mount, and it polls (`WOCAI_WATCH_FORCE_POLLING`)." and keep the existing polling bullet.

**A4, §10 "Accessing project files from the host"** — replace the section body with:

```markdown
The projects are in a Docker volume, not in a host folder. Reach them
through the container: the "Open in VS Code" buttons (§4), `docker cp`, or
the volume browser of Docker Desktop. `Wocai/USER-GUIDE.md` gives the
backup and restore commands. A host-folder option comes back with the
remote-host work (§16).
```

**A5, §14 step 2** — replace "test connection, set it as the Assistant's model, optionally set the host projects path (enables "Open in VS Code")." with "test connection, set it as the Assistant's model."

**A6, §16** — add the bullet:

```markdown
- **Remote Docker host** (a NAS such as TrueNAS): a host-folder volume
  option for projects, the Docker host in the "Open in VS Code" link (Dev
  Containers over SSH — probe first), authentication and HTTPS.
```

Also add Phase 8 to §15 after item 7:

```markdown
8. **Containers, environment, token economy** — four items with their own
   spec → plan → build cycles (`.docs/plans/phase-8a…8d`): projects in a
   named volume with "Open in VS Code" into the container; scripts in a
   worker container with no keys; a uv environment per project with script
   runs; prompt caching and masking of old tool results.
```

Run: `grep -n "host projects path\|host_projects_path\|vscode://file" Wocai/SPEC.md`
Expected: no output.

- [ ] **Step 6: Project docs**

- `.claude/CLAUDE.md` "How to Run": in the Production paragraph replace "`./projects` and `./config` mounted" with "the `wocai-projects` volume and `./config` mounted"; replace the paragraph "Both compose files set `WOCAI_WATCH_FORCE_POLLING: "1"` …" with: "The development compose file sets `WOCAI_WATCH_FORCE_POLLING: "1"` (its projects are a Windows bind mount, which delivers no inotify events); production uses a named volume with native events. The user documentation — prerequisites for \"Open in VS Code\", where the projects are, backup — is `Wocai/USER-GUIDE.md`." In "First run", delete "set the host projects path if you want the \"Open in VS Code\" buttons,". In Context Files, add: "- [Wocai/USER-GUIDE.md](../Wocai/USER-GUIDE.md) — the user documentation: prerequisites, where the projects are, backup".
- `.claude/rules/rules.md` "No Hardcoded User Paths": replace "the host projects path is a single configurable setting used only to render `vscode://file/...` deep links." with "the container name (`WOCAI_CONTAINER_NAME`) is used only to render `vscode://vscode-remote/attached-container+…` links."
- `.claude/agents/frontend-developer.md`: replace the "Open in VS Code" bullet with "- **Open in VS Code.** Build `vscode://vscode-remote/attached-container+…` links with `vscodeUrl` in `frontend/src/vscode.ts` from the runtime (`GET /api/runtime`); a file gets `:1`, a folder nothing."
- `.docs/architecture.md`: the `vscode.ts` line (≈282) becomes "`vscode.ts # vscodeUrl: the one place a container path becomes a Dev Containers link (+ .test.ts)`"; add `api/runtime.py` to the API list; replace the `host_projects_path` text near line 1418 and the manual-check text near line 85 with the container link and `GET /api/runtime`.

Run: `grep -rn "host_projects_path\|host projects path\|vscode://file" .claude .docs/architecture.md Wocai`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add docker-compose.yml docker-compose.dev.yml Wocai/USER-GUIDE.md Wocai/SPEC.md .claude/CLAUDE.md .claude/rules/rules.md .claude/agents/frontend-developer.md .docs/architecture.md
git commit -m "8A: projects in a named volume; user guide; SPEC deltas A1-A6"
```

---

### Task 5: Exit check and housekeeping

**Files:**
- Create: `.docs/plans/phase-8a-exit-test.md`
- Modify: `.docs/todo.md`, `.docs/todo_done.md`

**Interfaces:**
- Consumes: everything above.
- Produces: the exit record.

- [ ] **Step 1: Automated suites**

Run:
```bash
docker compose -f docker-compose.dev.yml run --rm backend pytest
cd frontend && npm test && npm run lint && npm run build && npm run e2e
```
Expected: all PASS. Record the counts.

- [ ] **Step 2: Production image and container**

Run:
```bash
docker compose down
docker compose build
docker compose up -d
docker logs wocai 2>&1 | grep "file watcher"
```
Expected: `file watcher: native events`.

- [ ] **Step 3: Manual check (the user does it; a shell inside VS Code has `ELECTRON_RUN_AS_NODE=1` and cannot test links)**

The user:
1. Opens http://localhost:8700, makes a project `exit-8a` with an input file named `a b#1.md`.
2. Presses "Open in VS Code" on that file: VS Code opens it inside `wocai` (accept the dialog the first time).
3. Presses it on the project and on an agent folder: VS Code opens the folder.
4. Saves an edit in VS Code: a history entry `changed on disk` shows in the history panel.
5. Runs `docker compose down` then `docker compose up -d`: the project is still there, and the next attach does not install the VS Code server again.

- [ ] **Step 4: Write the exit record**

Create `.docs/plans/phase-8a-exit-test.md` with: the date, the suite counts from Step 1, the watcher line from Step 2, and the result of each of the five manual steps (pass/fail and what was seen). Record every discrepancy as a BUG in `.docs/todo.md`.

- [ ] **Step 5: Housekeeping**

- `.docs/todo.md`: move TASK-065 to `.docs/todo_done.md` with the date and a one-line result; mark CR-009 items A1–A6 as applied; update the tallies.
- `.claude/CLAUDE.md` "What This Project Does" Status: add one sentence that 8A is built and exit-tested, with the exit record's path.

- [ ] **Step 6: Commit**

```bash
git add .docs/plans/phase-8a-exit-test.md .docs/todo.md .docs/todo_done.md .claude/CLAUDE.md
git commit -m "8A: exit record and housekeeping"
```
