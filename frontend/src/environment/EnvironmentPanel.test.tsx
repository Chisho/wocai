import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { EnvState, EnvironmentView } from '../api/types'
import { useAppStore } from '../store/appStore'
import { useWindowStore } from '../store/windowStore'
import { EnvironmentPanel } from './EnvironmentPanel'
import { useEnvironmentStore } from './environmentStore'

const view = (overrides: Partial<EnvironmentView> = {}): EnvironmentView => ({
  project: 'demo',
  state: 'ready',
  live: null,
  in_path: 'environment/requirements.in',
  txt_path: 'environment/requirements.txt',
  last_failed_log: null,
  logs: [],
  ...overrides,
})

async function renderPanel(initial: EnvironmentView) {
  vi.spyOn(api, 'getEnvironment').mockResolvedValue(initial)
  render(<EnvironmentPanel projectId="demo" />)
  // The load on mount lands.
  await act(async () => {})
}

beforeEach(() => {
  useEnvironmentStore.setState({ views: {}, lines: {} })
  useWindowStore.getState().reset()
  useAppStore.setState({ runtime: { container_name: 'wocai-worker', projects_root: '/data/projects' } })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('EnvironmentPanel', () => {
  const badges: [EnvState, string][] = [
    ['ready', 'Ready'],
    ['stale', 'Not synced'],
    ['not_built', 'Not built'],
    ['failed', 'Failed'],
    ['syncing', 'Syncing…'],
    ['missing', 'No requirements.in'],
  ]
  for (const [state, text] of badges) {
    it(`shows "${text}" for the state ${state}`, async () => {
      await renderPanel(view({ state, live: state === 'syncing' ? 'sync' : null }))
      expect(screen.getByTestId('environment-badge').textContent).toBe(text)
    })
  }

  it('loads the view of its project on mount', async () => {
    await renderPanel(view())
    expect(api.getEnvironment).toHaveBeenCalledWith('demo')
  })

  it('disables Sync and Update while a sync runs', async () => {
    await renderPanel(view({ state: 'syncing', live: 'sync' }))
    expect((screen.getByRole('button', { name: 'Sync' }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: 'Update' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('Sync and Update call the API with the right mode', async () => {
    await renderPanel(view())
    const sync = vi.spyOn(api, 'syncEnvironment').mockResolvedValue(view({ state: 'syncing', live: 'sync' }))
    fireEvent.click(screen.getByRole('button', { name: 'Sync' }))
    await act(async () => {})
    expect(sync).toHaveBeenCalledWith('demo', false)
    expect(screen.getByTestId('environment-badge').textContent).toBe('Syncing…')
    act(() => useEnvironmentStore.getState().applyView(view()))
    fireEvent.click(screen.getByRole('button', { name: 'Update' }))
    await act(async () => {})
    expect(sync).toHaveBeenLastCalledWith('demo', true)
  })

  it('shows the live log lines', async () => {
    await renderPanel(view({ state: 'syncing', live: 'sync' }))
    act(() => {
      useEnvironmentStore.getState().appendLine('demo', 'Resolved 5 packages')
      useEnvironmentStore.getState().appendLine('demo', 'Installed 5 packages')
    })
    expect(screen.getByTestId('environment-live-log').textContent).toBe('Resolved 5 packages\nInstalled 5 packages')
  })

  it('a Failed state links to the failed log', async () => {
    const log = 'environment/logs/20260927-100000-sync.log'
    await renderPanel(
      view({
        state: 'failed',
        last_failed_log: log,
        logs: [{ name: '20260927-100000-sync.log', path: log, mode: 'sync', ok: false }],
      }),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Open the failed log' }))
    expect(Object.keys(useWindowStore.getState().windows)).toContain(log)
  })

  it('opens requirements.in and requirements.txt in file windows', async () => {
    await renderPanel(view())
    fireEvent.click(screen.getByRole('button', { name: 'requirements.in' }))
    fireEvent.click(screen.getByRole('button', { name: 'requirements.txt' }))
    const open = Object.keys(useWindowStore.getState().windows)
    expect(open).toContain('environment/requirements.in')
    expect(open).toContain('environment/requirements.txt')
  })

  it('lists each past log with Open and Delete; Delete asks, then calls the API', async () => {
    const logs = [
      {
        name: '20260927-100100-update.log',
        path: 'environment/logs/20260927-100100-update.log',
        mode: 'update' as const,
        ok: true,
      },
      {
        name: '20260927-100000-sync.log',
        path: 'environment/logs/20260927-100000-sync.log',
        mode: 'sync' as const,
        ok: false,
      },
    ]
    await renderPanel(view({ logs }))
    const rows = screen.getAllByTestId('environment-log')
    expect(rows).toHaveLength(2)
    expect(rows[0].textContent).toContain('20260927-100100-update.log')
    expect(screen.getAllByRole('button', { name: 'Open' })).toHaveLength(2)

    fireEvent.click(screen.getAllByRole('button', { name: 'Open' })[1])
    expect(Object.keys(useWindowStore.getState().windows)).toContain(logs[1].path)

    const remove = vi.spyOn(api, 'deleteEnvironmentLog').mockResolvedValue(view({ logs: [logs[0]] }))
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    fireEvent.click(screen.getAllByRole('button', { name: 'Delete' })[1])
    expect(remove).not.toHaveBeenCalled()
    fireEvent.click(screen.getAllByRole('button', { name: 'Delete' })[1])
    await act(async () => {})
    expect(confirm).toHaveBeenCalledTimes(2)
    expect(remove).toHaveBeenCalledWith('demo', '20260927-100000-sync.log')
    expect(screen.getAllByTestId('environment-log')).toHaveLength(1)
  })

  it('links the environment folder and each log to VS Code', async () => {
    await renderPanel(
      view({ logs: [{ name: 'a-sync.log', path: 'environment/logs/a-sync.log', mode: 'sync', ok: true }] }),
    )
    const hrefs = screen.getAllByRole('link').map((link) => link.getAttribute('href') ?? '')
    expect(hrefs.some((href) => href.endsWith('/demo/environment'))).toBe(true)
    expect(hrefs.some((href) => href.endsWith('/demo/environment/logs/a-sync.log:1'))).toBe(true)
  })
})
