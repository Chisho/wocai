import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { useEffect } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from './App'
import { api } from './api/client'
import type { AppSettings, ModelView } from './api/runTypes'
import type { UserSettings } from './api/userTypes'
import { useShellStore } from './store/shellStore'
import { useUserStore } from './store/userStore'
import { useWindowStore } from './store/windowStore'
import { openArea } from './windows/placement'

// dockview (and React Flow, inside the canvas panel) size themselves off a
// `ResizeObserver`, which jsdom does not implement — the one thing this
// smoke test must supply for the real shell to mount at all.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal('ResizeObserver', ResizeObserverStub)

// The picker's own fetch/create/rename flow is exercised by its own tests
// were they to exist; this smoke test only needs a project selected so the
// canvas screen — the thing TASK-055 changes — renders.
vi.mock('./projects/ProjectPicker', () => ({
  ProjectPicker: ({ onOpen }: { onOpen: (id: string) => void }) => {
    useEffect(() => onOpen('demo'), [onOpen])
    return null
  },
}))

// The real CodeMirror measures text with DOM APIs jsdom lacks; a file window
// opened here needs only to mount, so a plain textarea stands in (as in
// `FileWindow.test.tsx`).
vi.mock('@uiw/react-codemirror', () => ({
  default: ({ value }: { value: string }) => <textarea data-testid="editor-textarea" value={value} readOnly />,
}))

// The real module opens a browser WebSocket, which jsdom does not implement
// either; this smoke test does not exercise live updates.
vi.mock('./api/ws', () => ({
  connectCanvasSocket: vi.fn(() => () => {}),
}))

const model: ModelView = {
  label: 'zai',
  base_url: 'https://x',
  model: 'glm',
  key_set: true,
  key_file: null,
  temperature: 0.2,
  max_tokens: 4096,
  context_window: null,
  prices: null,
}

const settings: AppSettings = {
  version: 1,
  defaults: {
    stage_token_budget: 1,
    max_iterations: 1,
    script_timeout_s: 1,
    script_memory_cap_mb: 1,
    script_output_cap_bytes: 1,
    history_max_entries: 1,
    history_max_bytes: 1,
    history_blob_cap_bytes: 1,
    history_mirror_cap_bytes: 1,
    masking: { enabled: true, trigger_ratio: 0.6, keep_recent: 5, min_clear_tokens: 20000 },
  },
}

const user: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  assistant_model: 'zai',
  pins: [],
}

function mockAppLoad() {
  vi.spyOn(api, 'getAppSettings').mockResolvedValue(settings)
  vi.spyOn(api, 'getMySettings').mockResolvedValue(user)
  vi.spyOn(api, 'listModels').mockResolvedValue({ models: [model] })
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  for (const name of ['data-theme', 'data-accent', 'data-text-size']) document.documentElement.removeAttribute(name)
})

describe('App', () => {
  it('waits for the user settings before the canvas mounts, so its first fit reads the saved text size', async () => {
    useUserStore.setState({ settings: null, loaded: false })
    document.documentElement.removeAttribute('data-text-size')
    vi.spyOn(api, 'getAppSettings').mockResolvedValue(settings)
    vi.spyOn(api, 'listModels').mockResolvedValue({ models: [model] })
    let answer: (value: UserSettings) => void = () => {}
    vi.spyOn(api, 'getMySettings').mockImplementation(() => new Promise<UserSettings>((resolve) => (answer = resolve)))

    render(<App />)
    // The picker has opened the project, but the settings have not come yet.
    await act(async () => {})
    expect(screen.queryByTestId('canvas')).toBeNull()

    answer({ ...user, appearance: { theme: 'auto', accent: 'blue', text_size: 'larger' } })
    await vi.waitFor(() => expect(screen.getByTestId('canvas')).toBeTruthy())
    expect(document.documentElement.getAttribute('data-text-size')).toBe('larger')
  })

  it('opens the canvas after a failed load of the user settings, with the defaults', async () => {
    useUserStore.setState({ settings: null, loaded: false })
    vi.spyOn(api, 'getAppSettings').mockResolvedValue(settings)
    vi.spyOn(api, 'listModels').mockResolvedValue({ models: [model] })
    vi.spyOn(api, 'getMySettings').mockRejectedValue(new Error('down'))

    render(<App />)
    await vi.waitFor(() => expect(screen.getByTestId('canvas')).toBeTruthy())
  })

  it('renders the canvas screen inside the dockview shell, with the canvas panel present', async () => {
    mockAppLoad()

    render(<App />)

    // The header's own controls survive the move to Layout (TASK-055's
    // brief: "The header keeps its existing controls ... plus the View
    // menu").
    expect(await screen.findByText('demo')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'View' })).toBeTruthy()
    expect(screen.getByRole('button', { name: /Undo/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'History' })).toBeTruthy()

    // The canvas panel itself, rendered by dockview as the shell's locked
    // centre panel (`shell/Layout.tsx`).
    await vi.waitFor(() => expect(screen.getByTestId('canvas')).toBeTruthy())

    // Every other default panel is present too, each with its dockview tab.
    expect(screen.getByRole('tab', { name: 'Palette' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'Inspector' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'Assistant' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'Runs' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'Unplaced files' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'History' })).toBeTruthy()

    // The canvas's own tab carries no close button (SPEC §4: locked, not
    // closable) — every other tab does.
    const canvasTab = screen.getByRole('tab', { name: 'Canvas' })
    expect(within(canvasTab).queryByRole('button')).toBeNull()
    const paletteTab = screen.getByRole('tab', { name: 'Palette' })
    expect(within(paletteTab).getByRole('button')).toBeTruthy()
  })

  it('the View menu reopens a closed panel in its default position', async () => {
    mockAppLoad()

    render(<App />)
    await screen.findByTestId('canvas')

    const paletteTab = screen.getByRole('tab', { name: 'Palette' })
    fireEvent.click(within(paletteTab).getByRole('button'))
    await vi.waitFor(() => expect(screen.queryByRole('tab', { name: 'Palette' })).toBeNull())

    fireEvent.click(screen.getByRole('button', { name: 'View' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Palette' }))
    await vi.waitFor(() => expect(screen.getByRole('tab', { name: 'Palette' })).toBeTruthy())
  })

  it('opens Settings over the shell, leaving the file windows mounted (I-3)', async () => {
    mockAppLoad()
    vi.spyOn(api, 'readFile').mockResolvedValue({ path: 'notes.md', text: 'hello', binary: false, sha: 's' })
    render(<App />)
    await screen.findByTestId('canvas')
    act(() => useWindowStore.getState().open('notes.md', openArea()))
    expect(await screen.findByTestId('file-window-notes.md')).toBeTruthy()
    await screen.findByDisplayValue('hello')
    act(() => useWindowStore.getState().setDirty('notes.md', true))

    fireEvent.click(screen.getByRole('button', { name: 'Settings' }))
    expect(await screen.findByRole('button', { name: 'Close settings' })).toBeTruthy()
    // Under the overlay, not unmounted: the window (and its draft) is still there.
    expect(screen.getByTestId('file-window-notes.md')).toBeTruthy()
    expect(screen.getByTestId('canvas')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Close settings' }))
    expect(screen.getByTestId('file-window-notes.md')).toBeTruthy()
    expect(useWindowStore.getState().windows['notes.md'].dirty).toBe(true)
  })

  it('makes the shell and the windows inert under Settings, and moves focus in and back (BUG-032)', async () => {
    mockAppLoad()
    vi.spyOn(api, 'readFile').mockResolvedValue({ path: 'notes.md', text: 'hello', binary: false, sha: 's' })
    render(<App />)
    await screen.findByTestId('canvas')
    act(() => useWindowStore.getState().open('notes.md', openArea()))
    await screen.findByDisplayValue('hello')
    const shell = document.querySelector('.app-shell')!
    const windows = document.querySelector('.window-layer')!
    expect(shell.hasAttribute('inert')).toBe(false)

    const opener = screen.getByRole('button', { name: 'Settings' })
    opener.focus()
    fireEvent.click(opener)
    const dialog = await screen.findByRole('dialog', { name: 'Settings' })
    expect(shell.hasAttribute('inert')).toBe(true)
    expect(windows.hasAttribute('inert')).toBe(true)
    expect(document.activeElement).toBe(dialog)

    fireEvent.click(screen.getByRole('button', { name: 'Close settings' }))
    expect(shell.hasAttribute('inert')).toBe(false)
    expect(windows.hasAttribute('inert')).toBe(false)
    expect(document.activeElement).toBe(opener)
  })

  it('makes the shell and the windows inert under the Run dialog, with a backdrop (Phase 8C)', async () => {
    mockAppLoad()
    render(<App />)
    await screen.findByTestId('canvas')
    const shell = document.querySelector('.app-shell')!
    const windows = document.querySelector('.window-layer')!
    act(() => useShellStore.getState().openRunScript({ agent: 'a', path: 'agents/a/workspace/tool.py' }))
    const dialog = await screen.findByRole('dialog', { name: 'Run script' })
    expect(shell.hasAttribute('inert')).toBe(true)
    expect(windows.hasAttribute('inert')).toBe(true)
    expect(document.querySelector('.run-script-backdrop')).toBeTruthy()
    expect(document.activeElement).toBe(within(dialog).getByLabelText('Arguments'))

    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog', { name: 'Run script' })).toBeNull()
    expect(shell.hasAttribute('inert')).toBe(false)
    expect(windows.hasAttribute('inert')).toBe(false)
  })

  it('asks before leaving the project while a window is dirty (I-3)', async () => {
    mockAppLoad()
    vi.spyOn(api, 'readFile').mockResolvedValue({ path: 'notes.md', text: 'hello', binary: false, sha: 's' })
    render(<App />)
    await screen.findByTestId('canvas')
    act(() => useWindowStore.getState().open('notes.md', openArea()))
    await screen.findByDisplayValue('hello')
    act(() => useWindowStore.getState().setDirty('notes.md', true))

    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    fireEvent.click(screen.getByRole('button', { name: '← Projects' }))
    expect(confirm).toHaveBeenCalledTimes(1)
    expect(screen.getByTestId('canvas')).toBeTruthy()
    expect(useWindowStore.getState().windows['notes.md']).toBeDefined()

    // The browser's own prompt guards a reload or a closed tab the same way.
    const unload = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(unload)
    expect(unload.defaultPrevented).toBe(true)

    confirm.mockReturnValue(true)
    fireEvent.click(screen.getByRole('button', { name: '← Projects' }))
    // The mocked picker reopens `demo` at once; the switch dropped every window.
    await vi.waitFor(() => expect(useWindowStore.getState().windows).toEqual({}))
  })

  it('leaves the project without asking when no window is dirty', async () => {
    mockAppLoad()
    render(<App />)
    await screen.findByTestId('canvas')
    const confirm = vi.spyOn(window, 'confirm')
    fireEvent.click(screen.getByRole('button', { name: '← Projects' }))
    expect(confirm).not.toHaveBeenCalled()
    const unload = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(unload)
    expect(unload.defaultPrevented).toBe(false)
  })
})
