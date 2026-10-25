import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { RunView } from '../api/runTypes'
import { useRunStore } from '../store/runStore'
import { useShellStore } from '../store/shellStore'
import { RunScriptDialog } from './RunScriptDialog'

const scriptRun: RunView = {
  project: 'demo',
  agent: 'a',
  agent_path: 'agents/a',
  kind: 'script',
  status: 'running',
  created_at: '2026-09-27T10:00:00Z',
  finished_at: null,
  resumed_at: null,
  model: {},
  inputs: [],
  upstream: [],
  stages: [],
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  masking_settings: null, masking_trigger_tokens: null, compaction_settings: null, compaction_trigger_tokens: null,
  reason: null,
  budget: null,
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

  it('a refusal because the environment is not ready opens the Environment panel', async () => {
    vi.spyOn(api, 'startScriptRun').mockRejectedValue(
      new ApiError(409, 'environment_not_ready', 'Installing the environment failed.'),
    )
    const onClose = renderDialog()
    fireEvent.click(screen.getByRole('button', { name: 'Run' }))
    await act(async () => {})
    expect(screen.getByRole('alert').textContent).toContain('Installing the environment failed.')
    expect(openPanel).toHaveBeenCalledWith('environment')
    expect(onClose).not.toHaveBeenCalled()
  })

  it('says that it is starting while the run start waits (an install can come first)', async () => {
    vi.spyOn(api, 'startScriptRun').mockReturnValue(new Promise(() => {}))
    renderDialog()
    expect(screen.queryByRole('status')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(screen.getByRole('status').textContent).toBe('Starting… The environment can install first.')
    expect((screen.getByRole('button', { name: 'Run' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('Cancel closes it', () => {
    const onClose = renderDialog()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onClose).toHaveBeenCalled()
  })
})
