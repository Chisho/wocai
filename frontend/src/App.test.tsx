import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { useEffect } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { App } from './App'
import { api } from './api/client'
import type { AppSettings } from './api/runTypes'
import type { UserSettings } from './api/userTypes'
import { useAppStore } from './store/appStore'
import { useHistoryStore } from './store/historyStore'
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

// The picker's own fetch/create/rename flow is exercised by its own tests;
// this smoke test only needs a project selected so the canvas screen — the
// thing TASK-055 changes — renders. With `autoOpen` off, the picker stays.
const picker = vi.hoisted(() => ({ autoOpen: true }))
vi.mock('./projects/ProjectPicker', () => ({
  ProjectPicker: ({ onOpen }: { onOpen: (id: string) => void }) => {
    useEffect(() => {
      if (picker.autoOpen) onOpen('demo')
    }, [onOpen])
    return <p data-testid="picker">picker</p>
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
  connectUserSocket: vi.fn(() => () => {}),
}))

const settings: AppSettings = {
  version: 1,
  defaults: {
    copilot_path: null,
    agent_model: null,
    assistant_model: null,
    stage_time_limit_minutes: 20,
    turn_time_limit_minutes: 15,
    script_timeout_s: 1,
    script_output_cap_bytes: 1,
    history_max_entries: 1,
    history_max_bytes: 1,
    history_blob_cap_bytes: 1,
    history_mirror_cap_bytes: 1,
  },
}

const FOUND = { found: true, path: 'C:\\npm\\copilot.cmd', version: '1.2.3', message: 'Copilot CLI 1.2.3 is at C:\\npm\\copilot.cmd.', account: 'ana_VNE' }

const user: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  pins: [],
}

function mockLayout() {
  vi.spyOn(api, 'getLayout').mockResolvedValue({ layout: null })
  vi.spyOn(api, 'putLayout').mockResolvedValue(undefined)
  vi.spyOn(api, 'deleteLayout').mockResolvedValue(undefined)
}

function mockAppLoad() {
  vi.spyOn(api, 'getAppSettings').mockResolvedValue(settings)
  vi.spyOn(api, 'getMySettings').mockResolvedValue(user)
  vi.spyOn(api, 'checkCopilot').mockResolvedValue(FOUND)
  vi.spyOn(api, 'listProjects').mockResolvedValue({ projects: [] })
  mockLayout()
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  useAppStore.setState({ runtime: null })
  picker.autoOpen = true
  for (const name of ['data-theme', 'data-accent', 'data-text-size']) document.documentElement.removeAttribute(name)
})

describe('App', () => {
  describe('the first check of Copilot', () => {
    const MISSING = { found: false, path: null, version: null, message: 'Copilot CLI is not on the PATH.', account: null }

    it('found: the picker shows, and no check page', async () => {
      picker.autoOpen = false
      mockAppLoad()
      render(<App />)
      expect(screen.getByTestId('picker')).toBeTruthy()
      await vi.waitFor(() => expect(api.checkCopilot).toHaveBeenCalled())
      await act(async () => {})
      expect(screen.getByTestId('picker')).toBeTruthy()
      expect(screen.queryByText('Set up Wocai')).toBeNull()
    })

    it('a slow check does not block the picker, and shows no "Set up" while it waits', () => {
      picker.autoOpen = false
      mockAppLoad()
      vi.spyOn(api, 'checkCopilot').mockReturnValue(new Promise(() => {}))
      render(<App />)
      expect(screen.getByTestId('picker')).toBeTruthy()
      expect(screen.queryByText('Set up Wocai')).toBeNull()
      expect(screen.queryByText(/Checking Copilot/)).toBeNull()
    })

    it('not found: the check page opens in place of the picker; "Skip setup" goes back to the picker', async () => {
      picker.autoOpen = false
      mockAppLoad()
      vi.spyOn(api, 'checkCopilot').mockResolvedValue(MISSING)
      render(<App />)
      expect(await screen.findByText('Copilot CLI is not on the PATH.')).toBeTruthy()
      expect(screen.queryByTestId('picker')).toBeNull()
      fireEvent.click(screen.getByRole('button', { name: 'Skip setup' }))
      expect(screen.getByTestId('picker')).toBeTruthy()
    })

    it('found with no stored account: the check page opens at the step "Sign in to Copilot"', async () => {
      picker.autoOpen = false
      mockAppLoad()
      vi.spyOn(api, 'checkCopilot').mockResolvedValue({ ...FOUND, account: null })
      vi.spyOn(api, 'getCopilotLogin').mockResolvedValue({
        status: 'idle',
        url: null,
        code: null,
        message: null,
        account: null,
      })
      render(<App />)
      expect(await screen.findByRole('button', { name: 'Sign in to Copilot' })).toBeTruthy()
      expect(screen.queryByTestId('picker')).toBeNull()
      fireEvent.click(screen.getByRole('button', { name: 'Skip setup' }))
      expect(screen.getByTestId('picker')).toBeTruthy()
    })

    it('not found: the link on the check page opens Settings at Copilot', async () => {
      picker.autoOpen = false
      mockAppLoad()
      vi.spyOn(api, 'checkCopilot').mockResolvedValue(MISSING)
      render(<App />)
      fireEvent.click(await screen.findByRole('button', { name: 'Set the path in Settings' }))
      const dialog = screen.getByRole('dialog', { name: 'Settings' })
      expect(within(dialog).getByRole('heading', { level: 1, name: 'Copilot' })).toBeTruthy()
    })
  })

  it('waits for the user settings before the canvas mounts, so its first fit reads the saved text size', async () => {
    useUserStore.setState({ settings: null, loaded: false })
    document.documentElement.removeAttribute('data-text-size')
    vi.spyOn(api, 'getAppSettings').mockResolvedValue(settings)
    vi.spyOn(api, 'checkCopilot').mockResolvedValue(FOUND)
    mockLayout()
    let answer: (value: UserSettings) => void = () => {}
    vi.spyOn(api, 'getMySettings').mockImplementation(() => new Promise<UserSettings>((resolve) => (answer = resolve)))

    render(<App />)
    // The picker has opened the project, but the settings have not come yet.
    await act(async () => {})
    expect(screen.queryByTestId('canvas')).toBeNull()
    expect(screen.getByRole('status').textContent).toBe('Loading your settings…')

    answer({ ...user, appearance: { theme: 'auto', accent: 'blue', text_size: 'larger' } })
    await vi.waitFor(() => expect(screen.getByTestId('canvas')).toBeTruthy())
    expect(screen.queryByText('Loading your settings…')).toBeNull()
    expect(document.documentElement.getAttribute('data-text-size')).toBe('larger')
  })

  it('opens the canvas after a failed load of the user settings, with the defaults', async () => {
    useUserStore.setState({ settings: null, loaded: false })
    vi.spyOn(api, 'getAppSettings').mockResolvedValue(settings)
    vi.spyOn(api, 'checkCopilot').mockResolvedValue(FOUND)
    vi.spyOn(api, 'getMySettings').mockRejectedValue(new Error('down'))
    mockLayout()

    render(<App />)
    await vi.waitFor(() => expect(screen.getByTestId('canvas')).toBeTruthy())
  })

  it('renders the default layout: the toolbar, the canvas card with the Palette capsule, the panels around it', async () => {
    mockAppLoad()
    render(<App />)

    const project = await screen.findByTestId('project-switcher-button')
    expect(project.textContent).toBe('demo')
    for (const name of ['Projects', 'View', 'Settings', 'History']) expect(screen.getByRole('button', { name })).toBeTruthy()
    expect(screen.getByRole('button', { name: /^Undo/ })).toBeTruthy()

    await vi.waitFor(() => expect(screen.getByTestId('canvas')).toBeTruthy())
    expect(screen.getByRole('toolbar', { name: 'Palette' })).toBeTruthy()
    for (const name of ['Inspector', 'Assistant', 'Files', 'Console', 'Runs', 'History']) {
      expect(screen.getByRole('tab', { name })).toBeTruthy()
    }
    // The Palette is collapsed, and the canvas card has no tab of its own.
    expect(screen.queryByRole('tab', { name: 'Palette' })).toBeNull()
    expect(screen.queryByRole('tab', { name: 'Canvas' })).toBeNull()
    expect(api.getLayout).toHaveBeenCalledWith('demo')
  })

  it('the toolbar shows the sandbox mode from the runtime, before the connection state', async () => {
    mockAppLoad()
    vi.spyOn(api, 'getRuntime').mockResolvedValue({ projects_root: 'C:\\Wocai\\projects', sandbox: false, copilot_version: '1.0.4' })
    render(<App />)
    const state = await screen.findByTestId('sandbox-state')
    expect(state.textContent).toBe('Sandbox off')
    expect(state.closest('header.toolbar')).not.toBeNull()
    expect(state.nextElementSibling?.classList.contains('conn')).toBe(true)
  })

  it('the canvas toolbar has Export project', async () => {
    mockAppLoad()
    render(<App />)
    expect(await screen.findByRole('button', { name: 'Export project' })).toBeTruthy()
  })

  it('keeps Ctrl+Z from undoing behind the Export dialog, and makes the shell inert', async () => {
    mockAppLoad()
    vi.spyOn(api, 'exportProject').mockResolvedValue({
      token: 'abc123', file_name: 'demo.zip', expires_at: '2026-10-18T10:10:00Z', zip_bytes: 10, content_bytes: 20,
      files: 1, left_out: 0, importable: true, warnings: [],
    })
    vi.spyOn(api, 'discardExport').mockResolvedValue(undefined)
    const undo = vi.spyOn(api, 'undo').mockRejectedValue(new Error('stop'))
    render(<App />)
    await screen.findByTestId('canvas')
    act(() =>
      useHistoryStore.setState({
        cursor: { undo: { id: 'e1', summary: 'add stage', command: 'CreateStage', during_runs: [], author: { kind: 'user', id: 'local' } } as never, redo: null },
      }),
    )
    const shell = document.querySelector('.app-shell')!
    const opener = screen.getByRole('button', { name: 'Export project' })
    fireEvent.click(opener)
    const cancel = await screen.findByRole('button', { name: 'Cancel' })
    expect(shell.hasAttribute('inert')).toBe(true)
    expect(document.querySelector('.window-layer')!.hasAttribute('inert')).toBe(true)

    fireEvent.keyDown(cancel, { key: 'z', ctrlKey: true })
    expect(undo).not.toHaveBeenCalled()

    fireEvent.click(cancel)
    expect(shell.hasAttribute('inert')).toBe(false)
    await vi.waitFor(() => expect(document.activeElement).toBe(opener))
    fireEvent.keyDown(opener, { key: 'z', ctrlKey: true })
    expect(undo).toHaveBeenCalledTimes(1)
    act(() => useHistoryStore.getState().resetHistory())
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
    // Mode off: the one mode with script runs.
    vi.spyOn(api, 'getRuntime').mockResolvedValue({ projects_root: 'C:\\Wocai\\projects', sandbox: false, copilot_version: null })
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

  it('in sandbox mode, a request for the Run dialog shows no dialog and leaves the shell usable', async () => {
    mockAppLoad()
    vi.spyOn(api, 'getRuntime').mockResolvedValue({ projects_root: 'C:\\Wocai\\projects', sandbox: true, copilot_version: null })
    render(<App />)
    await screen.findByTestId('sandbox-state')
    act(() => useShellStore.getState().openRunScript({ agent: 'a', path: 'agents/a/workspace/tool.py' }))
    expect(screen.queryByRole('dialog', { name: 'Run script' })).toBeNull()
    expect(document.querySelector('.app-shell')!.hasAttribute('inert')).toBe(false)
    expect(document.querySelector('.window-layer')!.hasAttribute('inert')).toBe(false)
    act(() => useShellStore.getState().closeRunScript())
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
    fireEvent.click(screen.getByRole('button', { name: 'Projects' }))
    expect(confirm).toHaveBeenCalledTimes(1)
    expect(screen.getByTestId('canvas')).toBeTruthy()
    expect(useWindowStore.getState().windows['notes.md']).toBeDefined()

    // The browser's own prompt guards a reload or a closed tab the same way.
    const unload = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(unload)
    expect(unload.defaultPrevented).toBe(true)

    confirm.mockReturnValue(true)
    fireEvent.click(screen.getByRole('button', { name: 'Projects' }))
    // The mocked picker reopens `demo` at once; the switch dropped every window.
    await vi.waitFor(() => expect(useWindowStore.getState().windows).toEqual({}))
  })

  it('leaves the project without asking when no window is dirty', async () => {
    mockAppLoad()
    render(<App />)
    await screen.findByTestId('canvas')
    const confirm = vi.spyOn(window, 'confirm')
    fireEvent.click(screen.getByRole('button', { name: 'Projects' }))
    expect(confirm).not.toHaveBeenCalled()
    const unload = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(unload)
    expect(unload.defaultPrevented).toBe(false)
  })
})
