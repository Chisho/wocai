import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { RunView } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useRunStore } from '../store/runStore'
import { useShellStore } from '../store/shellStore'
import { RunScriptDialog, RunScriptHost } from './RunScriptDialog'

const scriptRun: RunView = {
  project: 'demo',
  agent: 'a',
  agent_path: 'agents/a',
  kind: 'script',
  status: 'running',
  created_at: '2026-09-27T10:00:00Z',
  finished_at: null,
  resumed_at: null,
  model: null,
  inputs: [],
  upstream: [],
  stages: [],
  reason: null,
  script_limits: null,
  script: {
    path: 'agents/a/workspace/tool.py',
    args: ['x', 'y z'],
    exit_code: null,
    ended: null,
    duration_s: null,
    made: [],
    made_truncated: false,
    made_hidden: 0,
  },
  stage_run: null,
  run_id: '20260927-100000-script',
}

const openPanel = vi.fn()

beforeEach(() => {
  useRunStore.getState().resetRuns()
  openPanel.mockReset()
  useShellStore.setState({ opener: openPanel })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function renderDialog(onClose = vi.fn()) {
  render(<RunScriptDialog project="demo" agent="a" path="agents/a/workspace/tool.py" onClose={onClose} />)
  return onClose
}

describe('RunScriptDialog', () => {
  it('splits the arguments, starts the script run and opens the run in the monitor', async () => {
    const start = vi.spyOn(api, 'startScriptRun').mockResolvedValue(scriptRun)
    const onClose = renderDialog()
    fireEvent.change(screen.getByLabelText('Arguments'), { target: { value: 'x "y z"' } })
    fireEvent.click(screen.getByRole('button', { name: 'Run' }))
    await act(async () => {})
    expect(start).toHaveBeenCalledWith('demo', 'a', 'agents/a/workspace/tool.py', ['x', 'y z'])
    expect(useRunStore.getState().runs[scriptRun.run_id]).toEqual(scriptRun)
    expect(openPanel).toHaveBeenCalledWith('runs')
    expect(onClose).toHaveBeenCalled()
  })

  it('shows an unclosed quote and does not call the API', () => {
    const start = vi.spyOn(api, 'startScriptRun')
    const onClose = renderDialog()
    fireEvent.change(screen.getByLabelText('Arguments'), { target: { value: '"a' } })
    fireEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(screen.getByRole('alert').textContent).toContain('unclosed quote')
    expect(start).not.toHaveBeenCalled()
    expect(onClose).not.toHaveBeenCalled()
  })

  it('shows a refusal of the server and stays open', async () => {
    vi.spyOn(api, 'startScriptRun').mockRejectedValue(
      new ApiError(409, 'run_in_progress', 'Agent a already has a run in progress.'),
    )
    const onClose = renderDialog()
    fireEvent.click(screen.getByRole('button', { name: 'Run' }))
    await act(async () => {})
    expect(screen.getByRole('alert').textContent).toContain('Agent a already has a run in progress.')
    expect(onClose).not.toHaveBeenCalled()
  })

  it('says that it is starting while the run start waits', async () => {
    vi.spyOn(api, 'startScriptRun').mockReturnValue(new Promise(() => {}))
    renderDialog()
    expect(screen.queryByRole('status')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(screen.getByRole('status').textContent).toBe('Starting…')
    expect((screen.getByRole('button', { name: 'Run' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('Cancel closes it', () => {
    const onClose = renderDialog()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onClose).toHaveBeenCalled()
  })
})

describe('RunScriptHost', () => {
  const runtime = (sandbox: boolean) => ({ projects_root: 'C:\\Wocai\\projects', sandbox, copilot_version: null })
  beforeEach(() => useShellStore.setState({ runScript: { agent: 'a', path: 'agents/a/workspace/tool.py' } }))
  afterEach(() => {
    useShellStore.setState({ runScript: null })
    useAppStore.setState({ runtime: null })
  })

  it('in mode off, opens the Run dialog for the script that a Run button asked for', () => {
    useAppStore.setState({ runtime: runtime(false) })
    render(<RunScriptHost projectId="demo" />)
    expect(screen.getByRole('dialog', { name: 'Run script' })).toBeTruthy()
  })

  it('in sandbox mode, and while the runtime loads, shows no Run dialog', () => {
    useAppStore.setState({ runtime: runtime(true) })
    render(<RunScriptHost projectId="demo" />)
    expect(screen.queryByRole('dialog')).toBeNull()
    cleanup()

    useAppStore.setState({ runtime: null })
    render(<RunScriptHost projectId="demo" />)
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})
