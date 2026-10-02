### Task 8: Shell: layout, toolbar, Palette capsule

**Merge decisions that apply** (see the plan frame, `../phase-9-interface-redesign.md`): D6 (the capsule cannot be hidden; the View menu switches collapsed and expanded).

Contract note: this task runs after Task 7, not only after Tasks 1 and 2: it calls `api.getLayout`/`putLayout`/`deleteLayout` and the type `ProjectLayout`, which Task 7 adds, and it uses Task 7's `nextIndex` (`src/design/SegmentedControl.tsx`) for the capsule's arrow keys. Both tasks also edit `App.tsx` and `App.test.tsx`.
Contract note: `PanelTabs.tsx` exports `PanelTab`, the dockview tab component of every group. Dockview gives each tab element `role="tab"` inside a `role="tablist"`; `PanelTab` renders the panel title only, so the title is the tab's accessible name (the coordinator's requirement). The segmented-control look of a group with more panels and the plain title of a group with one panel are CSS on dockview's own tab strip (`.shell .dv-tabs-container`), so tabs stay draggable (PanelHeader.md).
Contract note: `LayoutHandle` is `{ openPanel, togglePanel, isOpen, resetLayout }`. The View menu shows every panel with a check (open or closed) and toggles it (Menu.md: "a check column for toggles"); the Palette's check means "expanded", and choosing it expands or collapses the Palette. Panel tabs have no close button: a panel closes from the View menu.
Contract note: the restored-layout rule "add every panel a saved layout does not name" (`missingPanelIds`) is deleted with the localStorage code. It was there for layouts of older builds; with it, a panel the user closed came back on every load.
Contract note (from the coordinator): the `components` map of `Layout.tsx` has entries for `files`, `console` and `runs` from this task on. Tasks 9 and 10 build the Files panel and the Console; until then `files` shows the existing `UnplacedTray` (it still places files that have no node) and `console` shows the empty state "No run log to show."; `runs` keeps today's `RunMonitor` until Task 10. Task 9 and Task 10 replace these lines.
Contract note (from the coordinator): one module, `src/shell/shortcuts.ts`, holds the R19 results as constants: `ALL_PROJECTS_KEY` and `MARKDOWN_TOGGLE_KEY`, each `{ modifier: 'primary' | 'alt'; key; shift: boolean; label: string }`, with `matchesKey(event, shortcut)`. Both start in the primary form; the probe (Step 11) changes a constant to its Alt form when a browser keeps the key. Task 11 reads `MARKDOWN_TOGGLE_KEY`, Task 13 `ALL_PROJECTS_KEY`.
Contract note: the shell uses the shared classes of Task 1 (`.wc-icon-btn`, `.wc-menu`, `.wc-menu-item`, `.wc-float`, `.wc-dot`); it adds only their placement (the View menu under its button).

**Agent:** frontend-developer.

**Files:**
- Modify: `frontend/src/shell/layout.ts` (rewrite), `frontend/src/shell/Layout.tsx` (rewrite), `frontend/src/shell/ViewMenu.tsx` (rewrite)
- Create: `frontend/src/shell/dockLayout.ts`, `frontend/src/shell/useLayoutPersistence.ts`, `frontend/src/shell/PanelTabs.tsx`, `frontend/src/shell/ConnectionState.tsx`, `frontend/src/shell/shortcuts.ts`
- Modify: `frontend/src/store/shellStore.ts:1-38`, `frontend/src/store/canvasStore.ts:5` (export `Connection`)
- Create: `frontend/src/canvas/palette.ts`, `frontend/src/canvas/PaletteCapsule.tsx`
- Modify: `frontend/src/canvas/Palette.tsx` (rewrite), `frontend/src/canvas/Canvas.tsx:1-48, 153-180, 396-425`
- Modify: `frontend/src/history/HistoryControls.tsx:1-10, 94-114`
- Modify: `frontend/src/App.tsx:1-28, 218-237`
- Modify: `frontend/src/app.css` (section "App shell" replaced; the palette rules in section "Panels"; `.minimized-tray`; the `.undrawable-edges` comment)
- Modify: `frontend/e2e/happy-path.spec.ts:1-37, 42-45, 63-89, 150-175`
- Modify: `.docs/plans/phase-9-interface-redesign.md` (the R19 probe result, Step 11)
- Test: `frontend/src/shell/layout.test.ts` (rewrite), `frontend/src/shell/useLayoutPersistence.test.ts` (new), `frontend/src/shell/ViewMenu.test.tsx` (rewrite), `frontend/src/shell/shortcuts.test.ts` (new), `frontend/src/canvas/PaletteCapsule.test.tsx` (new), `frontend/src/App.test.tsx`

**Interfaces:**
- Consumes: Task 1 (`.wc-icon-btn`, `.wc-menu`, `.wc-menu-item`, `.wc-check`, `.wc-menu-sep`, `.wc-float`, `.wc-dot`, `.visually-hidden`, `lucide-react`, the `.shell .wocai-dock` theme class); Task 2 (`GET/PUT/DELETE /me/layouts/{project}`, `ProjectLayout.palette`); Task 7 (`api.getLayout`, `api.putLayout`, `api.deleteLayout`, `ProjectLayout`, `nextIndex`).
- Produces: `src/shell/layout.ts` `PanelId = 'palette' | 'inspector' | 'assistant' | 'files' | 'console' | 'runs' | 'environment' | 'history'`, `PANEL_IDS`, `PANEL_LABELS`, `DEFAULT_PLACEMENTS` (build order assistant → files → inspector → console → runs, environment, history; no palette), `PALETTE_PLACEMENT`, `placementOf(id)`, `defaultSizes(width)`, `canvasMinimumWidth`, `resolvePosition`, `isCompatibleLayout`; `src/shell/useLayoutPersistence.ts` `useLayoutPersistence(projectId, api): { ready; reset() }`, `LAYOUT_SAVE_DEBOUNCE_MS = 500`; `src/shell/dockLayout.ts` `presentIds`, `addPlacement`, `applyConstraints`, `buildDefaultLayout`, `finishLayout`, `restoreLayout`; `src/store/shellStore.ts` `paletteMode`, `setPaletteMode`, `PaletteMode`, `canvasCenter`, `setCanvasCenter`; `src/shell/ViewMenu.tsx` with "Reset layout"; `src/shell/PanelTabs.tsx` `PanelTab`; `src/canvas/palette.ts` `PALETTE_ITEMS`, `PaletteKind`, `CHILD_OFFSET`, `startPaletteDrag`, `selectedAgentOf`, `reasonFor`, `usePaletteActions`; `src/canvas/PaletteCapsule.tsx` `PaletteCapsule`; the toolbar button `data-testid="project-switcher-button"` (no handler until Task 13); `src/shell/shortcuts.ts` `ShortcutKey`, `ALL_PROJECTS_KEY`, `MARKDOWN_TOGGLE_KEY`, `isMac`, `shortcutLabel`, `matchesKey`, with the R19 probe result in the two constants.

- [ ] **Step 1: Write the failing tests**

`frontend/src/shell/layout.test.ts` (replace the whole file):

```ts
import { describe, expect, it } from 'vitest'
import type { SerializedDockview } from 'dockview-react'

import {
  CANVAS_MIN_WIDTH,
  CANVAS_PANEL_ID,
  DEFAULT_PLACEMENTS,
  DOCKVIEW_GROUP_MIN_WIDTH,
  PALETTE_PLACEMENT,
  PANEL_IDS,
  PANEL_LABELS,
  canvasMinimumWidth,
  defaultSizes,
  isCompatibleLayout,
  placementOf,
  resolvePosition,
} from './layout.ts'

function layout(ids: string[]): SerializedDockview {
  return {
    grid: { root: { type: 'branch', data: [] } as never, height: 0, width: 0, orientation: 'HORIZONTAL' as never },
    panels: Object.fromEntries(ids.map((id) => [id, { contentComponent: id }])) as never,
  }
}

describe('the default layout (SPEC §4, Workspace.md)', () => {
  it('is built in this order, and the Palette is not in it (collapsed: the capsule)', () => {
    expect(DEFAULT_PLACEMENTS.map((p) => p.id)).toEqual([
      'assistant',
      'files',
      'inspector',
      'console',
      'runs',
      'environment',
      'history',
    ])
  })

  it('puts the Assistant at the right edge, Files under the canvas, the Inspector left of the canvas', () => {
    expect(resolvePosition(placementOf('assistant'), new Set([CANVAS_PANEL_ID]))).toEqual({ direction: 'right' })
    expect(placementOf('assistant')).toMatchObject({ kind: 'split', initialWidth: 340 })
    expect(placementOf('files')).toMatchObject({ direction: 'below', referencePanel: CANVAS_PANEL_ID, initialHeight: 280 })
    expect(placementOf('inspector')).toMatchObject({ direction: 'left', referencePanel: CANVAS_PANEL_ID, initialWidth: 248 })
  })

  it('puts the Console right of Files, and Runs, Environment and History in its group', () => {
    expect(placementOf('console')).toMatchObject({ kind: 'split', direction: 'right', referencePanel: 'files' })
    for (const id of ['runs', 'environment', 'history'] as const) {
      expect(placementOf(id)).toMatchObject({ kind: 'group', referencePanel: 'console' })
    }
  })

  it('docks the expanded Palette left of the canvas, so it sits right of the Inspector (R21)', () => {
    expect(PALETTE_PLACEMENT).toMatchObject({ id: 'palette', kind: 'split', direction: 'left', referencePanel: CANVAS_PANEL_ID })
    expect(placementOf('palette')).toBe(PALETTE_PLACEMENT)
  })

  it('names every panel for the View menu, and knows a placement for each', () => {
    expect(PANEL_IDS).toEqual(['palette', 'inspector', 'assistant', 'files', 'console', 'runs', 'environment', 'history'])
    for (const id of PANEL_IDS) {
      expect(PANEL_LABELS[id]).toBeTruthy()
      expect(placementOf(id).id).toBe(id)
    }
  })
})

describe('resolvePosition', () => {
  it('docks against the reference when it is present, else at the grid edge', () => {
    expect(resolvePosition(placementOf('files'), new Set([CANVAS_PANEL_ID]))).toEqual({
      direction: 'below',
      referencePanel: CANVAS_PANEL_ID,
    })
    expect(resolvePosition(placementOf('files'), new Set())).toEqual({ direction: 'below' })
  })

  it('joins the group when its reference is present, else docks at the bottom edge', () => {
    expect(resolvePosition(placementOf('runs'), new Set(['console']))).toEqual({ direction: 'within', referencePanel: 'console' })
    expect(resolvePosition(placementOf('runs'), new Set())).toEqual({ direction: 'below' })
  })

  it('resolves every default placement against a fresh shell', () => {
    const present = new Set<string>([CANVAS_PANEL_ID])
    for (const placement of DEFAULT_PLACEMENTS) {
      expect(resolvePosition(placement, present).direction).toBeTruthy()
      present.add(placement.id)
    }
  })
})

describe('defaultSizes', () => {
  it('gives the Inspector 248, the Assistant 340 and the canvas the rest; Files 3/5 of the width under them, 280 high', () => {
    expect(defaultSizes(1600)).toEqual({ inspector: 248, canvas: 1012, assistant: 340, filesWidth: 756, filesHeight: 280 })
  })

  it('narrows the side panels toward their floors before the canvas goes under its own', () => {
    expect(defaultSizes(1024)).toEqual({ inspector: 228, canvas: CANVAS_MIN_WIDTH, assistant: 316, filesWidth: 425, filesHeight: 280 })
  })

  it('on a shell too narrow for the canvas floor, puts the side panels at their floors', () => {
    expect(defaultSizes(900)).toMatchObject({ inspector: 200, canvas: 420, assistant: 280 })
  })
})

describe('canvasMinimumWidth', () => {
  const sides = new Set(['inspector', 'assistant'])

  it('holds the canvas at 480 px while the shell has room beside the open side panels', () => {
    expect(canvasMinimumWidth(1600, sides)).toBe(CANVAS_MIN_WIDTH)
    expect(canvasMinimumWidth(960, sides)).toBe(CANVAS_MIN_WIDTH)
  })

  it("drops to dockview's own floor when 480 px would push the Assistant off the shell", () => {
    expect(canvasMinimumWidth(959, sides)).toBe(DOCKVIEW_GROUP_MIN_WIDTH)
  })

  it('counts the expanded Palette among the side panels', () => {
    expect(canvasMinimumWidth(1100, new Set([...sides, 'palette']))).toBe(DOCKVIEW_GROUP_MIN_WIDTH)
    expect(canvasMinimumWidth(1120, new Set([...sides, 'palette']))).toBe(CANVAS_MIN_WIDTH)
  })
})

describe('isCompatibleLayout', () => {
  it('accepts a layout that names the canvas and only known panels', () => {
    expect(isCompatibleLayout(layout([CANVAS_PANEL_ID, 'files', 'console', 'palette']))).toBe(true)
  })

  it('refuses a layout that names a panel this build does not know', () => {
    expect(isCompatibleLayout(layout([CANVAS_PANEL_ID, 'unplaced']))).toBe(false)
  })

  it('refuses a layout with no canvas, and anything that is not a dockview layout', () => {
    expect(isCompatibleLayout(layout(['files', 'inspector']))).toBe(false)
    for (const value of [null, 'a string', {}, { grid: {} }, { panels: {} }]) expect(isCompatibleLayout(value)).toBe(false)
  })
})
```

`frontend/src/shell/useLayoutPersistence.test.ts` (new; RF4 is the "loading" group):

```ts
import { act, renderHook, waitFor } from '@testing-library/react'
import type { DockviewApi } from 'dockview-react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { ProjectLayout } from '../api/userTypes'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'
import { CANVAS_PANEL_ID, DEFAULT_PLACEMENTS } from './layout.ts'
import { LAYOUT_SAVE_DEBOUNCE_MS, useLayoutPersistence } from './useLayoutPersistence'

const SAVED: Record<string, unknown> = {
  grid: { root: { type: 'branch', data: [] }, height: 900, width: 1600, orientation: 'HORIZONTAL' },
  panels: {
    canvas: { id: 'canvas', contentComponent: 'canvas' },
    inspector: { id: 'inspector', contentComponent: 'inspector' },
    palette: { id: 'palette', contentComponent: 'palette' },
  },
}

const DEFAULT_IDS = [CANVAS_PANEL_ID, ...DEFAULT_PLACEMENTS.map((p) => p.id)]

/** The parts of a DockviewApi the hook and `dockLayout.ts` use. */
function fakeDock() {
  const panels = new Map<string, ReturnType<typeof makePanel>>()
  const listeners = new Set<() => void>()
  function makePanel(id: string) {
    return {
      id,
      api: { setActive: vi.fn(), close: vi.fn(() => panels.delete(id)) },
      group: {
        api: { setSize: vi.fn(), setConstraints: vi.fn() },
        header: { hidden: false },
        locked: false as boolean | string,
        minimumWidth: 0,
      },
    }
  }
  const raw = {
    width: 1600,
    height: 900,
    get panels() {
      return [...panels.values()]
    },
    addPanel: vi.fn((options: { id: string }) => {
      const panel = makePanel(options.id)
      panels.set(options.id, panel)
      return panel
    }),
    getPanel: (id: string) => panels.get(id),
    clear: vi.fn(() => panels.clear()),
    fromJSON: vi.fn((data: { panels: Record<string, unknown> }) => {
      for (const id of Object.keys(data.panels)) panels.set(id, makePanel(id))
    }),
    toJSON: vi.fn((): Record<string, unknown> => SAVED),
    onDidLayoutChange: (listener: () => void) => {
      listeners.add(listener)
      return { dispose: () => listeners.delete(listener) }
    },
  }
  return { dock: raw as unknown as DockviewApi, raw, panels, changeLayout: () => listeners.forEach((l) => l()) }
}

async function mount(dock: DockviewApi) {
  const hook = renderHook(() => useLayoutPersistence('demo', dock))
  await waitFor(() => expect(hook.result.current.ready).toBe(true))
  return hook
}

const saved = (layout: ProjectLayout | null) => vi.spyOn(api, 'getLayout').mockResolvedValue({ layout })

beforeEach(() => {
  useShellStore.setState({ paletteMode: 'collapsed' })
  useToastStore.getState().reset()
  vi.spyOn(api, 'putLayout').mockResolvedValue(undefined)
  vi.spyOn(api, 'deleteLayout').mockResolvedValue(undefined)
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('useLayoutPersistence: loading (RF4)', () => {
  it('opens the saved layout of this user and project, with its Palette mode', async () => {
    saved({ dockview: SAVED, palette: 'expanded' })
    const { dock, raw, panels } = fakeDock()
    await mount(dock)
    expect(api.getLayout).toHaveBeenCalledWith('demo')
    expect(raw.fromJSON).toHaveBeenCalledWith(SAVED)
    expect(raw.addPanel).not.toHaveBeenCalled()
    expect(useShellStore.getState().paletteMode).toBe('expanded')
    // The canvas card has no tab, and nothing docks into its group.
    expect(panels.get(CANVAS_PANEL_ID)?.group.header.hidden).toBe(true)
    expect(panels.get(CANVAS_PANEL_ID)?.group.locked).toBe('no-drop-target')
  })

  it('opens the default layout when nothing is saved: no Palette panel, the Palette collapsed', async () => {
    saved(null)
    const { dock, raw, panels } = fakeDock()
    await mount(dock)
    expect(raw.addPanel.mock.calls.map(([options]) => options.id)).toEqual(DEFAULT_IDS)
    expect(panels.has('palette')).toBe(false)
    expect(useShellStore.getState().paletteMode).toBe('collapsed')
  })

  it('opens the default layout when dockview refuses the saved one, and does not crash', async () => {
    saved({ dockview: SAVED, palette: 'expanded' })
    const { dock, raw, panels } = fakeDock()
    raw.fromJSON.mockImplementation(() => {
      throw new Error('Invalid grid')
    })
    await mount(dock)
    expect([...panels.keys()]).toEqual(DEFAULT_IDS)
    expect(useShellStore.getState().paletteMode).toBe('collapsed')
  })

  it('never gives dockview a value that is not a dockview layout (a hand-edited file)', async () => {
    saved({ dockview: { grid: 'nonsense' }, palette: 'expanded' })
    const { dock, raw, panels } = fakeDock()
    await mount(dock)
    expect(raw.fromJSON).not.toHaveBeenCalled()
    expect([...panels.keys()]).toEqual(DEFAULT_IDS)
    expect(useShellStore.getState().paletteMode).toBe('collapsed')
  })

  it('opens the default layout when the server cannot read the saved one', async () => {
    vi.spyOn(api, 'getLayout').mockRejectedValue(new ApiError(500, 'internal', 'The layout file is not valid.'))
    const { dock, panels } = fakeDock()
    await mount(dock)
    expect([...panels.keys()]).toEqual(DEFAULT_IDS)
  })
})

describe('useLayoutPersistence: saving', () => {
  it('saves 500 ms after the last change, with the Palette mode', async () => {
    saved(null)
    const { dock, raw, changeLayout } = fakeDock()
    await mount(dock)
    vi.useFakeTimers()
    const moved = { ...SAVED, grid: { width: 1500 } }
    raw.toJSON.mockReturnValue(moved)
    changeLayout()
    vi.advanceTimersByTime(LAYOUT_SAVE_DEBOUNCE_MS - 1)
    changeLayout()
    vi.advanceTimersByTime(LAYOUT_SAVE_DEBOUNCE_MS - 1)
    expect(api.putLayout).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1)
    expect(api.putLayout).toHaveBeenCalledTimes(1)
    expect(api.putLayout).toHaveBeenCalledWith('demo', { dockview: moved, palette: 'collapsed' })
  })

  it('saves when the Palette mode changes', async () => {
    saved(null)
    const { dock } = fakeDock()
    await mount(dock)
    vi.useFakeTimers()
    act(() => useShellStore.getState().setPaletteMode('expanded'))
    vi.advanceTimersByTime(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(api.putLayout).toHaveBeenCalledWith('demo', { dockview: SAVED, palette: 'expanded' })
  })

  it('does not save a layout equal to the one the server has', async () => {
    saved({ dockview: SAVED, palette: 'collapsed' })
    const { dock, changeLayout } = fakeDock()
    await mount(dock)
    vi.useFakeTimers()
    changeLayout()
    vi.advanceTimersByTime(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(api.putLayout).not.toHaveBeenCalled()
  })

  it('saves a waiting change at once when the shell goes away', async () => {
    saved(null)
    const { dock, raw, changeLayout } = fakeDock()
    const hook = await mount(dock)
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1400 } })
    changeLayout()
    hook.unmount()
    expect(api.putLayout).toHaveBeenCalledTimes(1)
  })

  it('says so in a toast when a save fails', async () => {
    saved(null)
    vi.mocked(api.putLayout).mockRejectedValue(new ApiError(413, 'layout_too_large', 'The layout is too large.'))
    const { dock, raw, changeLayout } = fakeDock()
    await mount(dock)
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1300 } })
    changeLayout()
    vi.advanceTimersByTime(LAYOUT_SAVE_DEBOUNCE_MS)
    vi.useRealTimers()
    await waitFor(() =>
      expect(useToastStore.getState().toasts.map((t) => t.message)).toEqual([
        'Wocai could not keep the layout: The layout is too large.',
      ]),
    )
  })
})

describe('useLayoutPersistence: reset', () => {
  it('forgets the saved layout and opens the default, with the Palette collapsed', async () => {
    saved({ dockview: SAVED, palette: 'expanded' })
    const { dock, panels } = fakeDock()
    const hook = await mount(dock)
    await act(() => hook.result.current.reset())
    expect(api.deleteLayout).toHaveBeenCalledWith('demo')
    expect([...panels.keys()]).toEqual(DEFAULT_IDS)
    expect(useShellStore.getState().paletteMode).toBe('collapsed')
  })
})
```

`frontend/src/shell/ViewMenu.test.tsx` (replace the whole file):

```tsx
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { createRef } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { PanelId } from './layout.ts'
import type { LayoutHandle } from './Layout.tsx'
import { ViewMenu } from './ViewMenu'

afterEach(cleanup)

function renderMenu(open: PanelId[] = ['inspector', 'assistant', 'files', 'console', 'runs', 'environment', 'history']) {
  const layout = createRef<LayoutHandle>()
  const handle: LayoutHandle = {
    openPanel: vi.fn(),
    togglePanel: vi.fn(),
    isOpen: (id) => open.includes(id),
    resetLayout: vi.fn(async () => {}),
  }
  ;(layout as { current: LayoutHandle | null }).current = handle
  render(
    <>
      <ViewMenu layout={layout} />
      <p>outside</p>
    </>,
  )
  return { handle, button: screen.getByRole('button', { name: 'View' }) }
}

describe('ViewMenu', () => {
  it('lists every panel with a check for the open ones, then Reset layout', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    const items = screen.getAllByRole('menuitemcheckbox')
    expect(items.map((item) => [item.textContent, item.getAttribute('aria-checked')])).toEqual([
      ['Palette', 'false'],
      ['Inspector', 'true'],
      ['Assistant', 'true'],
      ['Files', 'true'],
      ['Console', 'true'],
      ['Runs', 'true'],
      ['Environment', 'true'],
      ['History', 'true'],
    ])
    expect(screen.getByRole('menuitem', { name: 'Reset layout' })).toBeTruthy()
    expect(document.activeElement).toBe(items[0])
  })

  it('choosing a panel toggles it, closes the menu and gives focus back to View', () => {
    const { handle, button } = renderMenu()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'History' }))
    expect(handle.togglePanel).toHaveBeenCalledWith('history')
    expect(screen.queryByRole('menu')).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('Reset layout resets the layout', () => {
    const { handle, button } = renderMenu()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Reset layout' }))
    expect(handle.resetLayout).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('menu')).toBeNull()
  })

  it('moves between items with the arrow keys, wrapping at both ends', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    const menu = screen.getByRole('menu')
    fireEvent.keyDown(menu, { key: 'ArrowUp' })
    expect(document.activeElement).toBe(screen.getByRole('menuitem', { name: 'Reset layout' }))
    fireEvent.keyDown(menu, { key: 'ArrowDown' })
    expect(document.activeElement).toBe(screen.getByRole('menuitemcheckbox', { name: 'Palette' }))
    fireEvent.keyDown(menu, { key: 'End' })
    expect(document.activeElement).toBe(screen.getByRole('menuitem', { name: 'Reset layout' }))
  })

  it('closes on Escape and gives focus back to View', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    expect(screen.queryByRole('menu')).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('closes on a press outside it, and stays open on a press inside', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    fireEvent.pointerDown(screen.getByRole('menuitemcheckbox', { name: 'Runs' }))
    expect(screen.getByRole('menu')).toBeTruthy()
    fireEvent.pointerDown(screen.getByText('outside'))
    expect(screen.queryByRole('menu')).toBeNull()
  })
})
```

`frontend/src/shell/shortcuts.test.ts` (new):

```ts
import { describe, expect, it } from 'vitest'

import { ALL_PROJECTS_KEY, MARKDOWN_TOGGLE_KEY, matchesKey, shortcutLabel, type ShortcutKey } from './shortcuts'

const PRIMARY_E: ShortcutKey = { modifier: 'primary', key: 'e', shift: false, label: 'Ctrl+E' }
const ALT_SHIFT_O: ShortcutKey = { modifier: 'alt', key: 'o', shift: true, label: 'Alt+Shift+O' }

const press = (over: Partial<{ code: string; metaKey: boolean; ctrlKey: boolean; shiftKey: boolean; altKey: boolean }>) => ({
  code: 'KeyE',
  metaKey: false,
  ctrlKey: false,
  shiftKey: false,
  altKey: false,
  ...over,
})

describe('matchesKey', () => {
  it('reads Ctrl on Windows and Linux, Cmd on macOS, and refuses any other modifier', () => {
    expect(matchesKey(press({ ctrlKey: true }), PRIMARY_E, false)).toBe(true)
    expect(matchesKey(press({ metaKey: true }), PRIMARY_E, true)).toBe(true)
    expect(matchesKey(press({ ctrlKey: true }), PRIMARY_E, true)).toBe(false)
    expect(matchesKey(press({ ctrlKey: true, shiftKey: true }), PRIMARY_E, false)).toBe(false)
    expect(matchesKey(press({ ctrlKey: true, altKey: true }), PRIMARY_E, false)).toBe(false)
    expect(matchesKey(press({}), PRIMARY_E, false)).toBe(false)
  })

  it('reads the physical key, so the Alt form matches on macOS too (Alt+O types a dead key there)', () => {
    expect(matchesKey(press({ code: 'KeyO', altKey: true, shiftKey: true }), ALT_SHIFT_O, true)).toBe(true)
    expect(matchesKey(press({ code: 'KeyO', altKey: true, shiftKey: true }), ALT_SHIFT_O, false)).toBe(true)
    expect(matchesKey(press({ code: 'KeyO', ctrlKey: true, shiftKey: true }), ALT_SHIFT_O, false)).toBe(false)
  })
})

describe('shortcutLabel', () => {
  it('writes a shortcut as the platform does', () => {
    expect(shortcutLabel('primary', 'e', false, true)).toBe('⌘E')
    expect(shortcutLabel('primary', 'e', false, false)).toBe('Ctrl+E')
    expect(shortcutLabel('primary', 'o', true, true)).toBe('⇧⌘O')
    expect(shortcutLabel('primary', 'o', true, false)).toBe('Ctrl+Shift+O')
    expect(shortcutLabel('alt', 'o', true, true)).toBe('⌥⇧O')
    expect(shortcutLabel('alt', 'o', true, false)).toBe('Alt+Shift+O')
  })
})

describe('the R19 keys', () => {
  it('are E and Shift+O, with Cmd/Ctrl or with Alt, each labelled for this platform', () => {
    expect(MARKDOWN_TOGGLE_KEY).toMatchObject({ key: 'e', shift: false })
    expect(ALL_PROJECTS_KEY).toMatchObject({ key: 'o', shift: true })
    for (const shortcut of [MARKDOWN_TOGGLE_KEY, ALL_PROJECTS_KEY]) {
      expect(shortcut.label).toBe(shortcutLabel(shortcut.modifier, shortcut.key, shortcut.shift))
    }
  })
})
```

`frontend/src/canvas/PaletteCapsule.test.tsx` (new):

```tsx
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { MutationResponse, NodeView } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { useShellStore } from '../store/shellStore'
import { PaletteCapsule } from './PaletteCapsule'

const AGENT: NodeView = {
  id: 'n-agent',
  type: 'agent',
  label: 'extractor',
  path: 'agents/extractor',
  position: { x: 100, y: 50 },
  parent: null,
  status: 'ok',
  description: null,
  pin: null,
  resolved_path: null,
  template_error: null,
}

// Only the parts of a mutation answer that the canvas store reads.
const DONE = { project: { id: 'demo', canvas: { nodes: [AGENT], edges: [] } } } as unknown as MutationResponse

beforeEach(() => {
  useCanvasStore.getState().reset()
  useShellStore.setState({ paletteMode: 'collapsed', canvasCenter: () => ({ x: 10, y: 20 }) })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const toolbar = () => screen.getByRole('toolbar', { name: 'Palette' })
const item = (name: string) => screen.getByRole('button', { name: new RegExp(`^${name}:`) })

describe('PaletteCapsule (Palette.md, collapsed)', () => {
  it('is one toolbar: Expand palette, then Input, Agent, Stage and Script, each named with its hint', () => {
    render(<PaletteCapsule projectId="demo" />)
    const buttons = within(toolbar()).getAllByRole('button')
    expect(buttons[0].getAttribute('aria-label')).toBe('Expand palette')
    expect(buttons.slice(1).map((b) => b.getAttribute('aria-label')?.split(':')[0])).toEqual([
      'Input',
      'Agent',
      'Stage',
      'Script',
    ])
    expect(item('Agent').getAttribute('aria-label')).toBe('Agent: Drag onto empty canvas.')
    for (const button of buttons) expect(button.getAttribute('title')).toBe(button.getAttribute('aria-label'))
  })

  it('is one Tab stop; the arrow keys, Home and End move the focus, wrapping', () => {
    render(<PaletteCapsule projectId="demo" />)
    const buttons = within(toolbar()).getAllByRole('button')
    expect(buttons.map((b) => b.tabIndex)).toEqual([0, -1, -1, -1, -1])
    buttons[0].focus()
    fireEvent.keyDown(buttons[0], { key: 'ArrowRight' })
    expect(document.activeElement).toBe(buttons[1])
    fireEvent.keyDown(buttons[1], { key: 'End' })
    expect(document.activeElement).toBe(buttons[4])
    fireEvent.keyDown(buttons[4], { key: 'ArrowRight' })
    expect(document.activeElement).toBe(buttons[0])
    expect(buttons.map((b) => b.tabIndex)).toEqual([0, -1, -1, -1, -1])
  })

  it('Enter on Agent asks for a name and adds the agent at the canvas center', () => {
    vi.spyOn(window, 'prompt').mockReturnValue('extractor')
    const create = vi.spyOn(api, 'createAgent').mockResolvedValue(DONE)
    render(<PaletteCapsule projectId="demo" />)
    fireEvent.click(item('Agent'))
    expect(create).toHaveBeenCalledWith('demo', 'extractor', { x: 10, y: 20 })
  })

  it('with no agent selected, Stage and Script are disabled for Enter and say why (R21), and still drag', () => {
    const create = vi.spyOn(api, 'createStage')
    render(<PaletteCapsule projectId="demo" />)
    for (const name of ['Stage', 'Script']) {
      expect(item(name).getAttribute('aria-disabled')).toBe('true')
      expect(item(name).getAttribute('title')).toMatch(/select an agent first/)
      expect(item(name).getAttribute('draggable')).toBe('true')
    }
    fireEvent.click(item('Stage'))
    expect(create).not.toHaveBeenCalled()
  })

  it('with an agent selected, Stage and Script are added to it', () => {
    useCanvasStore.setState({ nodes: [AGENT], selectedNodeId: AGENT.id })
    const prompt = vi.spyOn(window, 'prompt')
    const stage = vi.spyOn(api, 'createStage').mockResolvedValue(DONE)
    const script = vi.spyOn(api, 'createScript').mockResolvedValue(DONE)
    render(<PaletteCapsule projectId="demo" />)
    expect(item('Stage').getAttribute('aria-disabled')).toBeNull()
    prompt.mockReturnValue('extract')
    fireEvent.click(item('Stage'))
    expect(stage).toHaveBeenCalledWith('demo', 'extractor', 'extract')
    prompt.mockReturnValue('tool')
    fireEvent.click(item('Script'))
    expect(script).toHaveBeenCalledWith('demo', 'agents/extractor/workspace', 'tool', { x: 300, y: 110 })
  })

  it('Input opens the file picker; the chosen files are imported with a node at the canvas center', () => {
    const click = vi.spyOn(HTMLInputElement.prototype, 'click').mockImplementation(() => {})
    const importFiles = vi.spyOn(api, 'importFiles').mockResolvedValue(DONE)
    render(<PaletteCapsule projectId="demo" />)
    fireEvent.click(item('Input'))
    expect(click).toHaveBeenCalledTimes(1)
    const file = new File(['a,b\n'], 'data.csv', { type: 'text/csv' })
    fireEvent.change(screen.getByTestId('palette-files'), { target: { files: [file] } })
    expect(importFiles).toHaveBeenCalledWith('demo', [file], { x: 10, y: 20 })
  })

  it('Expand palette expands it', () => {
    render(<PaletteCapsule projectId="demo" />)
    fireEvent.click(screen.getByRole('button', { name: 'Expand palette' }))
    expect(useShellStore.getState().paletteMode).toBe('expanded')
  })

  it('a drag of Agent carries the object type for the canvas drop', () => {
    render(<PaletteCapsule projectId="demo" />)
    const setData = vi.fn()
    fireEvent.dragStart(item('Agent'), { dataTransfer: { setData, effectAllowed: 'none' } })
    expect(setData).toHaveBeenCalledWith('application/wocai-object', 'agent')
    expect(setData).toHaveBeenCalledWith('application/wocai-object-kind:agent', '')
  })
})
```

`frontend/src/App.test.tsx`:

- In `mockAppLoad()` add:

```ts
  vi.spyOn(api, 'getLayout').mockResolvedValue({ layout: null })
  vi.spyOn(api, 'putLayout').mockResolvedValue(undefined)
  vi.spyOn(api, 'deleteLayout').mockResolvedValue(undefined)
```

- Replace the first two tests (`'renders the canvas screen inside the dockview shell…'` and `'the View menu reopens a closed panel…'`) with:

```tsx
  it('renders the default layout: the toolbar, the canvas card with the Palette capsule, the panels around it', async () => {
    mockAppLoad()
    render(<App />)

    const project = await screen.findByTestId('project-switcher-button')
    expect(project.textContent).toBe('demo')
    for (const name of ['Projects', 'View', 'Settings', 'History']) expect(screen.getByRole('button', { name })).toBeTruthy()
    expect(screen.getByRole('button', { name: /^Undo/ })).toBeTruthy()

    await vi.waitFor(() => expect(screen.getByTestId('canvas')).toBeTruthy())
    expect(screen.getByRole('toolbar', { name: 'Palette' })).toBeTruthy()
    for (const name of ['Inspector', 'Assistant', 'Files', 'Console', 'Runs', 'Environment', 'History']) {
      expect(screen.getByRole('tab', { name })).toBeTruthy()
    }
    // The Palette is collapsed, and the canvas card has no tab of its own.
    expect(screen.queryByRole('tab', { name: 'Palette' })).toBeNull()
    expect(screen.queryByRole('tab', { name: 'Canvas' })).toBeNull()
    expect(api.getLayout).toHaveBeenCalledWith('demo')
  })

  it('the View menu closes and opens a panel, expands the Palette, and resets the layout', async () => {
    mockAppLoad()
    render(<App />)
    await screen.findByTestId('canvas')
    await screen.findByRole('tab', { name: 'Inspector' })
    const view = () => fireEvent.click(screen.getByRole('button', { name: 'View' }))

    view()
    expect(screen.getByRole('menuitemcheckbox', { name: 'Inspector' }).getAttribute('aria-checked')).toBe('true')
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'Inspector' }))
    await vi.waitFor(() => expect(screen.queryByRole('tab', { name: 'Inspector' })).toBeNull())

    view()
    expect(screen.getByRole('menuitemcheckbox', { name: 'Inspector' }).getAttribute('aria-checked')).toBe('false')
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'Inspector' }))
    await vi.waitFor(() => expect(screen.getByRole('tab', { name: 'Inspector' })).toBeTruthy())

    view()
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'Palette' }))
    await vi.waitFor(() => expect(screen.getByRole('tab', { name: 'Palette' })).toBeTruthy())
    expect(screen.queryByRole('toolbar', { name: 'Palette' })).toBeNull()

    view()
    fireEvent.click(screen.getByRole('menuitem', { name: 'Reset layout' }))
    await vi.waitFor(() => expect(api.deleteLayout).toHaveBeenCalledWith('demo'))
    await vi.waitFor(() => expect(screen.queryByRole('tab', { name: 'Palette' })).toBeNull())
    expect(screen.getByRole('toolbar', { name: 'Palette' })).toBeTruthy()
  })
```

- Replace every `{ name: '← Projects' }` with `{ name: 'Projects' }` (two tests).

- [ ] **Step 2: Run to see them fail**

Run: `cd frontend && npx vitest run src/shell src/canvas/PaletteCapsule.test.tsx src/App.test.tsx`
Expected: FAIL — `placementOf`, `PALETTE_PLACEMENT`, `defaultSizes` are not exported; `Cannot find module './useLayoutPersistence'`, `'./shortcuts'` and `'./PaletteCapsule'`; ViewMenu has no `menuitemcheckbox`; App has no `project-switcher-button` and still shows a Palette tab.

- [ ] **Step 3: Implement the layout model**

`frontend/src/shell/layout.ts` (replace the whole file):

```ts
import type { SerializedDockview } from 'dockview-react'

/**
 * Every panel the View menu lists (SPEC §4). The canvas is not one: it is
 * the fixed centre card of the shell, never closed, so never "opened". The
 * Palette is a panel only while it is expanded; collapsed, it is the capsule
 * on the canvas (`canvas/PaletteCapsule.tsx`).
 */
export type PanelId = 'palette' | 'inspector' | 'assistant' | 'files' | 'console' | 'runs' | 'environment' | 'history'

export const CANVAS_PANEL_ID = 'canvas'

/** The canvas panel's floor (Phase 7): a sash drag, a window resize or a
 *  reopened side panel may not squeeze the canvas under this, while the
 *  shell has room for it (`canvasMinimumWidth`). */
export const CANVAS_MIN_WIDTH = 480

/** Dockview's own floor for any group (`MINIMUM_DOCKVIEW_GROUP_PANEL_WIDTH`
 *  in dockview-core): the canvas's floor on a shell too narrow for
 *  `CANVAS_MIN_WIDTH`. */
export const DOCKVIEW_GROUP_MIN_WIDTH = 100

/** Files takes 3/5 of the width under the Inspector and the canvas; the
 *  Console group the rest (Workspace.md). */
export const FILES_SHARE = 3 / 5

export const PANEL_IDS: readonly PanelId[] = [
  'palette',
  'inspector',
  'assistant',
  'files',
  'console',
  'runs',
  'environment',
  'history',
]

export const PANEL_LABELS: Readonly<Record<PanelId, string>> = {
  palette: 'Palette',
  inspector: 'Inspector',
  assistant: 'Assistant',
  files: 'Files',
  console: 'Console',
  runs: 'Runs',
  environment: 'Environment',
  history: 'History',
}

/** What a placement can dock against: one of the panels, or the canvas. */
export type AnchorId = PanelId | typeof CANVAS_PANEL_ID

export type PlacementDirection = 'left' | 'right' | 'below'

export type DefaultPlacement =
  | {
      id: PanelId
      title: string
      kind: 'split'
      direction: PlacementDirection
      /** Absent: the placement docks at the grid's own edge (the Assistant). */
      referencePanel?: AnchorId
      /** The default size (`dockLayout.ts` applies it after every placement
       *  is in: dockview's own `initialWidth` is only a hint). */
      initialWidth?: number
      initialHeight?: number
      /** The floor a sash drag, a window resize or a later split may not
       *  push it below. */
      minimumWidth?: number
      minimumHeight?: number
    }
  | {
      id: PanelId
      title: string
      /** Joins `referencePanel`'s group as one more tab. */
      kind: 'group'
      referencePanel: AnchorId
    }

/**
 * The default layout (SPEC §4, Workspace.md), in the order it is built:
 * after the canvas, the Assistant at the right edge (full height); Files
 * below the canvas (so it spans the canvas column); the Inspector left of
 * the canvas (so Files spans under the Inspector too); the Console right of
 * Files; Runs, Environment and History in the Console's group. The Palette
 * is collapsed by default, so it is not here (`PALETTE_PLACEMENT`).
 */
export const DEFAULT_PLACEMENTS: readonly DefaultPlacement[] = [
  { id: 'assistant', title: 'Assistant', kind: 'split', direction: 'right', initialWidth: 340, minimumWidth: 280 },
  {
    id: 'files',
    title: 'Files',
    kind: 'split',
    direction: 'below',
    referencePanel: CANVAS_PANEL_ID,
    initialHeight: 280,
    minimumHeight: 160,
    minimumWidth: 320,
  },
  {
    id: 'inspector',
    title: 'Inspector',
    kind: 'split',
    direction: 'left',
    referencePanel: CANVAS_PANEL_ID,
    initialWidth: 248,
    minimumWidth: 200,
  },
  { id: 'console', title: 'Console', kind: 'split', direction: 'right', referencePanel: 'files', minimumWidth: 240 },
  { id: 'runs', title: 'Runs', kind: 'group', referencePanel: 'console' },
  { id: 'environment', title: 'Environment', kind: 'group', referencePanel: 'console' },
  { id: 'history', title: 'History', kind: 'group', referencePanel: 'console' },
]

/** The Palette, expanded (R21): left of the canvas, so right of the Inspector. */
export const PALETTE_PLACEMENT: DefaultPlacement = {
  id: 'palette',
  title: 'Palette',
  kind: 'split',
  direction: 'left',
  referencePanel: CANVAS_PANEL_ID,
  initialWidth: 200,
  minimumWidth: 160,
}

const PLACEMENTS: readonly DefaultPlacement[] = [PALETTE_PLACEMENT, ...DEFAULT_PLACEMENTS]

/** Where a panel goes when it opens: its default placement. */
export function placementOf(id: PanelId): DefaultPlacement {
  const placement = PLACEMENTS.find((candidate) => candidate.id === id)
  if (!placement) throw new Error(`no placement for panel ${id}`)
  return placement
}

function splitWidth(id: PanelId): { width: number; floor: number } {
  const placement = placementOf(id)
  if (placement.kind !== 'split' || placement.initialWidth === undefined) throw new Error(`${id} has no width`)
  return { width: placement.initialWidth, floor: placement.minimumWidth ?? placement.initialWidth }
}

export interface DefaultSizes {
  inspector: number
  canvas: number
  assistant: number
  filesWidth: number
  filesHeight: number
}

/**
 * The default sizes for a shell `totalWidth` wide: the Inspector and the
 * Assistant at their widths, the canvas the rest. When that leaves the
 * canvas under `CANVAS_MIN_WIDTH`, the two side panels give up the
 * difference, each in proportion to what it has above its floor and never
 * below it. Files takes `FILES_SHARE` of the width under the Inspector and
 * the canvas.
 */
export function defaultSizes(totalWidth: number): DefaultSizes {
  const sides = (['inspector', 'assistant'] as const).map((id) => {
    const { width, floor } = splitWidth(id)
    return { width, slack: width - floor }
  })
  const sideTotal = sides.reduce((sum, side) => sum + side.width, 0)
  const slack = sides.reduce((sum, side) => sum + side.slack, 0)
  const shortfall = Math.min(slack, Math.max(0, CANVAS_MIN_WIDTH - (totalWidth - sideTotal)))
  for (const side of sides) side.width -= slack === 0 ? 0 : Math.round((shortfall * side.slack) / slack)
  const [inspector, assistant] = sides.map((side) => side.width)
  const canvas = Math.max(0, totalWidth - inspector - assistant)
  const files = placementOf('files')
  return {
    inspector,
    canvas,
    assistant,
    filesWidth: Math.round((inspector + canvas) * FILES_SHARE),
    filesHeight: files.kind === 'split' ? (files.initialHeight ?? 0) : 0,
  }
}

/**
 * The canvas panel's floor for a shell `shellWidth` wide with the panels
 * `present`: `CANVAS_MIN_WIDTH` when it fits beside the floors of the open
 * panels in the canvas's row (Inspector, Assistant, an expanded Palette),
 * dockview's group floor otherwise — a floor that cannot be met would push
 * the Assistant off the shell.
 */
export function canvasMinimumWidth(shellWidth: number, present: ReadonlySet<string>): number {
  const sides = (['palette', 'inspector', 'assistant'] as const)
    .filter((id) => present.has(id))
    .reduce((sum, id) => sum + splitWidth(id).floor, 0)
  return shellWidth >= sides + CANVAS_MIN_WIDTH ? CANVAS_MIN_WIDTH : DOCKVIEW_GROUP_MIN_WIDTH
}

/** A dockview `AddPanelOptions.position`, as plain data. */
export interface PanelPosition {
  direction: 'left' | 'right' | 'below' | 'within'
  referencePanel?: string
}

/**
 * Where a placement docks, given the panel ids the shell holds now. Never
 * throws: a reference that is not there (closed, or not yet added) falls
 * back to the grid's own edge.
 */
export function resolvePosition(placement: DefaultPlacement, present: ReadonlySet<string>): PanelPosition {
  if (placement.kind === 'group') {
    return present.has(placement.referencePanel)
      ? { direction: 'within', referencePanel: placement.referencePanel }
      : { direction: 'below' }
  }
  if (placement.referencePanel && present.has(placement.referencePanel)) {
    return { direction: placement.direction, referencePanel: placement.referencePanel }
  }
  return { direction: placement.direction }
}

function hasContentComponent(value: unknown): value is { contentComponent?: unknown } {
  return typeof value === 'object' && value !== null
}

/**
 * Whether a saved value is a `SerializedDockview` this build can open: the
 * two fields dockview's `fromJSON` needs, the canvas panel present (a
 * layout with no canvas leaves no way to get one back), and no panel this
 * build does not register. Anything else opens the default layout (RF4).
 */
export function isCompatibleLayout(data: unknown): data is SerializedDockview {
  if (typeof data !== 'object' || data === null) return false
  const layout = data as Partial<SerializedDockview>
  if (!layout.grid || typeof layout.grid !== 'object' || typeof layout.panels !== 'object' || layout.panels === null) {
    return false
  }
  if (!(CANVAS_PANEL_ID in layout.panels)) return false
  const known = new Set<string>([CANVAS_PANEL_ID, ...PANEL_IDS])
  return Object.values(layout.panels).every(
    (panel) => hasContentComponent(panel) && known.has(String(panel.contentComponent ?? '')),
  )
}
```

`frontend/src/shell/dockLayout.ts` (new):

```ts
import type { DockviewApi } from 'dockview-react'

import type { ProjectLayout } from '../api/userTypes'
import { useShellStore } from '../store/shellStore'
import {
  CANVAS_PANEL_ID,
  DEFAULT_PLACEMENTS,
  PALETTE_PLACEMENT,
  canvasMinimumWidth,
  defaultSizes,
  isCompatibleLayout,
  resolvePosition,
  type DefaultPlacement,
} from './layout.ts'

/** The ids of the panels the shell holds now. */
export function presentIds(dock: DockviewApi): Set<string> {
  return new Set(dock.panels.map((panel) => panel.id))
}

/**
 * Adds one placement, docked where `resolvePosition` says. `inactive` matters
 * for a group placement: dockview makes a new panel its group's visible tab,
 * so the Console stays the tab that shows when Runs, Environment and History
 * join it.
 */
export function addPlacement(
  dock: DockviewApi,
  placement: DefaultPlacement,
  present: ReadonlySet<string>,
  inactive = false,
): void {
  dock.addPanel({
    id: placement.id,
    component: placement.id,
    title: placement.title,
    position: resolvePosition(placement, present),
    inactive,
    ...(placement.kind === 'split'
      ? {
          initialWidth: placement.initialWidth,
          initialHeight: placement.initialHeight,
          minimumWidth: placement.minimumWidth,
          minimumHeight: placement.minimumHeight,
        }
      : {}),
  })
}

/**
 * The floors of each group (TASK-059), the canvas's own included, which
 * depends on the shell's width: run again on every resize of the shell and
 * after a panel opens. True when the canvas's floor changed (dockview
 * applies a new floor only at its next layout). A group's constraints are
 * not in `toJSON`, so they are set after a restored layout too.
 */
export function applyConstraints(dock: DockviewApi, shellWidth = dock.width): boolean {
  const canvasGroup = dock.getPanel(CANVAS_PANEL_ID)?.group
  const floor = canvasMinimumWidth(shellWidth, presentIds(dock))
  const floorChanged = canvasGroup !== undefined && canvasGroup.minimumWidth !== floor
  canvasGroup?.api.setConstraints({ minimumWidth: floor })
  for (const placement of [PALETTE_PLACEMENT, ...DEFAULT_PLACEMENTS]) {
    if (placement.kind !== 'split') continue
    dock.getPanel(placement.id)?.group.api.setConstraints({
      minimumWidth: placement.minimumWidth,
      minimumHeight: placement.minimumHeight,
    })
  }
  return floorChanged
}

/** The default sizes, set once every default panel is in. Dockview resizes
 *  a group against a neighbour, so the order matters: the Assistant (the
 *  root split) first, then the Inspector (the canvas row), then Files. */
function applyDefaultSizes(dock: DockviewApi): void {
  const sizes = defaultSizes(dock.width)
  dock.getPanel('assistant')?.group.api.setSize({ width: sizes.assistant })
  dock.getPanel('inspector')?.group.api.setSize({ width: sizes.inspector })
  dock.getPanel('files')?.group.api.setSize({ width: sizes.filesWidth, height: sizes.filesHeight })
}

/** The default layout, built fresh: the canvas, then `DEFAULT_PLACEMENTS`. */
export function buildDefaultLayout(dock: DockviewApi): void {
  dock.addPanel({ id: CANVAS_PANEL_ID, component: CANVAS_PANEL_ID, title: 'Canvas' })
  const present = new Set<string>([CANVAS_PANEL_ID])
  for (const placement of DEFAULT_PLACEMENTS) {
    addPlacement(dock, placement, present, placement.kind === 'group')
    present.add(placement.id)
  }
  applyDefaultSizes(dock)
}

/** What every layout gets after it is built or restored: the floors, and
 *  the canvas as a card with no tab that nothing else docks into (SPEC §4). */
export function finishLayout(dock: DockviewApi): void {
  applyConstraints(dock)
  const canvas = dock.getPanel(CANVAS_PANEL_ID)
  if (!canvas) return
  canvas.group.locked = 'no-drop-target'
  canvas.group.header.hidden = true
}

/**
 * Opens `layout` (a user's saved layout of this project), or the default
 * layout when there is none or dockview cannot use it (RF4: a hand-edited
 * or corrupt file never crashes the shell). The Palette mode comes from the
 * saved layout only when its dockview part opened.
 */
export function restoreLayout(dock: DockviewApi, layout: ProjectLayout | null): void {
  dock.clear()
  if (layout && isCompatibleLayout(layout.dockview)) {
    try {
      dock.fromJSON(layout.dockview)
    } catch {
      dock.clear()
    }
  }
  const restored = dock.getPanel(CANVAS_PANEL_ID) !== undefined
  if (!restored) {
    dock.clear()
    buildDefaultLayout(dock)
  }
  useShellStore.getState().setPaletteMode(restored && layout ? layout.palette : 'collapsed')
  finishLayout(dock)
}
```

`frontend/src/shell/useLayoutPersistence.ts` (new):

```ts
import { useCallback, useEffect, useRef, useState } from 'react'
import type { DockviewApi } from 'dockview-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ProjectLayout } from '../api/userTypes'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'
import { restoreLayout } from './dockLayout'

export const LAYOUT_SAVE_DEBOUNCE_MS = 500

/**
 * The shell's layout, kept on the server for this user and project (R1,
 * `/me/layouts/{project}`): loaded when the shell is ready, saved 500 ms
 * after the last change (a panel moved, resized, opened or closed, or the
 * Palette mode changed), and saved at once if one is waiting when the shell
 * goes away. A layout equal to the last one sent is not sent again. A layout
 * the server cannot read, or dockview cannot use, opens the default layout
 * (RF4). `reset()` is "Reset layout": it forgets the saved layout and opens
 * the default.
 */
export function useLayoutPersistence(
  projectId: string,
  dock: DockviewApi | null,
): { ready: boolean; reset(): Promise<void> } {
  const [loaded, setLoaded] = useState<{ dock: DockviewApi; projectId: string } | null>(null)
  const ready = loaded !== null && loaded.dock === dock && loaded.projectId === projectId
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const lastSent = useRef<string | null>(null)
  const pushToast = useToastStore((s) => s.push)

  const snapshot = useCallback(
    (): ProjectLayout | null =>
      dock ? { dockview: { ...dock.toJSON() }, palette: useShellStore.getState().paletteMode } : null,
    [dock],
  )

  const saveNow = useCallback(() => {
    const layout = snapshot()
    if (!layout) return
    const text = JSON.stringify(layout)
    if (text === lastSent.current) return
    lastSent.current = text
    api.putLayout(projectId, layout).catch((failure: unknown) => {
      lastSent.current = null
      pushToast({ kind: 'error', message: `Wocai could not keep the layout: ${errorMessage(failure)}` })
    })
  }, [projectId, snapshot, pushToast])

  useEffect(() => {
    if (!dock) return
    let cancelled = false
    api
      .getLayout(projectId)
      .then(
        (view) => view.layout,
        () => null,
      )
      .then((layout) => {
        if (cancelled) return
        restoreLayout(dock, layout)
        lastSent.current = JSON.stringify(snapshot())
        setLoaded({ dock, projectId })
      })
    return () => {
      cancelled = true
    }
  }, [projectId, dock, snapshot])

  useEffect(() => {
    if (!dock || !ready) return
    const schedule = () => {
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => {
        timer.current = null
        saveNow()
      }, LAYOUT_SAVE_DEBOUNCE_MS)
    }
    const layoutChanges = dock.onDidLayoutChange(schedule)
    const paletteChanges = useShellStore.subscribe((state, previous) => {
      if (state.paletteMode !== previous.paletteMode) schedule()
    })
    return () => {
      layoutChanges.dispose()
      paletteChanges()
      if (timer.current) {
        clearTimeout(timer.current)
        timer.current = null
        saveNow()
      }
    }
  }, [dock, ready, saveNow])

  const reset = useCallback(async () => {
    if (!dock) return
    if (timer.current) {
      clearTimeout(timer.current)
      timer.current = null
    }
    try {
      await api.deleteLayout(projectId)
    } catch (failure) {
      pushToast({ kind: 'error', message: `Wocai could not forget the saved layout: ${errorMessage(failure)}` })
    }
    restoreLayout(dock, null)
    lastSent.current = JSON.stringify(snapshot())
  }, [projectId, dock, snapshot, pushToast])

  return { ready, reset }
}
```

`frontend/src/store/shellStore.ts` (replace the whole file):

```ts
import { create } from 'zustand'

import type { XY } from '../api/types'
import type { PanelId } from '../shell/layout.ts'

/** The script a "Run" button asked to start (Phase 8C). */
export interface ScriptRequest {
  agent: string
  path: string
}

/** The Palette: a capsule on the canvas, or a panel of the shell (Palette.md). */
export type PaletteMode = 'collapsed' | 'expanded'

/**
 * What a component the shell does not render directly (a canvas node, a
 * file window, a dialog, the Palette) can ask of it:
 *
 * - Open a shell panel. `Layout.tsx` sets the opener when dockview is ready
 *   and clears it when it unmounts; until then `openPanel` does nothing.
 * - Open the Run dialog of a script. `App.tsx` shows it once, over the shell
 *   and the file windows.
 * - The Palette mode, kept with the layout (`useLayoutPersistence`).
 * - The canvas center in flow coordinates, where Enter in the Palette adds
 *   an object (R21). `Canvas.tsx` sets it while it is mounted.
 */
interface ShellState {
  opener: ((id: PanelId) => void) | null
  setOpener: (opener: ((id: PanelId) => void) | null) => void
  openPanel: (id: PanelId) => void
  runScript: ScriptRequest | null
  openRunScript: (request: ScriptRequest) => void
  closeRunScript: () => void
  paletteMode: PaletteMode
  setPaletteMode: (mode: PaletteMode) => void
  canvasCenter: (() => XY) | null
  setCanvasCenter: (center: (() => XY) | null) => void
}

export const useShellStore = create<ShellState>((set, get) => ({
  opener: null,
  setOpener: (opener) => set({ opener }),
  openPanel: (id) => get().opener?.(id),
  runScript: null,
  openRunScript: (request) => set({ runScript: request }),
  closeRunScript: () => set({ runScript: null }),
  paletteMode: 'collapsed',
  setPaletteMode: (paletteMode) => set({ paletteMode }),
  canvasCenter: null,
  setCanvasCenter: (canvasCenter) => set({ canvasCenter }),
}))
```

`frontend/src/store/canvasStore.ts:5` becomes `export type Connection = 'closed' | 'connecting' | 'open'`.

- [ ] **Step 4: Implement the shell**

`frontend/src/shell/PanelTabs.tsx` (new):

```tsx
import type { IDockviewPanelHeaderProps } from 'dockview-react'

/**
 * The tab of every panel (PanelHeader.md): its title only. In a group with
 * more panels the tab strip is a segmented control; in a group with one
 * panel the tab is the panel's title (both in app.css, `.shell
 * .dv-tabs-container`). Tabs stay dockview's own, so they stay draggable. A
 * panel closes from the View menu, so a tab has no close button.
 */
export function PanelTab({ api }: IDockviewPanelHeaderProps) {
  return <span className="panel-tab">{api.title}</span>
}
```

`frontend/src/shell/shortcuts.ts` (new):

```ts
/**
 * Keyboard shortcuts that a browser can keep for itself (R19). The probe of
 * Task 8 (Step 11; the line under R19 in
 * .docs/plans/phase-9-interface-redesign.md) chose each key: the primary form
 * (Cmd on macOS, Ctrl elsewhere) where Chromium and Firefox both leave the
 * key to the page, else the Alt form.
 */
export interface ShortcutKey {
  /** 'primary': Cmd on macOS, Ctrl on Windows and Linux. 'alt': Alt (Option on macOS). */
  modifier: 'primary' | 'alt'
  key: 'e' | 'o'
  shift: boolean
  /** As the platform writes it: "⌘E", "Ctrl+E", "⌥⇧O", "Alt+Shift+O". */
  label: string
}

export function isMac(platform: string = navigator.platform): boolean {
  return /Mac|iPhone|iPad/.test(platform)
}

export function shortcutLabel(
  modifier: ShortcutKey['modifier'],
  key: ShortcutKey['key'],
  shift: boolean,
  mac: boolean = isMac(),
): string {
  const letter = key.toUpperCase()
  if (mac) return `${modifier === 'alt' ? '⌥' : ''}${shift ? '⇧' : ''}${modifier === 'primary' ? '⌘' : ''}${letter}`
  return [modifier === 'primary' ? 'Ctrl' : 'Alt', shift ? 'Shift' : null, letter].filter(Boolean).join('+')
}

function shortcut(modifier: ShortcutKey['modifier'], key: ShortcutKey['key'], shift: boolean): ShortcutKey {
  return { modifier, key, shift, label: shortcutLabel(modifier, key, shift) }
}

/** "All projects…" in the project switcher (Task 13). */
export const ALL_PROJECTS_KEY: ShortcutKey = shortcut('primary', 'o', true)

/** The raw or the rendered view of a Markdown file window (Task 11). */
export const MARKDOWN_TOGGLE_KEY: ShortcutKey = shortcut('primary', 'e', false)

interface KeyPress {
  code: string
  metaKey: boolean
  ctrlKey: boolean
  shiftKey: boolean
  altKey: boolean
}

/** True when `event` is `shortcut`, with no other modifier held. It reads
 *  `event.code`, the physical key: with Alt, macOS types a dead key. */
export function matchesKey(event: KeyPress, shortcut: ShortcutKey, mac: boolean = isMac()): boolean {
  const primary = mac ? event.metaKey : event.ctrlKey
  const other = mac ? event.ctrlKey : event.metaKey
  const wantsPrimary = shortcut.modifier === 'primary'
  return (
    event.code === `Key${shortcut.key.toUpperCase()}` &&
    primary === wantsPrimary &&
    event.altKey === !wantsPrimary &&
    !other &&
    event.shiftKey === shortcut.shift
  )
}
```

`frontend/src/shell/ConnectionState.tsx` (new):

```tsx
import type { Connection } from '../store/canvasStore'

const WORDS: Readonly<Record<Connection, string | null>> = {
  open: null,
  connecting: 'Connecting',
  closed: 'Offline · reconnecting',
}

/** The socket state in the toolbar (Toolbar.md): connected is a green dot
 *  only, with "Connected" as its tooltip; any other state is an amber dot
 *  and the word. */
export function ConnectionState({ connection }: { connection: Connection }) {
  const word = WORDS[connection]
  return (
    <span className={`conn conn-${connection}`} role="status" title={word ?? 'Connected'}>
      <span className={`wc-dot ${connection === 'open' ? 'success' : 'warning'}`} aria-hidden="true" />
      {word ?? <span className="visually-hidden">Connected</span>}
    </span>
  )
}
```

`frontend/src/shell/Layout.tsx` (replace the whole file; the `DOCK_THEME` of Task 1 stays):

```tsx
import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react'
import { DockviewReact, type DockviewApi, type DockviewTheme, type IDockviewPanelProps } from 'dockview-react'
import 'dockview-react/dist/styles/dockview.css'

import { AssistantPanel } from '../assistant/AssistantPanel'
import { Canvas } from '../canvas/Canvas'
import { Palette } from '../canvas/Palette'
import { UnplacedTray } from '../canvas/UnplacedTray'
import { EnvironmentPanel } from '../environment/EnvironmentPanel'
import { HistoryPanel } from '../history/HistoryPanel'
import { Inspector } from '../inspector/Inspector'
import { RunMonitor } from '../runs/RunMonitor'
import type { SectionId } from '../settings/SettingsSheet'
import { useShellStore } from '../store/shellStore'
import { addPlacement, applyConstraints, presentIds } from './dockLayout'
import { CANVAS_PANEL_ID, PALETTE_PLACEMENT, placementOf, type PanelId } from './layout.ts'
import { PanelTab } from './PanelTabs'
import { useLayoutPersistence } from './useLayoutPersistence'

export interface LayoutHandle {
  /** Opens a panel in its default place, or brings it to the front. The
   *  Palette: expands it. */
  openPanel: (id: PanelId) => void
  /** The View menu: closes an open panel, opens a closed one. The Palette:
   *  switches between the panel and the capsule. */
  togglePanel: (id: PanelId) => void
  /** Open now; for the Palette, expanded now. */
  isOpen: (id: PanelId) => boolean
  /** "Reset layout": forgets the saved layout and opens the default. */
  resetLayout: () => Promise<void>
}

interface LayoutProps {
  projectId: string
  onOpenSettings: (section?: SectionId) => void
}

/** The shell's dockview theme (Phase 9): dockview's light theme supplies the
 *  values that are not colours; `.shell .wocai-dock` in app.css sets every
 *  colour from a token, so the shell follows the user's appearance. `gap`
 *  is `--space-2` (4 px), the space between panel cards (Workspace.md). */
const DOCK_THEME: DockviewTheme = { name: 'wocai', className: 'dockview-theme-light wocai-dock', gap: 4 }

/**
 * The dockview shell (SPEC §4): the canvas is the fixed centre card; every
 * other panel can be resized, moved and closed; the layout is kept per user
 * and project on the server (`useLayoutPersistence`). A component is
 * registered once for each panel id and reads `projectId`/`onOpenSettings`
 * from this closure.
 */
export const Layout = forwardRef<LayoutHandle, LayoutProps>(function Layout({ projectId, onOpenSettings }, ref) {
  const [dock, setDock] = useState<DockviewApi | null>(null)
  const shellRef = useRef<HTMLDivElement>(null)
  const { ready, reset } = useLayoutPersistence(projectId, dock)
  const paletteMode = useShellStore((s) => s.paletteMode)
  const setPaletteMode = useShellStore((s) => s.setPaletteMode)
  const setOpener = useShellStore((s) => s.setOpener)

  // The canvas's floor depends on the shell's width (`canvasMinimumWidth`):
  // set again whenever the shell is resized.
  useEffect(() => {
    const shell = shellRef.current
    if (!shell || !dock) return
    const observer = new ResizeObserver((entries) => {
      const box = entries[0]?.contentRect
      if (!box) return
      // The observed size, not `dock.width`: dockview may not have taken the
      // new size yet. A changed floor is laid out at once, forced.
      if (applyConstraints(dock, box.width)) dock.layout(box.width, box.height, true)
    })
    observer.observe(shell)
    return () => observer.disconnect()
  }, [dock])

  const components = useMemo<Record<string, React.FunctionComponent<IDockviewPanelProps>>>(
    () => ({
      [CANVAS_PANEL_ID]: () => <Canvas projectId={projectId} />,
      palette: () => <Palette projectId={projectId} />,
      inspector: () => <Inspector projectId={projectId} onOpenSettings={onOpenSettings} />,
      assistant: () => <AssistantPanel projectId={projectId} onOpenSettings={onOpenSettings} />,
      files: () => <UnplacedTray />,
      console: () => <p className="panel-empty">No run log to show.</p>,
      runs: () => <RunMonitor projectId={projectId} />,
      environment: () => <EnvironmentPanel projectId={projectId} />,
      history: () => <HistoryPanel />,
    }),
    [projectId, onOpenSettings],
  )

  // The Palette's mode decides whether its panel is in the shell (R21).
  useEffect(() => {
    if (!dock || !ready) return
    const panel = dock.getPanel('palette')
    if (paletteMode === 'expanded' && !panel) {
      addPlacement(dock, PALETTE_PLACEMENT, presentIds(dock))
      applyConstraints(dock)
    } else if (paletteMode === 'collapsed' && panel) {
      panel.api.close()
    }
  }, [dock, ready, paletteMode])

  const openPanel = useCallback(
    (id: PanelId) => {
      if (id === 'palette') {
        setPaletteMode('expanded')
        return
      }
      if (!dock) return
      const existing = dock.getPanel(id)
      if (existing) {
        existing.api.setActive()
        return
      }
      addPlacement(dock, placementOf(id), presentIds(dock))
      applyConstraints(dock)
    },
    [dock, setPaletteMode],
  )

  const togglePanel = useCallback(
    (id: PanelId) => {
      if (id === 'palette') {
        setPaletteMode(useShellStore.getState().paletteMode === 'expanded' ? 'collapsed' : 'expanded')
        return
      }
      const existing = dock?.getPanel(id)
      if (existing) existing.api.close()
      else openPanel(id)
    },
    [dock, openPanel, setPaletteMode],
  )

  const isOpen = useCallback(
    (id: PanelId) =>
      id === 'palette' ? useShellStore.getState().paletteMode === 'expanded' : dock?.getPanel(id) !== undefined,
    [dock],
  )

  useImperativeHandle(ref, () => ({ openPanel, togglePanel, isOpen, resetLayout: reset }), [
    openPanel,
    togglePanel,
    isOpen,
    reset,
  ])

  // The same opener for what the shell does not render directly (a canvas
  // node, a file window, the Run dialog): `shellStore`.
  useEffect(() => {
    setOpener(openPanel)
    return () => setOpener(null)
  }, [openPanel, setOpener])

  return (
    <div className="shell" ref={shellRef}>
      <DockviewReact
        className="shell-dockview"
        components={components}
        defaultTabComponent={PanelTab}
        theme={DOCK_THEME}
        onReady={(event) => setDock(event.api)}
      />
    </div>
  )
})
```

`frontend/src/shell/ViewMenu.tsx` (replace the whole file):

```tsx
import { useEffect, useRef, useState, type KeyboardEvent, type RefObject } from 'react'
import { Check, PanelsTopLeft } from 'lucide-react'

import { PANEL_IDS, PANEL_LABELS, type PanelId } from './layout.ts'
import type { LayoutHandle } from './Layout.tsx'

/**
 * The toolbar's View menu (Menu.md): every panel with a check when it is
 * open — choosing one closes or opens it; the Palette's check means
 * "expanded" — then "Reset layout". The canvas is not listed: it is the
 * fixed centre card.
 *
 * Keyboard (WAI-ARIA menu button): opening moves focus to the first item;
 * the arrow keys, Home and End move; Escape closes and gives focus back to
 * the button. A press outside closes it too.
 */
export function ViewMenu({ layout }: { layout: RefObject<LayoutHandle | null> }) {
  const [open, setOpen] = useState(false)
  // Which panels are open, read when the menu opens.
  const [shown, setShown] = useState<ReadonlySet<PanelId>>(new Set())
  const rootRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const listRef = useRef<HTMLUListElement>(null)

  useEffect(() => {
    if (!open) return
    listRef.current?.querySelector('button')?.focus()
    const onPointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [open])

  const toggleMenu = () => {
    if (!open) setShown(new Set(PANEL_IDS.filter((id) => layout.current?.isOpen(id))))
    setOpen(!open)
  }

  // The item is about to unmount: focus goes back to the button, not to <body>.
  const choose = (action: () => void) => {
    action()
    setOpen(false)
    buttonRef.current?.focus()
  }

  const onMenuKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    const items = Array.from(listRef.current?.querySelectorAll('button') ?? [])
    const at = items.indexOf(document.activeElement as HTMLButtonElement)
    const moveTo = (index: number) => items[(index + items.length) % items.length]?.focus()
    switch (event.key) {
      case 'Escape':
        setOpen(false)
        buttonRef.current?.focus()
        break
      case 'ArrowDown':
        moveTo(at + 1)
        break
      case 'ArrowUp':
        moveTo(at - 1)
        break
      case 'Home':
        moveTo(0)
        break
      case 'End':
        moveTo(items.length - 1)
        break
      case 'Tab':
        setOpen(false)
        return
      default:
        return
    }
    event.preventDefault()
  }

  return (
    <div className="view-menu" ref={rootRef}>
      <button
        type="button"
        ref={buttonRef}
        className="wc-icon-btn"
        aria-label="View"
        title="View: show or hide panels"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={toggleMenu}
      >
        <PanelsTopLeft aria-hidden="true" />
      </button>
      {open && (
        <ul className="wc-menu wc-float" role="menu" aria-label="Panels" ref={listRef} onKeyDown={onMenuKeyDown}>
          {PANEL_IDS.map((id) => (
            <li key={id} role="none">
              <button
                type="button"
                role="menuitemcheckbox"
                aria-checked={shown.has(id)}
                className="wc-menu-item"
                onClick={() => choose(() => layout.current?.togglePanel(id))}
              >
                {shown.has(id) ? <Check className="wc-check" aria-hidden="true" /> : <span className="wc-check" aria-hidden="true" />}
                {PANEL_LABELS[id]}
              </button>
            </li>
          ))}
          <li role="separator" className="wc-menu-sep" />
          <li role="none">
            <button
              type="button"
              role="menuitem"
              className="wc-menu-item"
              onClick={() => choose(() => void layout.current?.resetLayout())}
            >
              <span className="wc-check" aria-hidden="true" />
              Reset layout
            </button>
          </li>
        </ul>
      )}
    </div>
  )
}
```

`frontend/src/history/HistoryControls.tsx` — add `import { History as HistoryIcon, Redo2, Undo2 } from 'lucide-react'` and replace the three buttons (lines 96-114) with:

```tsx
      <button
        type="button"
        className="wc-icon-btn"
        disabled={!cursor.undo || busy}
        aria-label={cursor.undo ? `Undo: ${entryLabel(cursor.undo)}` : 'Undo'}
        title={cursor.undo ? `Undo: ${entryLabel(cursor.undo)}` : 'Nothing to undo'}
        onClick={() => revert('undo')}
      >
        <Undo2 aria-hidden="true" />
      </button>
      <button
        type="button"
        className="wc-icon-btn"
        disabled={!cursor.redo || busy}
        aria-label={cursor.redo ? `Redo: ${entryLabel(cursor.redo)}` : 'Redo'}
        title={cursor.redo ? `Redo: ${entryLabel(cursor.redo)}` : 'Nothing to redo'}
        onClick={() => revert('redo')}
      >
        <Redo2 aria-hidden="true" />
      </button>
      <button type="button" className="wc-icon-btn" aria-label="History" title="History" onClick={onOpenHistory}>
        <HistoryIcon aria-hidden="true" />
      </button>
```

`frontend/src/App.tsx` — add the imports:

```ts
import { ChevronDown, ChevronLeft, Settings as SettingsIcon } from 'lucide-react'
import { ConnectionState } from './shell/ConnectionState'
```

and replace the `<header>…</header>` block (lines 221-235) with:

```tsx
        <header className="toolbar">
          <button type="button" className="toolbar-back" onClick={leaveProject}>
            <ChevronLeft aria-hidden="true" />
            Projects
          </button>
          <span className="toolbar-sep" aria-hidden="true" />
          {/* The project switcher opens from this button (Task 13). */}
          <button type="button" className="project-button" data-testid="project-switcher-button" title={projectId}>
            <span>{projectId}</span>
            <ChevronDown aria-hidden="true" />
          </button>
          <span className="toolbar-spacer" />
          <ConnectionState connection={connection} />
          <OpenInVsCode projectId={projectId} kind="folder" label="Open in VS Code" />
          <span className="toolbar-sep" aria-hidden="true" />
          <HistoryControls
            projectId={projectId}
            shortcuts={!showSettings && !scriptDialogOpen}
            onOpenHistory={() => layoutRef.current?.openPanel('history')}
          />
          <span className="toolbar-sep" aria-hidden="true" />
          <ViewMenu layout={layoutRef} />
          <button type="button" className="wc-icon-btn" aria-label="Settings" title="Settings" onClick={() => openSettings()}>
            <SettingsIcon aria-hidden="true" />
          </button>
        </header>
```

- [ ] **Step 5: Implement the Palette, expanded and collapsed**

`frontend/src/canvas/palette.ts` (new):

```ts
import { useCallback, useRef, type ChangeEvent, type DragEvent } from 'react'
import { Bot, FileCode, FileInput, Layers, type LucideIcon } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { MutationResponse, NodeView, XY } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'

export type PaletteKind = 'input' | 'agent' | 'stage' | 'script'

export interface PaletteItem {
  kind: PaletteKind
  label: string
  hint: string
  icon: LucideIcon
  draggable: boolean
}

/**
 * The objects a user adds by hand (SPEC §2, Palette.md), in the palette's
 * order, for both modes of the Palette. Input is not draggable: files come
 * from the computer (a drop on the canvas, or the file picker). A Workflow
 * is never a node (D1) and an Output never comes from the canvas (D2), so
 * neither is here.
 */
export const PALETTE_ITEMS: readonly PaletteItem[] = [
  { kind: 'input', label: 'Input', hint: 'Drop files on the canvas, or click to choose files.', icon: FileInput, draggable: false },
  { kind: 'agent', label: 'Agent', hint: 'Drag onto empty canvas.', icon: Bot, draggable: true },
  { kind: 'stage', label: 'Stage', hint: 'Drag onto an Agent node.', icon: Layers, draggable: true },
  { kind: 'script', label: 'Script', hint: 'Drag onto an Agent node.', icon: FileCode, draggable: true },
]

/** A Script added to an Agent goes this far from the agent's position: a
 *  node made exactly on top of another cannot be wired before it is moved. */
export const CHILD_OFFSET: XY = { x: 200, y: 60 }

export function startPaletteDrag(event: DragEvent<HTMLElement>, kind: PaletteKind): void {
  event.dataTransfer.setData('application/wocai-object', kind)
  // A second entry with no value: `getData` is unreadable during `dragover`
  // in every major browser (only `.types` is), so a drop target that must
  // know which object hovers it (a stage row wants a Script) reads this.
  event.dataTransfer.setData(`application/wocai-object-kind:${kind}`, '')
  event.dataTransfer.effectAllowed = 'copy'
}

/** The selected node when it is an agent, else null. */
export function selectedAgentOf(state: { nodes: NodeView[]; selectedNodeId: string | null }): NodeView | null {
  const node = state.nodes.find((candidate) => candidate.id === state.selectedNodeId)
  return node?.type === 'agent' ? node : null
}

/** Why Enter cannot add `kind` now, or null when it can (R21). */
export function reasonFor(kind: PaletteKind, agent: NodeView | null): string | null {
  if ((kind === 'stage' || kind === 'script') && agent === null) {
    return 'To add it with Enter, select an agent first. You can also drag it onto an agent.'
  }
  return null
}

/**
 * Enter (or a click) on a Palette object (R21): Agent at the canvas center;
 * Stage and Script to the selected agent; Input opens the file picker and
 * imports the files with Input nodes at the canvas center. Every add goes
 * through the same routes as a drop on the canvas.
 */
export function usePaletteActions(projectId: string) {
  const agent = useCanvasStore(selectedAgentOf)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const inputRef = useRef<HTMLInputElement>(null)

  const submit = useCallback(
    (promise: Promise<MutationResponse>) => {
      promise
        .then((res) => replaceFromServer(res.project))
        .catch((failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }))
    },
    [replaceFromServer, pushToast],
  )

  const center = (): XY => useShellStore.getState().canvasCenter?.() ?? { x: 0, y: 0 }

  const activate = (kind: PaletteKind) => {
    if (reasonFor(kind, agent)) return
    if (kind === 'input') {
      inputRef.current?.click()
      return
    }
    const name = window.prompt(`${PALETTE_ITEMS.find((item) => item.kind === kind)?.label} name:`)
    if (!name) return
    if (kind === 'agent') submit(api.createAgent(projectId, name, center()))
    if (kind === 'stage' && agent) submit(api.createStage(projectId, agent.path.split('/')[1], name))
    if (kind === 'script' && agent) {
      const at = { x: (agent.position?.x ?? 0) + CHILD_OFFSET.x, y: (agent.position?.y ?? 0) + CHILD_OFFSET.y }
      submit(api.createScript(projectId, `${agent.path}/workspace`, name, at))
    }
  }

  const onFiles = (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files ?? [])
    event.target.value = ''
    if (files.length > 0) submit(api.importFiles(projectId, files, center()))
  }

  return { activate, reasonFor: (kind: PaletteKind) => reasonFor(kind, agent), inputRef, onFiles }
}
```

`frontend/src/canvas/PaletteCapsule.tsx` (new):

```tsx
import { useRef, useState, type KeyboardEvent } from 'react'
import { PanelLeftOpen } from 'lucide-react'

import { nextIndex } from '../design/SegmentedControl'
import { useShellStore } from '../store/shellStore'
import { PALETTE_ITEMS, startPaletteDrag, usePaletteActions } from './palette'

/**
 * The Palette, collapsed (Palette.md): a capsule in the canvas's top-left
 * corner — "Expand palette", a separator, then one icon for each object in
 * its type colour, its name and hint as the tooltip and the name. One
 * toolbar: one Tab stop, the arrow keys move. Drag an icon onto the canvas
 * or onto an agent, as from the panel; Enter adds the object (R21).
 */
export function PaletteCapsule({ projectId }: { projectId: string }) {
  const setPaletteMode = useShellStore((s) => s.setPaletteMode)
  const actions = usePaletteActions(projectId)
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  const [focusAt, setFocusAt] = useState(0)

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const next = nextIndex(event.key, focusAt, PALETTE_ITEMS.length + 1)
    if (next === null) return
    event.preventDefault()
    setFocusAt(next)
    buttons.current[next]?.focus()
  }

  return (
    <div className="palette-capsule" role="toolbar" aria-label="Palette" onKeyDown={onKeyDown}>
      <button
        ref={(element) => {
          buttons.current[0] = element
        }}
        type="button"
        className="wc-icon-btn"
        aria-label="Expand palette"
        title="Expand palette"
        tabIndex={focusAt === 0 ? 0 : -1}
        onFocus={() => setFocusAt(0)}
        onClick={() => setPaletteMode('expanded')}
      >
        <PanelLeftOpen aria-hidden="true" />
      </button>
      <span className="palette-capsule-sep" aria-hidden="true" />
      {PALETTE_ITEMS.map((item, position) => {
        const index = position + 1
        const reason = actions.reasonFor(item.kind)
        const tip = `${item.label}: ${item.hint}${reason ? ` ${reason}` : ''}`
        const Icon = item.icon
        return (
          <button
            key={item.kind}
            ref={(element) => {
              buttons.current[index] = element
            }}
            type="button"
            className="wc-icon-btn"
            data-kind={item.kind}
            data-testid={`palette-${item.kind}`}
            draggable={item.draggable}
            onDragStart={item.draggable ? (event) => startPaletteDrag(event, item.kind) : undefined}
            aria-label={tip}
            title={tip}
            aria-disabled={reason ? 'true' : undefined}
            tabIndex={focusAt === index ? 0 : -1}
            onFocus={() => setFocusAt(index)}
            onClick={() => actions.activate(item.kind)}
          >
            <Icon className={`palette-icon-${item.kind}`} aria-hidden="true" />
          </button>
        )
      })}
      <input ref={actions.inputRef} type="file" multiple hidden data-testid="palette-files" onChange={actions.onFiles} />
    </div>
  )
}
```

`frontend/src/canvas/Palette.tsx` (replace the whole file):

```tsx
import { PanelLeftClose } from 'lucide-react'

import { useShellStore } from '../store/shellStore'
import { PALETTE_ITEMS, startPaletteDrag, usePaletteActions } from './palette'

/**
 * The Palette, expanded (Palette.md): the panel left of the canvas, one row
 * for each object with its icon, name and hint. Agent, Stage and Script rows
 * drag onto the canvas; Enter adds the object (R21). "Collapse palette"
 * goes back to the capsule on the canvas.
 */
export function Palette({ projectId }: { projectId: string }) {
  const setPaletteMode = useShellStore((s) => s.setPaletteMode)
  const actions = usePaletteActions(projectId)

  return (
    <aside className="palette" aria-label="Palette">
      <div className="palette-head">
        <span className="palette-title">Objects</span>
        <button
          type="button"
          className="wc-icon-btn"
          aria-label="Collapse palette"
          title="Collapse palette"
          onClick={() => setPaletteMode('collapsed')}
        >
          <PanelLeftClose aria-hidden="true" />
        </button>
      </div>
      <ul className="palette-list">
        {PALETTE_ITEMS.map((item) => {
          const reason = actions.reasonFor(item.kind)
          const Icon = item.icon
          return (
            <li key={item.kind}>
              <button
                type="button"
                className="palette-row"
                data-kind={item.kind}
                data-testid={`palette-row-${item.kind}`}
                draggable={item.draggable}
                onDragStart={item.draggable ? (event) => startPaletteDrag(event, item.kind) : undefined}
                aria-disabled={reason ? 'true' : undefined}
                title={reason ?? undefined}
                onClick={() => actions.activate(item.kind)}
              >
                <Icon className={`palette-icon-${item.kind}`} aria-hidden="true" />
                <span className="palette-row-text">
                  <span className="palette-row-label">{item.label}</span>
                  <span className="palette-row-hint">{item.hint}</span>
                </span>
              </button>
            </li>
          )
        })}
      </ul>
      <input ref={actions.inputRef} type="file" multiple hidden data-testid="palette-row-files" onChange={actions.onFiles} />
    </aside>
  )
}
```

`frontend/src/canvas/Canvas.tsx`:

- Add the imports `import { useShellStore } from '../store/shellStore'`, `import { CHILD_OFFSET } from './palette'`, `import { PaletteCapsule } from './PaletteCapsule'`, and delete the local `CHILD_OFFSET` (lines 44-48 with its comment).
- After `const nodesMeasured = useNodesInitialized()` add:

```ts
  const paletteMode = useShellStore((s) => s.paletteMode)
  const setCanvasCenter = useShellStore((s) => s.setCanvasCenter)

  // Where Enter in the Palette adds an object (R21): the pane's center, in
  // flow coordinates at the moment it is asked.
  useEffect(() => {
    setCanvasCenter(() => {
      const box = paneRef.current?.getBoundingClientRect()
      if (!box) return { x: 0, y: 0 }
      return rf.screenToFlowPosition({ x: box.left + box.width / 2, y: box.top + box.height / 2 })
    })
    return () => setCanvasCenter(null)
  }, [rf, setCanvasCenter])
```

- Replace lines 419-422 (the comment and `<MinimizedFilesTray />`) with:

```tsx
      {/* The top-left corner is the collapsed Palette's (Palette.md). */}
      {paletteMode === 'collapsed' && <PaletteCapsule projectId={projectId} />}
      {/* A plain child of this panel (not a portal): it moves and resizes with
          the canvas panel, docked to its bottom-left corner, right of the zoom
          controls (D8). */}
      <MinimizedFilesTray />
```

Checks (each prints nothing): `grep -rn "unplaced'\|LAYOUT_KEY\|loadLayout\|saveLayout\|clearLayout\|missingPanelIds\|themeDark\|LockedTab\|palette-item" src`.

- [ ] **Step 6: Styles**

In `frontend/src/app.css`:

6a. Replace the whole section "App shell" (from `/* -- App shell` to the line before `/* -- Panels:`) with:

```css
/* -- App shell (SPEC §4, Workspace.md, Toolbar.md) ------------------------ */

/* The toolbar over the dockview shell. Placement, sizes and visibility of
   the panels are dockview's (`shell/Layout.tsx`); the layout is kept per user
   and project on the server (`shell/useLayoutPersistence.ts`). */
.app-shell {
  display: flex;
  flex-direction: column;
  height: 100vh;
  width: 100vw;
  background: var(--surface-0);
}

/* The 34 px toolbar sits on the window surface, not in a card. */
.toolbar {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: var(--space-3);
  height: var(--size-toolbar);
  padding: 0 var(--space-4);
  background: var(--surface-0);
}

.toolbar-spacer {
  flex: 1;
}

.toolbar-sep {
  width: 1px;
  height: 16px;
  margin: 0 var(--space-2);
  background: var(--hairline-strong);
}

.toolbar-back {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  height: var(--size-control);
  min-height: 0;
  padding: 0 var(--space-3) 0 var(--space-2);
  border: 0;
  color: var(--text-secondary);
}

.toolbar-back .lucide {
  width: var(--size-icon);
  height: var(--size-icon);
}

.project-button {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  max-width: 320px;
  height: var(--size-control);
  min-height: 0;
  padding: 0 var(--space-3) 0 var(--space-4);
  border: 0;
  font-weight: 600;
  color: var(--text-primary);
}

.project-button > span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.project-button .lucide {
  width: 12px;
  height: 12px;
  color: var(--text-secondary);
}

.first-run button {
  border-color: transparent;
}

/* The connection state: a `.wc-dot`; a word only when it is not normal. */
.conn {
  display: inline-flex;
  align-items: center;
  gap: var(--space-3);
  padding: 0 var(--space-3);
  font-size: var(--fs-secondary);
  color: var(--status-warning);
}

/* The panel cards, 4 px from each other and from the window edge. */
.shell {
  flex: 1;
  min-height: 0;
  padding: 0 var(--space-2) var(--space-2);
  box-sizing: border-box;
}

.shell-dockview {
  width: 100%;
  height: 100%;
}

/* Dockview's own variables on the tokens. Scoped under `.shell` so these win
   over `dockview.css`, which loads after this file. */
.shell .wocai-dock {
  --dv-group-view-background-color: var(--surface-1);
  --dv-tabs-and-actions-container-background-color: var(--surface-1);
  --dv-tabs-and-actions-container-height: var(--size-row);
  --dv-tabs-and-actions-container-font-size: var(--fs-secondary);
  --dv-activegroup-visiblepanel-tab-background-color: var(--surface-2);
  --dv-activegroup-hiddenpanel-tab-background-color: transparent;
  --dv-inactivegroup-visiblepanel-tab-background-color: var(--surface-2);
  --dv-inactivegroup-hiddenpanel-tab-background-color: transparent;
  --dv-activegroup-visiblepanel-tab-color: var(--text-primary);
  --dv-activegroup-hiddenpanel-tab-color: var(--text-secondary);
  --dv-inactivegroup-visiblepanel-tab-color: var(--text-primary);
  --dv-inactivegroup-hiddenpanel-tab-color: var(--text-secondary);
  --dv-tab-divider-color: transparent;
  --dv-separator-border: transparent;
  --dv-paneview-header-border-color: var(--hairline);
  --dv-paneview-active-outline-color: var(--accent-ring);
  --dv-drag-over-background-color: var(--accent-tint);
  --dv-drag-over-border-color: var(--accent-ring);
  --dv-edge-dock-indicator-color: var(--accent-ring);
  --dv-icon-hover-background-color: var(--surface-3);
  --dv-tabs-container-scrollbar-color: var(--hairline-strong);
  --dv-scrollbar-background-color: var(--hairline-strong);
  --dv-sash-color: transparent;
  --dv-active-sash-color: var(--accent-ring);
  --dv-floating-box-shadow: var(--shadow-window);
  --dv-floating-border: 1px solid var(--hairline);
  --dv-transition-duration: var(--duration-fast);
}

/* Each group is a panel card; the canvas card is surface-0 (Workspace.md). */
.shell .dv-groupview {
  box-sizing: border-box;
  border: 1px solid var(--hairline);
  border-radius: var(--radius-panel);
  overflow: hidden;
}

.shell .dv-groupview:has(.canvas) {
  background: var(--surface-0);
}

/* The panel header (PanelHeader.md): a group with more panels shows its tabs
   as a segmented control. Dockview gives the visible tab surface-2 (the
   thumb) through the variables above. */
.shell .dv-tabs-and-actions-container {
  box-sizing: border-box;
  padding: 0 var(--space-2) 0 var(--space-5);
  border-bottom: 0;
}

.shell .dv-tabs-container {
  flex: none;
  align-self: center;
  height: auto;
  gap: var(--space-1);
  padding: var(--space-1);
  border-radius: calc(var(--radius-control) + 2px);
  background: var(--surface-3);
}

.shell .dv-tab {
  display: flex;
  align-items: center;
  height: calc(var(--size-control) - 4px);
  padding: 0 var(--space-4);
  border-radius: var(--radius-control);
  transition:
    background-color var(--duration-base) var(--ease-standard),
    color var(--duration-fast) var(--ease-standard);
}

.shell .dv-tab.dv-active-tab {
  font-weight: 600;
  box-shadow: 0 0 0 0.5px var(--hairline-strong);
}

/* More specific than dockview's own tab-colour rules. */
.shell .dv-groupview > .dv-tabs-and-actions-container .dv-tabs-container > .dv-tab.dv-inactive-tab:hover {
  background: var(--surface-4);
  color: var(--text-primary);
}

/* A group with one panel shows its title, not a control with one segment. */
.shell .dv-groupview > .dv-tabs-and-actions-container .dv-tabs-container:has(> .dv-tab:only-child) {
  padding: 0;
  background: transparent;
}

.shell .dv-groupview > .dv-tabs-and-actions-container .dv-tabs-container > .dv-tab.dv-active-tab:only-child {
  padding: 0;
  background: transparent;
  box-shadow: none;
  font-size: var(--fs-body);
  color: var(--text-primary);
}

.shell .dv-tab:focus-visible::after,
.shell .dv-tab:has(:focus-visible)::after {
  outline: var(--focus-width) solid var(--accent-ring) !important;
}

.panel-empty {
  margin: 0;
  padding: var(--space-6);
  color: var(--text-tertiary);
}

/* The View menu (Menu.md): a `.wc-menu.wc-float` under its button. */
.view-menu {
  position: relative;
}

.view-menu > .wc-icon-btn[aria-expanded='true'] {
  background: var(--surface-3);
  color: var(--text-primary);
}

.view-menu > .wc-menu {
  position: absolute;
  top: calc(100% + var(--space-2));
  right: 0;
  z-index: var(--z-overlay);
  min-width: 220px;
}
```

6b. In section "Panels", delete the rule blocks `.palette h2` (both), `.palette`, `.palette-list`, `.palette-item`, `.palette-item:hover`, `.palette-item-input`, `.palette-item-agent`, `.palette-item-stage`, `.palette-item-script`, `.palette-item-disabled`, `.palette-item-disabled:hover`, `.palette-item-label`, `.palette-item-hint` and their comments, and add in their place:

```css
/* The Palette, expanded: the panel left of the canvas (Palette.md). */
.palette {
  height: 100%;
  overflow-y: auto;
  padding: var(--space-2);
  box-sizing: border-box;
  background: var(--surface-1);
}

.palette-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 0 var(--space-2) var(--space-4);
}

.palette-title {
  font-size: var(--fs-secondary);
  font-weight: 600;
  color: var(--text-secondary);
}

.palette-list {
  display: flex;
  flex-direction: column;
  gap: 1px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.palette-row {
  display: flex;
  align-items: flex-start;
  gap: var(--space-4);
  width: 100%;
  min-height: 0;
  padding: var(--space-3) var(--space-4);
  border: 0;
  border-radius: var(--radius-control);
  color: var(--text-primary);
  text-align: left;
  cursor: grab;
}

.palette-row[data-kind='input'] {
  cursor: pointer;
}

.palette-row .lucide {
  width: var(--size-icon);
  height: var(--size-icon);
  margin-top: 1px;
}

.palette-row-text {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
}

.palette-row-hint {
  font-size: var(--fs-secondary);
  color: var(--text-secondary);
}

.palette-row[aria-disabled='true'] .palette-row-label {
  color: var(--text-secondary);
}

/* Type colours mark the object icons only (brand.md). */
.palette-icon-input {
  color: var(--type-input);
}

.palette-icon-agent {
  color: var(--type-agent);
}

.palette-icon-stage {
  color: var(--type-stage);
}

.palette-icon-script {
  color: var(--type-script);
}

/* The Palette, collapsed: a capsule in the canvas card's top-left corner,
   12 px from its edges, with no shadow (it sits on the canvas). */
.palette-capsule {
  position: absolute;
  top: var(--space-5);
  left: var(--space-5);
  z-index: 5;
  display: flex;
  align-items: center;
  gap: var(--space-1);
  padding: var(--space-1);
  border: 1px solid var(--hairline);
  border-radius: var(--radius-capsule);
  background: var(--surface-2);
}

.palette-capsule .wc-icon-btn {
  border-radius: var(--radius-capsule);
}

.palette-capsule .wc-icon-btn[draggable='true'] {
  cursor: grab;
}

.palette-capsule-sep {
  width: 1px;
  height: 14px;
  margin: 0 var(--space-1);
  background: var(--hairline-strong);
}
```

6c. In `.minimized-tray {` replace `top: var(--space-6);` and `left: var(--space-6);` with:

```css
  bottom: var(--space-5);
  /* Right of React Flow's zoom controls in the bottom-left corner. */
  left: calc(var(--space-5) + var(--size-control) + var(--space-6));
  flex-direction: column-reverse;
```

and in its comment replace "docked to the canvas panel's own top-left corner" with "docked to the canvas panel's own bottom-left corner (the top-left corner is the collapsed Palette's)". In the `.undrawable-edges` comment replace "(the minimized-file tray keeps the top-left corner)" with "(the collapsed Palette keeps the top-left corner)".

Checks (each prints nothing): `grep -n "app-title\|view-menu-list\|conn::before\|dockview-theme-dark\|app-shell > header\|palette-item\|icon-button" src/app.css`.

- [ ] **Step 7: The browser happy path drags from the capsule**

`frontend/e2e/happy-path.spec.ts`:

- In the file comment (lines 2-30) replace "drag an agent out of the palette panel, through the dockview shell, onto the canvas panel" with "drag an agent out of the Palette capsule on the canvas", and replace the paragraph that starts "D7 says a drag out of the palette" with:

```ts
 * The Palette is collapsed by default (Phase 9, Palette.md): its capsule sits
 * in the canvas card's top-left corner. `dragCapsuleItemToCanvas` below fires
 * `dragstart` on the capsule's real `[data-testid=palette-*]` button (so
 * `palette.ts`'s own `startPaletteDrag` writes the `DataTransfer`) and
 * `dragenter`/`dragover`/`drop` on the React Flow pane, sharing one
 * `DataTransfer`. It stops short of an OS-level native drag (Chromium
 * headless cannot deliver one through Playwright's mouse API).
```

- Lines 42-44: the viewport comment becomes `// The default 1280 px viewport leaves the canvas narrow between the Inspector and the Assistant: too narrow for three nodes side by side.`
- Rename `dragPaletteItemToCanvas` to `dragCapsuleItemToCanvas` (its definition at line 81 and the two calls at lines 159 and 175), and replace its doc comment (lines 63-80) with:

```ts
/**
 * A drag out of the collapsed Palette's capsule, onto the canvas at `at`:
 * `dragstart` fires on the capsule's own button, so `palette.ts` writes the
 * `DataTransfer`; `dragenter`/`dragover`/`drop` fire on the React Flow pane.
 * `clientX`/`clientY` are what `Canvas.tsx`'s `onDrop` reads.
 */
```

- After `await expect(page.getByTestId('canvas')).toBeVisible()` in the first test (line 129) add:

```ts
  // Phase 9: the Palette starts collapsed, as a capsule on the canvas.
  await expect(page.getByRole('toolbar', { name: 'Palette' })).toBeVisible()
```

- In the step 2 comment (lines 150-156) replace "Drag an agent out of the palette panel" with "Drag an agent out of the Palette capsule", and in the step 4 comment (lines 172-174) replace "drag a palette Stage" with "drag the capsule's Stage".

- [ ] **Step 8: Run the tests**

Run: `cd frontend && npx vitest run src/shell src/canvas/PaletteCapsule.test.tsx src/App.test.tsx` → PASS.
Then `npm test` → PASS, `npm run lint` → no error, `npm run build` → succeeds, `npm run e2e` → PASS.

- [ ] **Step 9: Check the shell by hand (jsdom has no layout)**

`npm run dev`, open a project:
- The default layout matches Workspace.md: Inspector left (248 px), canvas centre with the capsule top-left, Assistant right at full height (340 px), Files under the Inspector and the canvas (280 px, 3/5), the Console group right of it with the tabs Console, Runs, Environment, History as a segmented control; a one-panel group shows its title; 4 px between the cards and at the window edge.
- Move a panel, reload: the layout comes back. Open the same project in a second browser: the same layout (it is on the server). View → Reset layout: the default comes back.
- Expand the Palette from the capsule: the panel docks left of the canvas, right of the Inspector; Collapse palette: the capsule comes back. The mode survives a reload.
- Hand-edit `config/users/local/layouts/<project>.json` to `{"dockview": {"grid": 1}, "palette": "expanded"}` and reload: the default layout opens and nothing crashes (RF4).
- Switch Appearance to Dark and Light: the tabs, the thumb and the cards follow.

- [ ] **Step 10: Commit**

```bash
git add -A frontend/src frontend/e2e
git commit -m "9: shell on the server-kept layout: default layout, Reset layout, toolbar, Palette capsule" \
  -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 11: Probe the two shortcuts (R19, manual) and record the result**

Run `npm run dev` and open a project in Chromium and in Firefox (both on Windows, the platform of this repository; repeat on macOS when one is available). In each browser's devtools console paste:

```js
window.addEventListener(
  'keydown',
  (event) => {
    if (event.code !== 'KeyE' && event.code !== 'KeyO') return
    event.preventDefault()
    console.log('page got', { code: event.code, ctrl: event.ctrlKey, meta: event.metaKey, shift: event.shiftKey, alt: event.altKey })
  },
  { capture: true },
)
```

Click the empty canvas (focus must be in the page, not in the address bar), then press each key in turn: Cmd/Ctrl+E, Shift+Cmd/Ctrl+O, Alt+E, Alt+Shift+O. For each press record two facts: did the console print `page got …`, and did the browser also do its own action (for example: Chromium Ctrl+E puts focus in the address bar; Firefox Ctrl+E puts focus in the search field; Shift+Ctrl+O opens the bookmark manager or the Library; Alt+E opens the Chromium menu on Windows). A key is usable when the page got it and the browser did nothing else.

Record this table in the task report:

| Browser and version | OS | Key | Page got it | Browser action ran | Usable |
|---|---|---|---|---|---|

Set the constants in `frontend/src/shell/shortcuts.ts` from the table: keep `MARKDOWN_TOGGLE_KEY = shortcut('primary', 'e', false)` when Cmd/Ctrl+E is usable in both browsers, else write `shortcut('alt', 'e', false)`; keep `ALL_PROJECTS_KEY = shortcut('primary', 'o', true)` when Shift+Cmd/Ctrl+O is usable in both, else write `shortcut('alt', 'o', true)`. Put the date and the browser versions in the module's comment. Run `npx vitest run src/shell/shortcuts.test.ts` → PASS.

Then append under R19 in `.docs/plans/phase-9-interface-redesign.md` one line:
`Probe (Task 8, <date>, Chromium <version>, Firefox <version>, <OS>): Markdown toggle = <Cmd/Ctrl+E | Alt+E>; All projects = <Shift+Cmd/Ctrl+O | Alt+Shift+O>.`
The rule: use Cmd/Ctrl+E when it is usable in both browsers, else Alt+E; use Shift+Cmd/Ctrl+O when it is usable in both, else Alt+Shift+O. If the fallback is not usable either, stop and report it to the main session; do not choose a third key (the user decides). Commit both: `git add .docs/plans/phase-9-interface-redesign.md frontend/src/shell/shortcuts.ts && git commit -m "9: R19 shortcut probe result" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`.
