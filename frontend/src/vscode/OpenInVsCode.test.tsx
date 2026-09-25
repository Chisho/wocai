import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { AppSettings } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useHostPathDialogStore } from '../store/hostPathDialogStore'
import { OpenInVsCode } from './OpenInVsCode'

// `openVscodeLink` drives a real DOM click that a browser would hand off to
// the OS's protocol handler — nothing jsdom can meaningfully do with it, so
// every test stubs it and asserts on the URL it was asked to open instead of
// exercising jsdom's own (unimplemented) navigation.
vi.mock('../vscode', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../vscode')>()
  return { ...actual, openVscodeLink: vi.fn() }
})
import { openVscodeLink } from '../vscode'

function appSettings(overrides: Partial<AppSettings> = {}): AppSettings {
  return {
    version: 1,
    assistant_model: 'z-ai/glm-5.3-flash',
    host_projects_path: null,
    defaults: {} as never,
    ...overrides,
  }
}

beforeEach(() => {
  useAppStore.setState({ settings: null, models: [], loaded: false })
  useHostPathDialogStore.setState({ openId: null, saving: false })
  vi.clearAllMocks()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('OpenInVsCode', () => {
  it('renders a real link directly once the host path is set', () => {
    useAppStore.setState({ settings: appSettings({ host_projects_path: 'D:\\Wocai\\projects' }) })

    render(<OpenInVsCode projectId="demo" relpath="agents/a/soul.md" label="VS Code" />)

    const link = screen.getByRole('link', { name: 'VS Code' })
    expect(link.getAttribute('href')).toBe('vscode://file/D:/Wocai/projects/demo/agents/a/soul.md')
  })

  it('with no host path, pressing the button opens the inline dialog instead of a link', () => {
    useAppStore.setState({ settings: appSettings({ host_projects_path: null }) })

    render(<OpenInVsCode projectId="demo" relpath="agents/a/soul.md" label="VS Code" />)

    expect(screen.queryByRole('link', { name: 'VS Code' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'VS Code' }))

    expect(screen.getByRole('dialog', { name: 'Host projects path' })).toBeTruthy()
  })

  it('Escape cancels the dialog and returns focus to the button', () => {
    useAppStore.setState({ settings: appSettings({ host_projects_path: null }) })

    render(<OpenInVsCode projectId="demo" label="VS Code" />)
    const button = screen.getByRole('button', { name: 'VS Code' })
    fireEvent.click(button)
    const dialog = screen.getByRole('dialog', { name: 'Host projects path' })

    fireEvent.keyDown(dialog, { key: 'Escape' })

    expect(screen.queryByRole('dialog', { name: 'Host projects path' })).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('Cancel closes the dialog and returns focus to the button', () => {
    useAppStore.setState({ settings: appSettings({ host_projects_path: null }) })

    render(<OpenInVsCode projectId="demo" label="VS Code" />)
    const button = screen.getByRole('button', { name: 'VS Code' })
    fireEvent.click(button)

    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(screen.queryByRole('dialog', { name: 'Host projects path' })).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('refuses a relative path without calling the server', () => {
    useAppStore.setState({ settings: appSettings({ host_projects_path: null }) })
    const saveSpy = vi.spyOn(api, 'saveAppSettings')

    render(<OpenInVsCode projectId="demo" label="VS Code" />)
    fireEvent.click(screen.getByRole('button', { name: 'VS Code' }))
    fireEvent.change(screen.getByPlaceholderText('D:\\Wocai\\projects'), {
      target: { value: 'Wocai/projects' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))

    expect(screen.getByRole('alert').textContent).toMatch(/absolute/)
    expect(saveSpy).not.toHaveBeenCalled()
  })

  it('Save re-fetches current settings, sends only host_projects_path, updates the store and opens the link', async () => {
    const current = appSettings({ host_projects_path: null, assistant_model: 'kept-model' })
    const saved = appSettings({ host_projects_path: '/home/you/wocai/projects', assistant_model: 'kept-model' })
    useAppStore.setState({ settings: current })
    vi.spyOn(api, 'getAppSettings').mockResolvedValue(current)
    const saveSpy = vi.spyOn(api, 'saveAppSettings').mockResolvedValue(saved)

    render(<OpenInVsCode projectId="demo" relpath="files/in.csv" label="VS Code" />)
    fireEvent.click(screen.getByRole('button', { name: 'VS Code' }))
    fireEvent.change(screen.getByPlaceholderText('D:\\Wocai\\projects'), {
      target: { value: '/home/you/wocai/projects' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))

    await vi.waitFor(() =>
      expect(saveSpy).toHaveBeenCalledWith({ ...current, host_projects_path: '/home/you/wocai/projects' }),
    )
    // Nothing else the current settings held was clobbered.
    expect(saveSpy.mock.calls[0][0].assistant_model).toBe('kept-model')
    await vi.waitFor(() => expect(useAppStore.getState().settings).toEqual(saved))
    expect(openVscodeLink).toHaveBeenCalledWith('vscode://file/home/you/wocai/projects/demo/files/in.csv')
    expect(screen.queryByRole('dialog', { name: 'Host projects path' })).toBeNull()
  })

  it('keeps one host-path dialog open at a time: opening a second closes the first', () => {
    useAppStore.setState({ settings: appSettings({ host_projects_path: null }) })
    render(
      <>
        <OpenInVsCode projectId="demo" relpath="agents/a" label="First" />
        <OpenInVsCode projectId="demo" relpath="agents/b" label="Second" />
      </>,
    )

    fireEvent.click(screen.getByRole('button', { name: 'First' }))
    fireEvent.change(screen.getByPlaceholderText('D:\\Wocai\\projects'), { target: { value: 'half-typed' } })
    fireEvent.click(screen.getByRole('button', { name: 'Second' }))

    const dialogs = screen.getAllByRole('dialog', { name: 'Host projects path' })
    expect(dialogs).toHaveLength(1)
    expect(dialogs[0].closest('.vscode-dialog-anchor')?.textContent).toContain('Second')
    expect((screen.getByPlaceholderText('D:\\Wocai\\projects') as HTMLInputElement).value).toBe('')
  })

  it('does not open a second dialog while the first one is saving', async () => {
    useAppStore.setState({ settings: appSettings({ host_projects_path: null }) })
    let resolveGet: (value: AppSettings) => void = () => {}
    vi.spyOn(api, 'getAppSettings').mockImplementation(() => new Promise((resolve) => (resolveGet = resolve)))
    const saveSpy = vi.spyOn(api, 'saveAppSettings').mockRejectedValue(new Error('refused'))
    render(
      <>
        <OpenInVsCode projectId="demo" relpath="agents/a" label="First" />
        <OpenInVsCode projectId="demo" relpath="agents/b" label="Second" />
      </>,
    )

    fireEvent.click(screen.getByRole('button', { name: 'First' }))
    fireEvent.change(screen.getByPlaceholderText('D:\\Wocai\\projects'), {
      target: { value: '/home/you/wocai/projects' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    fireEvent.click(screen.getByRole('button', { name: 'Second' }))
    const dialog = screen.getByRole('dialog', { name: 'Host projects path' })
    expect(dialog.closest('.vscode-dialog-anchor')?.textContent).toContain('First')

    // Settle the save (refused, so the dialog stays) before the test ends.
    resolveGet(appSettings({ host_projects_path: null }))
    await vi.waitFor(() => expect(saveSpy).toHaveBeenCalled())
    expect(await screen.findByRole('alert')).toBeTruthy()
  })

  it('Escape (and Cancel) do nothing while a save is in flight', async () => {
    useAppStore.setState({ settings: appSettings({ host_projects_path: null }) })
    let resolveGet: (value: AppSettings) => void = () => {}
    vi.spyOn(api, 'getAppSettings').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveGet = resolve
        }),
    )
    const saveSpy = vi.spyOn(api, 'saveAppSettings')

    render(<OpenInVsCode projectId="demo" label="VS Code" />)
    const button = screen.getByRole('button', { name: 'VS Code' })
    fireEvent.click(button)
    fireEvent.change(screen.getByPlaceholderText('D:\\Wocai\\projects'), {
      target: { value: '/home/you/wocai/projects' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))

    // The save is now in flight — `getAppSettings` has not resolved — so
    // both controls that would otherwise abandon it are disabled.
    const dialog = screen.getByRole('dialog', { name: 'Host projects path' })
    expect((screen.getByRole('button', { name: 'Cancel' }) as HTMLButtonElement).disabled).toBe(true)

    fireEvent.keyDown(dialog, { key: 'Escape' })
    expect(screen.getByRole('dialog', { name: 'Host projects path' })).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.getByRole('dialog', { name: 'Host projects path' })).toBeTruthy()
    expect(screen.getByPlaceholderText('D:\\Wocai\\projects')).toBeTruthy()

    // Let the request settle so it cannot leak into another test.
    resolveGet(appSettings({ host_projects_path: null }))
    await vi.waitFor(() => expect(saveSpy).toHaveBeenCalled())
  })

  it('a stale save resolving after a newer one started does not open its link or touch the store', async () => {
    const initial = appSettings({ host_projects_path: null, assistant_model: 'kept-model' })
    useAppStore.setState({ settings: initial })
    let resolveFirstGet: (value: AppSettings) => void = () => {}
    const firstGet = new Promise<AppSettings>((resolve) => {
      resolveFirstGet = resolve
    })
    const getSpy = vi
      .spyOn(api, 'getAppSettings')
      .mockImplementationOnce(() => firstGet)
      .mockImplementationOnce(() => Promise.resolve(initial))
    // Echoes back whatever each attempt asked to save, so each attempt's own
    // path is traceable through to what it would have applied.
    const saveSpy = vi
      .spyOn(api, 'saveAppSettings')
      .mockImplementation((body) => Promise.resolve(body as AppSettings))

    const { container } = render(<OpenInVsCode projectId="demo" relpath="files/in.csv" label="VS Code" />)
    fireEvent.click(screen.getByRole('button', { name: 'VS Code' }))
    const input = screen.getByPlaceholderText('D:\\Wocai\\projects')
    const form = container.querySelector('form') as HTMLFormElement

    // Attempt "one" starts and stalls on its own `getAppSettings()` — the
    // Cancel/Escape fix above means the UI itself can no longer start a
    // second attempt while this one is in flight, so the second `submit` is
    // fired directly on the form (bypassing the Save button's `disabled`)
    // to prove the token guard holds even if some future control reopened
    // this path.
    fireEvent.change(input, { target: { value: '/one' } })
    fireEvent.submit(form)

    fireEvent.change(input, { target: { value: '/two' } })
    fireEvent.submit(form)

    await vi.waitFor(() => expect(openVscodeLink).toHaveBeenCalledWith('vscode://file/two/demo/files/in.csv'))
    expect(useAppStore.getState().settings?.host_projects_path).toBe('/two')

    // "one" finally answers, long after "two" has already won.
    resolveFirstGet(initial)
    await vi.waitFor(() => expect(getSpy).toHaveBeenCalledTimes(2))
    await vi.waitFor(() => expect(saveSpy).toHaveBeenCalledTimes(2))

    // Its own callback found itself stale and applied nothing.
    expect(openVscodeLink).toHaveBeenCalledTimes(1)
    expect(openVscodeLink).not.toHaveBeenCalledWith('vscode://file/one/demo/files/in.csv')
    expect(useAppStore.getState().settings?.host_projects_path).toBe('/two')
  })

  it('shows the server error inline and leaves the dialog open on failure', async () => {
    useAppStore.setState({ settings: appSettings({ host_projects_path: null }) })
    vi.spyOn(api, 'getAppSettings').mockRejectedValue(new Error('down'))

    render(<OpenInVsCode projectId="demo" label="VS Code" />)
    fireEvent.click(screen.getByRole('button', { name: 'VS Code' }))
    fireEvent.change(screen.getByPlaceholderText('D:\\Wocai\\projects'), {
      target: { value: '/home/you/wocai/projects' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))

    expect(await screen.findByText('down')).toBeTruthy()
    expect(screen.getByRole('dialog', { name: 'Host projects path' })).toBeTruthy()
  })
})
