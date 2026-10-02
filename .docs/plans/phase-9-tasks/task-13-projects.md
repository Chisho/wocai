### Task 13: Project picker and switcher

Contract note: `connectUserSocket(onEvent, onOpen?)` gets an optional second parameter. `onOpen` runs on every connect, the first included, so the caller reads the project list again after a dropped socket (SPEC §12: a client that reconnects resyncs from the server). The first parameter and the return value are as in the contract.

Contract note: `ProjectSwitcher` takes `{ projectId, shortcut, onOpen, onAllProjects }`. `shortcut` is false while Settings or a dialog covers the shell, as `HistoryControls` does with its keys. It renders the toolbar button with `data-testid="project-switcher-button"` (Task 8) and replaces the button that Task 8 put there.

Contract note: the picker keeps Rename and Delete of a project (row actions on hover and focus). They exist today, and the design notes do not remove them.

**Agent:** frontend-developer.

**Needs:** Tasks 2, 6, 8, 9 (`src/ui/menu.ts`, `src/time.ts`, `ProjectSummary` and `ProjectStatus` in `api/types.ts`), 10 (`DotTone`) and 12 (`src/useNow.ts`).

**Files:**
- Create: `frontend/src/projects/status.ts`, `frontend/src/projects/ProjectSwitcher.tsx`, `frontend/src/store/projectsStore.ts`
- Modify: `frontend/src/projects/ProjectPicker.tsx` (rewrite), `frontend/src/api/ws.ts` (`connectUserSocket`), `frontend/src/api/types.ts:374-387` (`project.status`, `ProjectStatusPayload`), `frontend/src/App.tsx:30-51, 153-162, 187-216` and the toolbar (Task 8), `frontend/src/App.test.tsx:39-43, 73-76`, `frontend/src/app.css` (picker and switcher rules; the old picker rules out), `frontend/e2e/happy-path.spec.ts:258`
- Test: `frontend/src/projects/status.test.ts`, `frontend/src/projects/ProjectPicker.test.tsx`, `frontend/src/projects/ProjectSwitcher.test.tsx`, `frontend/src/store/projectsStore.test.ts`, `frontend/src/api/ws.test.ts`

**Interfaces:**
- Consumes: Task 2 (`useUserStore`: `settings.pins`, `settings.assistant_model`, `pin`, `unpin`, `load`), Task 6 (`ProjectSummary.status`, `ProjectSummary.changed_at`, `/ws` without `project`, the `project.status` frame `{ project, status, changed_at }`), Task 8 (the toolbar and its `project-switcher-button`; the R19 shortcut probe in its report).
- Produces:
  - `src/projects/status.ts`: `statusLine(status: ProjectStatus, now: Date): string`; `statusTone(status): DotTone`; `statusTextTone(status): 'running' | 'failed' | ''`.
  - `src/api/ws.ts`: `connectUserSocket(onEvent, onOpen?): () => void`.
  - `src/store/projectsStore.ts`: `useProjectsStore` (`projects`, `loaded`, `load()`, `apply(event)`), `byNewestChange`.
  - `src/projects/ProjectPicker.tsx`: `ProjectPicker({ onOpen, onOpenSettings })`.
  - `src/projects/ProjectSwitcher.tsx`: `ProjectSwitcher(...)`, `isAllProjectsShortcut(event)`, `ALL_PROJECTS_KEY`.
  - `src/api/types.ts`: `ProjectStatusPayload`; `WsEvent['type']` has `'project.status'`.

- [ ] **Step 1: Write the failing tests**

`frontend/src/projects/status.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import type { ProjectStatus } from '../api/types'
import { statusLine, statusTextTone, statusTone } from './status'

const now = new Date(2026, 9, 1, 15, 30)
const minutesAgo = (minutes: number) => new Date(now.getTime() - minutes * 60_000).toISOString()

const status = (overrides: Partial<ProjectStatus>): ProjectStatus => ({
  kind: 'idle',
  run_kind: null,
  agent: null,
  stage: null,
  stage_index: null,
  stage_count: null,
  started_at: null,
  ended_at: null,
  assistant_working: false,
  ...overrides,
})

describe('statusLine (R14)', () => {
  it('a running agent run: the stage, its position and the time it runs', () => {
    const running = status({ kind: 'running', run_kind: 'agent', stage: '20-extract', stage_index: 2, stage_count: 3, started_at: minutesAgo(1) })
    expect(statusLine(running, now)).toBe('Running · stage 20 (2 of 3) · 1 min')
    expect(statusTone(running)).toBe('running')
    expect(statusTextTone(running)).toBe('running')
  })

  it('a running script run', () => {
    expect(statusLine(status({ kind: 'running', run_kind: 'script', started_at: minutesAgo(0.2) }), now)).toBe('Running a script · 12 s')
  })

  it('a failed run names its stage', () => {
    const failed = status({ kind: 'failed', run_kind: 'agent', stage: '30-check', ended_at: minutesAgo(5) })
    expect(statusLine(failed, now)).toBe('Failed at stage 30')
    expect(statusTone(failed)).toBe('danger')
    expect(statusTextTone(failed)).toBe('failed')
  })

  it('a finished run says the day', () => {
    const finished = status({ kind: 'finished', run_kind: 'agent', ended_at: new Date(2026, 8, 30, 17, 48).toISOString() })
    expect(statusLine(finished, now)).toBe('Finished · Yesterday')
    expect(statusTone(finished)).toBe('success')
  })

  it('no runs yet', () => {
    expect(statusLine(status({}), now)).toBe('No runs yet')
    expect(statusTone(status({}))).toBe('idle')
  })

  it('the Assistant works: said when no run runs', () => {
    expect(statusLine(status({ assistant_working: true }), now)).toBe('Assistant is working…')
    expect(statusTone(status({ assistant_working: true }))).toBe('running')
    const both = status({ kind: 'running', run_kind: 'agent', stage: '10-a', stage_index: 1, stage_count: 1, started_at: minutesAgo(2), assistant_working: true })
    expect(statusLine(both, now)).toBe('Running · stage 10 (1 of 1) · 2 min')
  })

  it('a cancelled and an interrupted run', () => {
    expect(statusLine(status({ kind: 'cancelled', ended_at: minutesAgo(10) }), now)).toBe('Cancelled · Today')
    expect(statusLine(status({ kind: 'interrupted', stage: '20-b' }), now)).toBe('Interrupted at stage 20')
    expect(statusTone(status({ kind: 'cancelled' }))).toBe('warning')
  })
})
```

`frontend/src/store/projectsStore.test.ts`:

```ts
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { ProjectStatus, ProjectSummary, WsEvent } from '../api/types'
import { byNewestChange, useProjectsStore } from './projectsStore'

const idle: ProjectStatus = {
  kind: 'idle', run_kind: null, agent: null, stage: null, stage_index: null, stage_count: null,
  started_at: null, ended_at: null, assistant_working: false,
}
const summary = (id: string, changed_at: string | null = null): ProjectSummary => ({ id, changed_at, status: idle })
const frame = (project: string, status: ProjectStatus, changed_at: string | null): WsEvent => ({
  type: 'project.status',
  seq: 1,
  payload: { project, status, changed_at },
  author: { kind: 'agent_run', id: 'r1' },
})

beforeEach(() => {
  vi.restoreAllMocks()
  useProjectsStore.setState({ projects: [], loaded: false })
})

describe('projectsStore', () => {
  it('takes the list from the server', async () => {
    vi.spyOn(api, 'listProjects').mockResolvedValue({ projects: [summary('a'), summary('b')] })
    await useProjectsStore.getState().load()
    expect(useProjectsStore.getState().projects.map((p) => p.id)).toEqual(['a', 'b'])
    expect(useProjectsStore.getState().loaded).toBe(true)
  })

  it('a project.status frame replaces the status and the last change of its project', () => {
    useProjectsStore.setState({ projects: [summary('a'), summary('b')] })
    const failed = { ...idle, kind: 'failed' as const, stage: '30-x' }
    useProjectsStore.getState().apply(frame('b', failed, '2026-10-01T10:00:00Z'))
    expect(useProjectsStore.getState().projects[1]).toEqual({ id: 'b', changed_at: '2026-10-01T10:00:00Z', status: failed })
    expect(useProjectsStore.getState().projects[0]).toEqual(summary('a'))
  })

  it('a frame for a project it does not know reads the list again', () => {
    const list = vi.spyOn(api, 'listProjects').mockResolvedValue({ projects: [] })
    useProjectsStore.getState().apply(frame('new', idle, null))
    expect(list).toHaveBeenCalled()
  })

  it('ignores every other frame', () => {
    useProjectsStore.setState({ projects: [summary('a')] })
    useProjectsStore.getState().apply({ type: 'canvas.changed', seq: 1, payload: {}, author: { kind: 'user', id: 'local' } })
    expect(useProjectsStore.getState().projects).toEqual([summary('a')])
  })

  it('puts the newest change first, and a project with no change last', () => {
    const list = [summary('old', '2026-09-01T00:00:00Z'), summary('none'), summary('new', '2026-10-01T00:00:00Z')]
    expect([...list].sort(byNewestChange).map((p) => p.id)).toEqual(['new', 'old', 'none'])
  })
})
```

`frontend/src/projects/ProjectPicker.test.tsx`:

```tsx
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { ProjectStatus, ProjectSummary } from '../api/types'
import { useProjectsStore } from '../store/projectsStore'
import { useUserStore } from '../store/userStore'
import { ProjectPicker } from './ProjectPicker'

const idle: ProjectStatus = {
  kind: 'idle', run_kind: null, agent: null, stage: null, stage_index: null, stage_count: null,
  started_at: null, ended_at: null, assistant_working: false,
}
const summary = (id: string, changed_at: string | null): ProjectSummary => ({ id, changed_at, status: idle })

const pin = vi.fn().mockResolvedValue(undefined)
const unpin = vi.fn().mockResolvedValue(undefined)
const loadUser = vi.fn().mockResolvedValue(undefined)

function setUser(pins: string[], assistant_model: string | null = 'glm') {
  useUserStore.setState({
    settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model, pins },
    pin,
    unpin,
    load: loadUser,
  })
}

beforeEach(() => {
  pin.mockClear()
  unpin.mockClear()
  useProjectsStore.setState({ projects: [], loaded: false })
  vi.spyOn(api, 'listProjects').mockResolvedValue({
    projects: [summary('alpha', '2026-10-01T09:00:00Z'), summary('beta', '2026-10-01T11:00:00Z'), summary('gamma', null)],
  })
  setUser(['alpha'])
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('ProjectPicker', () => {
  it('Pinned lists the pinned projects with their status and an unpin button', async () => {
    render(<ProjectPicker onOpen={() => {}} onOpenSettings={() => {}} />)
    const pinned = await screen.findByRole('region', { name: 'Pinned' })
    expect(within(pinned).getByRole('button', { name: 'alpha' })).toBeTruthy()
    expect(within(pinned).getByText('No runs yet')).toBeTruthy()
    fireEvent.click(within(pinned).getByRole('button', { name: 'Unpin alpha' }))
    expect(unpin).toHaveBeenCalledWith('alpha')
  })

  it('All projects lists the others, newest change first, each with a pin button', async () => {
    render(<ProjectPicker onOpen={() => {}} onOpenSettings={() => {}} />)
    const all = screen.getByRole('region', { name: 'All projects' })
    await waitFor(() => expect(within(all).getAllByRole('button', { name: /^(beta|gamma)$/ })).toHaveLength(2))
    expect(within(all).getAllByRole('button', { name: /^(beta|gamma)$/ }).map((b) => b.textContent)).toEqual(['beta', 'gamma'])
    expect(within(all).queryByRole('button', { name: 'alpha' })).toBeNull()
    fireEvent.click(within(all).getByRole('button', { name: 'Pin beta' }))
    expect(pin).toHaveBeenCalledWith('beta')
  })

  it('shows no Pinned card when nothing is pinned', async () => {
    setUser([])
    render(<ProjectPicker onOpen={() => {}} onOpenSettings={() => {}} />)
    await screen.findByRole('button', { name: 'alpha' })
    expect(screen.queryByRole('region', { name: 'Pinned' })).toBeNull()
  })

  it('creates a project and opens it', async () => {
    vi.spyOn(api, 'createProject').mockResolvedValue({ id: 'new' })
    const onOpen = vi.fn()
    render(<ProjectPicker onOpen={onOpen} onOpenSettings={() => {}} />)
    fireEvent.change(screen.getByPlaceholderText('New project name'), { target: { value: 'new' } })
    fireEvent.click(screen.getByTestId('project-create'))
    await waitFor(() => expect(onOpen).toHaveBeenCalledWith('new'))
  })

  it('has Settings and the empty account slot in the top right', () => {
    const onOpenSettings = vi.fn()
    const { container } = render(<ProjectPicker onOpen={() => {}} onOpenSettings={onOpenSettings} />)
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }))
    expect(onOpenSettings).toHaveBeenCalled()
    expect(container.querySelector('[data-slot="account"]')).toBeTruthy()
  })

  it('says when no Assistant model is chosen', () => {
    setUser([], null)
    render(<ProjectPicker onOpen={() => {}} onOpenSettings={() => {}} />)
    expect(screen.getByText(/No Assistant model is chosen yet/)).toBeTruthy()
  })
})
```

`frontend/src/projects/ProjectSwitcher.test.tsx`:

```tsx
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ProjectStatus, ProjectSummary } from '../api/types'
import { useProjectsStore } from '../store/projectsStore'
import { useUserStore } from '../store/userStore'
import { ProjectSwitcher } from './ProjectSwitcher'

const idle: ProjectStatus = {
  kind: 'idle', run_kind: null, agent: null, stage: null, stage_index: null, stage_count: null,
  started_at: null, ended_at: null, assistant_working: false,
}
const summary = (id: string, status: ProjectStatus = idle): ProjectSummary => ({ id, changed_at: null, status })

function setPins(pins: string[]) {
  useUserStore.setState({
    settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model: null, pins },
  })
}

function renderSwitcher(shortcut = true) {
  const onOpen = vi.fn()
  const onAllProjects = vi.fn()
  render(<ProjectSwitcher projectId="alpha" shortcut={shortcut} onOpen={onOpen} onAllProjects={onAllProjects} />)
  return { onOpen, onAllProjects, button: screen.getByTestId('project-switcher-button') }
}

beforeEach(() => {
  const running: ProjectStatus = {
    ...idle,
    kind: 'running',
    run_kind: 'agent',
    stage: '20-extract',
    stage_index: 2,
    stage_count: 3,
    started_at: new Date(Date.now() - 61_000).toISOString(),
  }
  useProjectsStore.setState({ projects: [summary('alpha', running), summary('beta')], loaded: true })
  setPins(['alpha', 'beta'])
})

afterEach(() => cleanup())

describe('ProjectSwitcher', () => {
  it('lists the pinned projects with their status, and a check on the open one', () => {
    const { button } = renderSwitcher()
    expect(button.textContent).toContain('alpha')
    fireEvent.click(button)
    const alpha = screen.getByRole('menuitem', { name: /alpha/ })
    expect(alpha.getAttribute('aria-current')).toBe('true')
    expect(alpha.textContent).toContain('Running · stage 20 (2 of 3) · 1 min')
    expect(screen.getByRole('menuitem', { name: /beta/ }).textContent).toContain('No runs yet')
  })

  it('opens another project; the open project does nothing', () => {
    const { button, onOpen } = renderSwitcher()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitem', { name: /alpha/ }))
    expect(onOpen).not.toHaveBeenCalled()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitem', { name: /beta/ }))
    expect(onOpen).toHaveBeenCalledWith('beta')
  })

  it('"All projects…" and its shortcut go to the project picker', () => {
    const { button, onAllProjects } = renderSwitcher()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitem', { name: /All projects…/ }))
    expect(onAllProjects).toHaveBeenCalledTimes(1)
    fireEvent.keyDown(document, { key: 'O', code: 'KeyO', shiftKey: true, ctrlKey: true })
    expect(onAllProjects).toHaveBeenCalledTimes(2)
  })

  it('the shortcut does nothing while Settings or a dialog covers the shell', () => {
    const { onAllProjects } = renderSwitcher(false)
    fireEvent.keyDown(document, { key: 'O', code: 'KeyO', shiftKey: true, ctrlKey: true })
    expect(onAllProjects).not.toHaveBeenCalled()
  })

  it('says how to pin when nothing is pinned', () => {
    setPins([])
    const { button } = renderSwitcher()
    fireEvent.click(button)
    expect(screen.getByText('Pin projects in the project list to see them here.')).toBeTruthy()
    expect(screen.getByRole('menuitem', { name: /All projects…/ })).toBeTruthy()
  })

  it('the arrow keys move; Escape closes and gives focus back to the button', () => {
    const { button } = renderSwitcher()
    fireEvent.click(button)
    const menu = screen.getByRole('menu')
    expect(document.activeElement?.textContent).toContain('alpha')
    fireEvent.keyDown(menu, { key: 'ArrowDown' })
    expect(document.activeElement?.textContent).toContain('beta')
    fireEvent.keyDown(menu, { key: 'Escape' })
    expect(screen.queryByRole('menu')).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('the status changes while the menu is open', () => {
    const { button } = renderSwitcher()
    fireEvent.click(button)
    act(() =>
      useProjectsStore.getState().apply({
        type: 'project.status',
        seq: 1,
        payload: { project: 'beta', status: { ...idle, kind: 'failed', run_kind: 'agent', stage: '30-check' }, changed_at: null },
        author: { kind: 'agent_run', id: 'r1' },
      }),
    )
    expect(within(screen.getByRole('menuitem', { name: /beta/ })).getByText('Failed at stage 30')).toBeTruthy()
  })
})
```

Add to `frontend/src/api/ws.test.ts` (import `connectUserSocket` beside `connectCanvasSocket`):

```ts
it('the user socket subscribes without a project and hands on each frame', () => {
  const onEvent = vi.fn()
  const onOpen = vi.fn()
  connectUserSocket(onEvent, onOpen)
  const socket = FakeSocket.instances[0]
  expect(socket.url).toMatch(/\/ws$/)
  socket.onopen?.()
  expect(onOpen).toHaveBeenCalledTimes(1)
  socket.onmessage?.({
    data: JSON.stringify({
      type: 'project.status',
      seq: 1,
      payload: { project: 'p', status: { kind: 'idle' }, changed_at: null },
      author: { kind: 'agent_run', id: 'r1' },
    }),
  })
  expect(onEvent).toHaveBeenCalledWith(expect.objectContaining({ type: 'project.status' }))
  expect(useCanvasStore.getState().connection).toBe('closed')
})

it('the user socket reconnects after a drop and calls onOpen again, until disposed', () => {
  const onOpen = vi.fn()
  const dispose = connectUserSocket(vi.fn(), onOpen)
  FakeSocket.instances[0].onopen?.()
  FakeSocket.instances[0].onclose?.()
  vi.advanceTimersByTime(1000)
  expect(FakeSocket.instances).toHaveLength(2)
  FakeSocket.instances[1].onopen?.()
  expect(onOpen).toHaveBeenCalledTimes(2)
  dispose()
  vi.advanceTimersByTime(30_000)
  expect(FakeSocket.instances).toHaveLength(2)
})
```

`frontend/src/App.test.tsx` — the `./api/ws` mock (:41-43) also gives `connectUserSocket: vi.fn(() => () => {})`; `mockAppLoad` (:73-76) adds `vi.spyOn(api, 'listProjects').mockResolvedValue({ projects: [] })`. The mock of `./projects/ProjectPicker` (:25-30) stays.

- [ ] **Step 2: Run to see them fail**

Run: `cd frontend && npx vitest run src/projects src/store/projectsStore.test.ts src/api/ws.test.ts`
Expected: FAIL (`Cannot find module './status'`, `'./ProjectSwitcher'`, `'./projectsStore'`; `connectUserSocket` is not exported; the picker has no region "Pinned").

- [ ] **Step 3: Implement**

`frontend/src/api/types.ts` — add `'project.status'` to the `type` union of `WsEvent` (:375-383), with this line in its comment: "`project.status` comes on the user socket only (`connectUserSocket`), never on a project socket." Add:

```ts
/** A `project.status` frame (Phase 9, R14): the status and the last change
 *  of one project of the user. */
export interface ProjectStatusPayload {
  project: string
  status: ProjectStatus
  changed_at: string | null
}
```

`frontend/src/api/ws.ts` — add:

```ts
/**
 * The user's own socket (Phase 9): `/ws` with no project, so the server
 * subscribes it to the topic of the user (Task 6). It carries
 * `project.status` for each project of the user, for the picker and the
 * switcher. It is open while the app is open, the picker included.
 *
 * `onOpen` runs on every connect, the first included: the caller reads the
 * list again (SPEC §12: a dropped socket resyncs from the server). It does
 * not touch the connection state of the toolbar; that is the project socket.
 */
export function connectUserSocket(onEvent: (event: WsEvent) => void, onOpen?: () => void): () => void {
  let socket: WebSocket | null = null
  let attempt = 0
  let disposed = false

  const open = () => {
    if (disposed) return
    const base = window.location.origin.replace(/^http/, 'ws')
    socket = new WebSocket(`${base}/ws`)
    socket.onopen = () => {
      attempt = 0
      onOpen?.()
    }
    socket.onmessage = (event) => onEvent(JSON.parse(event.data) as WsEvent)
    socket.onclose = () => {
      if (disposed) return
      attempt += 1
      setTimeout(open, Math.min(1000 * 2 ** (attempt - 1), MAX_BACKOFF_MS))
    }
  }

  open()
  return () => {
    disposed = true
    socket?.close()
  }
}
```

`frontend/src/store/projectsStore.ts`:

```ts
import { create } from 'zustand'

import { api } from '../api/client'
import type { ProjectStatusPayload, ProjectSummary, WsEvent } from '../api/types'

/** The newest change first; a project with no change yet last. */
export function byNewestChange(a: ProjectSummary, b: ProjectSummary): number {
  if (a.changed_at === b.changed_at) return a.id < b.id ? -1 : 1
  if (a.changed_at === null) return 1
  if (b.changed_at === null) return -1
  return a.changed_at < b.changed_at ? 1 : -1
}

interface ProjectsState {
  projects: ProjectSummary[]
  /** True once a list came from the server. */
  loaded: boolean
  load: () => Promise<void>
  apply: (event: WsEvent) => void
}

/**
 * The projects of the user with their status (R14), for the picker and the
 * switcher. `GET /projects` fills it; the `project.status` frames of the
 * user socket keep it live. The server is authoritative: a frame for a
 * project that the list does not have reads the list again.
 */
export const useProjectsStore = create<ProjectsState>((set, get) => ({
  projects: [],
  loaded: false,

  load: async () => {
    const listing = await api.listProjects()
    set({ projects: listing.projects, loaded: true })
  },

  apply: (event) => {
    if (event.type !== 'project.status') return
    const { project, status, changed_at } = event.payload as ProjectStatusPayload
    if (!get().projects.some((candidate) => candidate.id === project)) {
      get()
        .load()
        .catch(() => {
          // The socket's next open reads the list again.
        })
      return
    }
    set((state) => ({
      projects: state.projects.map((candidate) => (candidate.id === project ? { ...candidate, status, changed_at } : candidate)),
    }))
  },
}))
```

`frontend/src/projects/status.ts`:

```ts
import type { ProjectStatus } from '../api/types'
import type { DotTone } from '../runs/runStatus'
import { formatDay, formatDuration } from '../time'

/** "20" of the stage folder "20-extract". */
const stageNumber = (stage: string | null): string | null => (stage ? stage.split('-')[0] : null)

/**
 * The status line of a project (R14, ProjectSwitcher.md): the most
 * important fact first. A running run comes before the Assistant; the
 * Assistant comes before an ended run.
 */
export function statusLine(status: ProjectStatus, now: Date): string {
  if (status.kind === 'running') {
    const took = status.started_at ? ` · ${formatDuration(now.getTime() - Date.parse(status.started_at))}` : ''
    if (status.run_kind === 'script') return `Running a script${took}`
    const number = stageNumber(status.stage)
    if (!number) return `Running${took}`
    const position =
      status.stage_index !== null && status.stage_count !== null ? ` (${status.stage_index} of ${status.stage_count})` : ''
    return `Running · stage ${number}${position}${took}`
  }
  if (status.assistant_working) return 'Assistant is working…'
  const when = status.ended_at ?? status.started_at
  const day = when ? ` · ${formatDay(when, now)}` : ''
  const number = stageNumber(status.stage)
  switch (status.kind) {
    case 'failed':
      if (number) return `Failed at stage ${number}`
      return status.run_kind === 'script' ? `Script run failed${day}` : `Failed${day}`
    case 'interrupted':
      return number ? `Interrupted at stage ${number}` : `Interrupted${day}`
    case 'cancelled':
      return `Cancelled${day}`
    case 'finished':
      return `Finished${day}`
    default:
      return 'No runs yet'
  }
}

/** The state dot of a project; a word goes with it (`statusLine`). */
export function statusTone(status: ProjectStatus): DotTone {
  if (status.kind === 'running' || status.assistant_working) return 'running'
  switch (status.kind) {
    case 'failed':
      return 'danger'
    case 'finished':
      return 'success'
    case 'cancelled':
    case 'interrupted':
      return 'warning'
    default:
      return 'idle'
  }
}

/** The color of the status line: the accent while it runs, the danger
 *  color when it failed, else the secondary text. */
export function statusTextTone(status: ProjectStatus): 'running' | 'failed' | '' {
  if (status.kind === 'running' || status.assistant_working) return 'running'
  return status.kind === 'failed' ? 'failed' : ''
}
```

`frontend/src/projects/ProjectPicker.tsx` — replace the whole file:

```tsx
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Folder, Pencil, Pin, Settings, Trash2 } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ProjectSummary } from '../api/types'
import { byNewestChange, useProjectsStore } from '../store/projectsStore'
import { useToastStore } from '../store/toastStore'
import { useUserStore } from '../store/userStore'
import { formatWhen } from '../time'
import { useNow } from '../useNow'
import { statusLine, statusTextTone, statusTone } from './status'

/**
 * The first screen after setup (SPEC §4, ProjectPicker.md): create a
 * project; the pinned projects with their live status and Unpin; all other
 * projects, newest change first, with Pin. Settings and the account slot
 * are in the top right (the account menu comes in Phase 10, R24). Pins are
 * the user's settings on the server, never part of a project.
 */
export function ProjectPicker({ onOpen, onOpenSettings }: { onOpen: (id: string) => void; onOpenSettings: () => void }) {
  const projects = useProjectsStore((s) => s.projects)
  const loaded = useProjectsStore((s) => s.loaded)
  const load = useProjectsStore((s) => s.load)
  const pins = useUserStore((s) => s.settings?.pins)
  const userLoaded = useUserStore((s) => s.settings !== null)
  const assistantModel = useUserStore((s) => s.settings?.assistant_model ?? null)
  const pin = useUserStore((s) => s.pin)
  const unpin = useUserStore((s) => s.unpin)
  const reloadUser = useUserStore((s) => s.load)
  const pushToast = useToastStore((s) => s.push)
  const [name, setName] = useState('')
  const now = new Date(useNow(30_000))

  const fail = useCallback((failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }), [pushToast])

  useEffect(() => {
    load().catch(fail)
  }, [load, fail])

  const pinned = useMemo(
    () => (pins ?? []).map((id) => projects.find((project) => project.id === id)).filter((project): project is ProjectSummary => project !== undefined),
    [pins, projects],
  )
  const others = useMemo(() => projects.filter((project) => !(pins ?? []).includes(project.id)).sort(byNewestChange), [pins, projects])

  const create = async () => {
    try {
      const { id } = await api.createProject(name.trim())
      setName('')
      await load()
      onOpen(id)
    } catch (failure) {
      fail(failure)
    }
  }

  // The server moves or drops the pins and the layouts of a renamed or
  // deleted project (Task 2): the user's settings are read again after.
  const remove = async (id: string) => {
    if (!window.confirm(`Delete project "${id}" and its entire folder? This cannot be undone.`)) return
    try {
      await api.deleteProject(id)
      await Promise.all([load(), reloadUser()])
    } catch (failure) {
      fail(failure)
    }
  }

  const rename = async (id: string) => {
    const next = window.prompt(`Rename "${id}" to:`, id)?.trim()
    if (!next || next === id) return
    try {
      await api.renameProject(id, next)
      await Promise.all([load(), reloadUser()])
    } catch (failure) {
      fail(failure)
    }
  }

  const rowActions = (id: string) => (
    <>
      <button type="button" className="wc-icon-btn" aria-label={`Rename ${id}`} title="Rename" onClick={() => void rename(id)}>
        <Pencil className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      </button>
      <button type="button" className="wc-icon-btn" aria-label={`Delete ${id}`} title="Delete" onClick={() => void remove(id)}>
        <Trash2 className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      </button>
    </>
  )

  return (
    <div className="wc-picker">
      <header className="wc-picker-top">
        <span className="wc-spacer" />
        <button type="button" className="wc-icon-btn" aria-label="Settings" title="Settings" onClick={() => onOpenSettings()}>
          <Settings className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
        </button>
        <div className="wc-account-slot" data-slot="account" />
      </header>
      <main className="wc-picker-column">
        <h1 className="wc-t-heading">Wocai</h1>
        {userLoaded && assistantModel === null && (
          <p className="wc-picker-hint">
            No Assistant model is chosen yet.{' '}
            <button type="button" className="link" onClick={() => onOpenSettings()}>
              Choose one in Settings
            </button>
          </p>
        )}
        <form
          className="wc-picker-new"
          onSubmit={(event) => {
            event.preventDefault()
            if (name.trim()) void create()
          }}
        >
          <input
            className="wc-field lg"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="New project name"
            aria-label="New project name"
          />
          <button type="submit" className="wc-btn lg primary" data-testid="project-create" disabled={!name.trim()}>
            Create project
          </button>
        </form>

        {pinned.length > 0 && (
          <section className="wc-picker-card" aria-labelledby="picker-pinned">
            <h2 id="picker-pinned" className="wc-picker-label">
              Pinned
            </h2>
            <ul className="wc-list">
              {pinned.map((project) => (
                <li key={project.id} className="wc-list-row wc-project-row">
                  <span className={`wc-dot ${statusTone(project.status)}`} aria-hidden="true" />
                  <button type="button" className="wc-project-open" onClick={() => onOpen(project.id)}>
                    {project.id}
                  </button>
                  <span className={`wc-meta wc-project-status ${statusTextTone(project.status)}`}>{statusLine(project.status, now)}</span>
                  <span className="wc-row-actions">{rowActions(project.id)}</span>
                  <button
                    type="button"
                    className="wc-icon-btn wc-pin-btn"
                    aria-pressed="true"
                    aria-label={`Unpin ${project.id}`}
                    title="Unpin"
                    onClick={() => unpin(project.id).catch(fail)}
                  >
                    <Pin className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section className="wc-picker-card" aria-labelledby="picker-all">
          <h2 id="picker-all" className="wc-picker-label">
            All projects
          </h2>
          {loaded && others.length === 0 && (
            <p className="wc-files-empty">{projects.length === 0 ? 'No projects yet. Create one above.' : 'Each project is pinned.'}</p>
          )}
          <ul className="wc-list">
            {others.map((project) => (
              <li key={project.id} className="wc-list-row wc-project-row">
                <Folder className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
                <button type="button" className="wc-project-open" onClick={() => onOpen(project.id)}>
                  {project.id}
                </button>
                <span className="wc-meta">{project.changed_at ? formatWhen(project.changed_at, now) : 'No changes yet'}</span>
                <span className="wc-row-actions">
                  {rowActions(project.id)}
                  <button
                    type="button"
                    className="wc-icon-btn wc-pin-btn"
                    aria-pressed="false"
                    aria-label={`Pin ${project.id}`}
                    title="Pin"
                    onClick={() => pin(project.id).catch(fail)}
                  >
                    <Pin className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
                  </button>
                </span>
              </li>
            ))}
          </ul>
        </section>
      </main>
    </div>
  )
}
```

`frontend/src/projects/ProjectSwitcher.tsx`:

```tsx
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown } from 'lucide-react'

import type { ProjectSummary } from '../api/types'
import { useProjectsStore } from '../store/projectsStore'
import { useUserStore } from '../store/userStore'
import { focusFirstItem, onMenuKeyDown, useDismiss } from '../ui/menu'
import { useNow } from '../useNow'
import { statusLine, statusTextTone, statusTone } from './status'

/**
 * R19: "All projects…" is Shift+Cmd/Ctrl+O (`'primary'`). Task 8 tests that
 * key in Chromium and Firefox; when a browser keeps it, set `'alt'`: the
 * fallback Alt+Shift+O. One value, read by the key test and the label.
 */
export const ALL_PROJECTS_KEY: { modifier: 'primary' | 'alt' } = { modifier: 'primary' }

const MAC = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)

const SHORTCUT_LABEL =
  ALL_PROJECTS_KEY.modifier === 'primary' ? (MAC ? '⇧⌘O' : 'Shift+Ctrl+O') : MAC ? '⌥⇧O' : 'Alt+Shift+O'

export function isAllProjectsShortcut(event: {
  code: string
  shiftKey: boolean
  metaKey: boolean
  ctrlKey: boolean
  altKey: boolean
}): boolean {
  if (event.code !== 'KeyO' || !event.shiftKey) return false
  if (ALL_PROJECTS_KEY.modifier === 'primary') return (event.metaKey || event.ctrlKey) && !event.altKey
  return event.altKey && !event.metaKey && !event.ctrlKey
}

/**
 * The project switcher (SPEC §4, ProjectSwitcher.md): the project name in
 * the toolbar opens a menu of the pinned projects with their live status,
 * and "All projects…". The open project has the check and does nothing.
 */
export function ProjectSwitcher({
  projectId,
  shortcut,
  onOpen,
  onAllProjects,
}: {
  projectId: string
  /** False while Settings or a dialog covers the shell. */
  shortcut: boolean
  onOpen: (id: string) => void
  onAllProjects: () => void
}) {
  const projects = useProjectsStore((s) => s.projects)
  const pins = useUserStore((s) => s.settings?.pins)
  const [open, setOpen] = useState(false)
  const now = new Date(useNow(30_000, open))
  const rootRef = useRef<HTMLDivElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const close = useCallback(() => setOpen(false), [])
  useDismiss(rootRef, open, close)
  useEffect(() => {
    if (open) focusFirstItem(menuRef.current)
  }, [open])

  useEffect(() => {
    if (!shortcut) return
    const onKey = (event: KeyboardEvent) => {
      if (!isAllProjectsShortcut(event)) return
      event.preventDefault()
      setOpen(false)
      onAllProjects()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [shortcut, onAllProjects])

  const pinned = useMemo(
    () => (pins ?? []).map((id) => projects.find((project) => project.id === id)).filter((project): project is ProjectSummary => project !== undefined),
    [pins, projects],
  )

  const choose = (action: () => void) => {
    setOpen(false)
    action()
  }

  return (
    <div className="wc-menu-anchor" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="wc-project-btn"
        data-testid="project-switcher-button"
        aria-haspopup="menu"
        aria-expanded={open}
        title="Switch project"
        onClick={() => setOpen((value) => !value)}
        onKeyDown={(event) => {
          if (event.key !== 'ArrowDown') return
          event.preventDefault()
          setOpen(true)
        }}
      >
        <span>{projectId}</span>
        <ChevronDown className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      </button>
      {open && (
        <div
          ref={menuRef}
          className="wc-menu wc-float wc-switcher wc-menu-below-left"
          role="menu"
          aria-label="Projects"
          onKeyDown={(event) =>
            onMenuKeyDown(event, menuRef.current, (restore) => {
              setOpen(false)
              if (restore) buttonRef.current?.focus()
            })
          }
        >
          <div className="wc-menu-label">Pinned</div>
          {pinned.length === 0 && <p className="wc-switcher-empty">Pin projects in the project list to see them here.</p>}
          {pinned.map((project) => {
            const current = project.id === projectId
            return (
              <button
                key={project.id}
                type="button"
                role="menuitem"
                className="wc-menu-item"
                aria-current={current ? 'true' : undefined}
                onClick={() => choose(() => (current ? undefined : onOpen(project.id)))}
              >
                <span className="wc-check" aria-hidden="true">
                  {current && <Check className="wc-icon" strokeWidth={1.5} />}
                </span>
                <span className={`wc-dot ${statusTone(project.status)}`} aria-hidden="true" />
                <span className="wc-proj">
                  <span className="wc-proj-name">{project.id}</span>
                  <span className={`wc-proj-status ${statusTextTone(project.status)}`}>{statusLine(project.status, now)}</span>
                </span>
              </button>
            )
          })}
          <div className="wc-menu-sep" role="separator" />
          <button type="button" role="menuitem" className="wc-menu-item" onClick={() => choose(onAllProjects)}>
            All projects…
            <span className="wc-key">{SHORTCUT_LABEL}</span>
          </button>
        </div>
      )}
    </div>
  )
}
```

`frontend/src/App.tsx`:
- delete the function `FirstRunBar` (:30-51, as Task 7 left it) and its use in the picker branch; the picker branch becomes:

```tsx
    return (
      <>
        <div className="picker-shell" inert={showSettings}>
          <ProjectPicker onOpen={setProjectId} onOpenSettings={openSettings} />
        </div>
        {settingsOverlay}
        <Toasts />
      </>
    )
```

- the user socket is open while the app is open (add the imports of `connectUserSocket` and `useProjectsStore`):

```tsx
  // The project status of the picker and the switcher (R14): one socket for
  // the user, open on the picker and in a project.
  useEffect(
    () =>
      connectUserSocket(
        (event) => useProjectsStore.getState().apply(event),
        () => {
          useProjectsStore
            .getState()
            .load()
            .catch(() => {
              // The next open reads the list again.
            })
        },
      ),
    [],
  )
```

- leaving and switching ask the same question when a window has unsaved text (D8). Replace `leaveProject` (:155-162) with a module function and two callbacks:

```tsx
/** D8: unsaved edits ask before the file windows go. */
function confirmLeave(): boolean {
  return !hasDirtyWindow(useWindowStore.getState()) || window.confirm('Discard unsaved changes in the open file windows?')
}
```

```tsx
  const leaveProject = useCallback(() => {
    if (confirmLeave()) setProjectId(null)
  }, [])
  const switchProject = useCallback((id: string) => {
    if (confirmLeave()) setProjectId(id)
  }, [])
```

- in the toolbar, the element with `data-testid="project-switcher-button"` that Task 8 put there becomes:

```tsx
          <ProjectSwitcher
            projectId={projectId}
            shortcut={!showSettings && !scriptDialogOpen}
            onOpen={switchProject}
            onAllProjects={leaveProject}
          />
```

`frontend/src/app.css` — delete `.picker`, `.picker h1`, `.picker-new`, `.picker-new input`, `.picker ul`, `.picker ul:empty`, `.picker li`, `.picker li:hover`, `.picker li .link`, `.picker li > button:not(.link)`, `.picker li:hover > button:not(.link), .picker li:focus-within > button:not(.link)`, `.first-run`, `.first-run-hint`, and `.picker li > button:not(.link)` from the `@media (hover: none)` list. Keep `.picker-shell`. Add:

```css
/* -- Project picker and switcher (SPEC §4, ProjectPicker.md,
      ProjectSwitcher.md) ------------------------------------------------------- */
.wc-picker-top { display: flex; align-items: center; gap: var(--space-3); height: var(--size-toolbar); padding: 0 var(--space-4); }
.wc-account-slot { width: var(--size-control); height: var(--size-control); }
.wc-picker-column { width: 480px; max-width: calc(100% - 2 * var(--space-6)); margin: var(--space-8) auto; display: flex; flex-direction: column; gap: var(--space-6); }
.wc-picker-hint { margin: 0; font-size: var(--fs-secondary); color: var(--status-warning); }
.wc-picker-new { display: flex; gap: var(--space-4); }
.wc-picker-new .wc-field { flex: 1; }
.wc-picker-card { background: var(--surface-1); border: 1px solid var(--hairline); border-radius: var(--radius-panel); padding: var(--space-2) 0; }
.wc-picker-label { margin: 0; padding: var(--space-3) var(--space-5) var(--space-1); font-size: var(--fs-caption); font-weight: 400; color: var(--text-tertiary); }
.wc-project-open { font: inherit; font-size: var(--fs-body); font-weight: 600; border: 0; padding: 0; background: transparent; color: var(--text-primary); text-align: left; flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wc-project-open:hover { color: var(--accent-text); }
.wc-project-status { max-width: 55%; overflow: hidden; text-overflow: ellipsis; }
.wc-project-status.running { color: var(--accent-text); }
.wc-project-status.failed { color: var(--status-danger); }
.wc-project-row .wc-row-actions { display: inline-flex; gap: var(--space-1); opacity: 0; }
.wc-project-row:hover .wc-row-actions,
.wc-project-row:focus-within .wc-row-actions { opacity: 1; }
@media (hover: none) { .wc-project-row .wc-row-actions { opacity: 1; } }
.wc-pin-btn[aria-pressed='true'] { color: var(--accent-text); }
.wc-pin-btn[aria-pressed='true'] .wc-icon { fill: var(--accent-tint); }
.wc-project-btn { font: inherit; font-size: var(--fs-body); font-weight: 600; display: inline-flex; align-items: center; gap: var(--space-2); height: var(--size-control); padding: 0 var(--space-3) 0 var(--space-4); border: 0; border-radius: var(--radius-control); background: transparent; color: var(--text-primary); transition: background var(--duration-fast) var(--ease-standard); }
.wc-project-btn .wc-icon { width: 12px; height: 12px; color: var(--text-secondary); }
.wc-project-btn:hover,
.wc-project-btn[aria-expanded='true'] { background: var(--surface-3); }
.wc-menu-below-left { top: calc(100% + var(--space-2)); left: 0; }
.wc-switcher { width: 320px; }
.wc-switcher .wc-menu-item { height: auto; min-height: 40px; padding: var(--space-3) var(--space-4); align-items: flex-start; }
.wc-switcher .wc-menu-item .wc-dot { margin-top: 5px; }
.wc-switcher .wc-menu-item .wc-check { margin-top: 2px; }
.wc-switcher .wc-proj { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.wc-switcher .wc-proj-name { font-size: var(--fs-body); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wc-switcher .wc-proj-status { font-size: var(--fs-secondary); color: var(--text-secondary); font-variant-numeric: tabular-nums; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wc-switcher .wc-proj-status.running { color: var(--accent-text); }
.wc-switcher .wc-proj-status.failed { color: var(--status-danger); }
.wc-switcher .wc-menu-item:focus-visible .wc-proj-status { color: var(--text-on-accent); }
.wc-switcher .wc-menu-item:focus-visible .wc-dot { box-shadow: 0 0 0 1.5px var(--text-on-accent); }
.wc-switcher-empty { margin: 0; padding: var(--space-2) var(--space-4) var(--space-3); font-size: var(--fs-secondary); color: var(--text-secondary); }
.wc-menu-item .wc-key { margin-left: auto; font-size: var(--fs-caption); color: var(--text-tertiary); }
```

`frontend/e2e/happy-path.spec.ts:258` — the picker row has the name and its Pin, Rename and Delete buttons, so the open button is found by its exact name:

```ts
  const reopen = page.getByRole('button', { name: 'e2e-assistant', exact: true })
```

Set `ALL_PROJECTS_KEY.modifier` from the shortcut probe in Task 8's report: `'primary'` when Chromium and Firefox both give Shift+Cmd/Ctrl+O to the page, else `'alt'`. With `'alt'`, the two shortcut tests in `ProjectSwitcher.test.tsx` send `{ key: 'O', code: 'KeyO', shiftKey: true, altKey: true }`.

- [ ] **Step 4: Run the tests**

Run: `cd frontend && npx vitest run src/projects src/store/projectsStore.test.ts src/api/ws.test.ts src/App.test.tsx`
Expected: PASS.

Then: `cd frontend && npm test && npm run lint && npm run build && npm run e2e` → PASS, and this grep returns nothing:

```bash
cd frontend && grep -rn "FirstRunBar\|first-run\|\.picker \|\.picker-new\|className=\"picker\"" src e2e
```

- [ ] **Step 5: Commit**

```bash
git add -A frontend
git commit -m "9: the project picker with pins and live status; the project switcher

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
