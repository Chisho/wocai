import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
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
  cleanup()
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

describe('useLayoutPersistence: a project switch and a load that is not done', () => {
  it('sends the waiting change to the project that was open, not to the new one', async () => {
    vi.spyOn(api, 'getLayout').mockImplementation((project: string) =>
      project === 'a' ? Promise.resolve({ layout: null }) : new Promise(() => {}),
    )
    const { dock, raw, changeLayout } = fakeDock()
    const hook = renderHook(({ id }) => useLayoutPersistence(id, dock), { initialProps: { id: 'a' } })
    await waitFor(() => expect(hook.result.current.ready).toBe(true))
    vi.useFakeTimers()
    const moved = { ...SAVED, grid: { width: 1450 } }
    raw.toJSON.mockReturnValue(moved)
    changeLayout()
    expect(api.putLayout).not.toHaveBeenCalled()

    hook.rerender({ id: 'b' })
    expect(api.putLayout).toHaveBeenCalledTimes(1)
    expect(api.putLayout).toHaveBeenCalledWith('a', { dockview: moved, palette: 'collapsed' })

    // The timer of project a is gone: nothing goes to b either.
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS * 2)
    expect(api.putLayout).toHaveBeenCalledTimes(1)
  })

  it('sends no PUT while the layout of the project is still loading, and saves when it has loaded', async () => {
    let answer: (view: { layout: ProjectLayout | null }) => void = () => {}
    vi.spyOn(api, 'getLayout').mockImplementation(() => new Promise((resolve) => (answer = resolve)))
    const { dock, raw, changeLayout } = fakeDock()
    const hook = renderHook(() => useLayoutPersistence('demo', dock))
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1500 } })
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS * 2)
    expect(hook.result.current.ready).toBe(false)
    expect(api.putLayout).not.toHaveBeenCalled()

    // Going away with the load still pending saves nothing either.
    hook.unmount()
    expect(api.putLayout).not.toHaveBeenCalled()
    vi.useRealTimers()

    const second = renderHook(() => useLayoutPersistence('demo', dock))
    answer({ layout: null })
    await waitFor(() => expect(second.result.current.ready).toBe(true))
    vi.useFakeTimers()
    const moved = { ...SAVED, grid: { width: 1400 } }
    raw.toJSON.mockReturnValue(moved)
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(api.putLayout).toHaveBeenCalledTimes(1)
    expect(api.putLayout).toHaveBeenCalledWith('demo', { dockview: moved, palette: 'collapsed' })
  })

  it('sends no PUT after a switch while the layout of the new project is still loading', async () => {
    vi.spyOn(api, 'getLayout').mockImplementation((project: string) =>
      project === 'a' ? Promise.resolve({ layout: null }) : new Promise(() => {}),
    )
    const { dock, raw, changeLayout } = fakeDock()
    const hook = renderHook(({ id }) => useLayoutPersistence(id, dock), { initialProps: { id: 'a' } })
    await waitFor(() => expect(hook.result.current.ready).toBe(true))
    hook.rerender({ id: 'b' })
    expect(hook.result.current.ready).toBe(false)
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1300 } })
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS * 2)
    expect(api.putLayout).not.toHaveBeenCalled()
  })
})

describe('useLayoutPersistence: a read that failed does not overwrite the saved layout', () => {
  const failRead = () =>
    vi.spyOn(api, 'getLayout').mockRejectedValue(new TypeError('Failed to fetch'))

  it('opens the default after a network error, and a panel change then sends no PUT', async () => {
    failRead()
    const { dock, raw, panels, changeLayout } = fakeDock()
    await mount(dock)
    expect([...panels.keys()]).toEqual(DEFAULT_IDS)
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1500 } })
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(api.putLayout).not.toHaveBeenCalled()
  })

  it('also sends no PUT when the shell goes away with a change waiting', async () => {
    failRead()
    const { dock, raw, changeLayout } = fakeDock()
    const hook = await mount(dock)
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1400 } })
    changeLayout()
    hook.unmount()
    expect(api.putLayout).not.toHaveBeenCalled()
  })

  it('reads again on the next change; when the server has a layout, it opens it and sends no PUT', async () => {
    const read = failRead()
    const { dock, raw, changeLayout } = fakeDock()
    await mount(dock)
    read.mockResolvedValue({ layout: { dockview: SAVED, palette: 'expanded' } })
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1500 } })
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(read).toHaveBeenCalledTimes(2)
    expect(raw.fromJSON).toHaveBeenCalledWith(SAVED)
    expect(useShellStore.getState().paletteMode).toBe('expanded')
    expect(api.putLayout).not.toHaveBeenCalled()
  })

  it('reads again on the next change; when the server has no layout, the change is saved', async () => {
    const read = failRead()
    const { dock, raw, changeLayout } = fakeDock()
    await mount(dock)
    read.mockResolvedValue({ layout: null })
    vi.useFakeTimers()
    const moved = { ...SAVED, grid: { width: 1500 } }
    raw.toJSON.mockReturnValue(moved)
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(api.putLayout).toHaveBeenCalledTimes(1)
    expect(api.putLayout).toHaveBeenCalledWith('demo', { dockview: moved, palette: 'collapsed' })
  })

  it('keeps sending no PUT while the reads keep failing', async () => {
    const read = failRead()
    const { dock, raw, changeLayout } = fakeDock()
    await mount(dock)
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1500 } })
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS)
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1450 } })
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(read).toHaveBeenCalledTimes(3)
    expect(api.putLayout).not.toHaveBeenCalled()
  })

  it('says so once in a toast when the first read fails, not on every retry', async () => {
    const read = failRead()
    const { dock, raw, changeLayout } = fakeDock()
    await mount(dock)
    const messages = () => useToastStore.getState().toasts.map((t) => t.message)
    expect(messages()).toEqual([
      'The saved layout cannot be read now. Wocai does not save layout changes until it can read it again.',
    ])
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1500 } })
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(read).toHaveBeenCalledTimes(2)
    expect(messages()).toHaveLength(1)
  })

  it('a late answer to a retry for another project changes nothing in the new project', async () => {
    const OTHER = { ...SAVED, grid: { width: 999 } }
    let answerA: (view: { layout: ProjectLayout | null }) => void = () => {}
    let readsOfA = 0
    vi.spyOn(api, 'getLayout').mockImplementation((project: string) => {
      if (project === 'b') return Promise.reject(new TypeError('Failed to fetch'))
      readsOfA += 1
      if (readsOfA === 1) return Promise.reject(new TypeError('Failed to fetch'))
      return new Promise((resolve) => {
        answerA = resolve
      })
    })
    const { dock, raw, changeLayout } = fakeDock()
    const hook = renderHook(({ id }) => useLayoutPersistence(id, dock), { initialProps: { id: 'a' } })
    await waitFor(() => expect(hook.result.current.ready).toBe(true))
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1500 } })
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(readsOfA).toBe(2)

    // The user opens project b while the retry for a is in flight.
    vi.useRealTimers()
    hook.rerender({ id: 'b' })
    await waitFor(() => expect(hook.result.current.ready).toBe(true))
    raw.fromJSON.mockClear()
    answerA({ layout: { dockview: OTHER, palette: 'expanded' } })
    await Promise.resolve()
    await Promise.resolve()
    expect(raw.fromJSON).not.toHaveBeenCalled()
    expect(useShellStore.getState().paletteMode).toBe('collapsed')

    // b's block is still on: its change is not saved.
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1400 } })
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(api.putLayout).not.toHaveBeenCalled()
  })

  it('a missing layout is not an error: the next change is saved', async () => {
    saved(null)
    const { dock, raw, changeLayout } = fakeDock()
    await mount(dock)
    vi.useFakeTimers()
    raw.toJSON.mockReturnValue({ ...SAVED, grid: { width: 1500 } })
    changeLayout()
    await vi.advanceTimersByTimeAsync(LAYOUT_SAVE_DEBOUNCE_MS)
    expect(api.putLayout).toHaveBeenCalledTimes(1)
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
