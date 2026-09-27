import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import type { RunView } from '../api/runTypes'
import { useRunStore } from '../store/runStore'
import { RunMonitor } from './RunMonitor'

const base: RunView = {
  project: 'demo',
  agent: 'a',
  agent_path: 'agents/a',
  kind: 'agent',
  status: 'finished',
  created_at: '2026-09-27T10:00:00Z',
  finished_at: '2026-09-27T10:00:05Z',
  resumed_at: null,
  model: { label: 'm', name: 'm' },
  inputs: [],
  upstream: [],
  stages: [],
  usage: { prompt_tokens: 0, completion_tokens: 0 },
  usage_known: true,
  reason: null,
  budget: null,
  script_limits: null,
  script: null,
  run_id: 'r1',
}

const scriptRun: RunView = {
  ...base,
  run_id: 's1',
  kind: 'script',
  status: 'running',
  created_at: '2026-09-27T11:00:00Z',
  finished_at: null,
  script: {
    path: 'agents/a/workspace/tool.py',
    args: ['--fast'],
    exit_code: null,
    ended: null,
    duration_s: null,
    made: [],
    made_truncated: false,
  },
}

beforeEach(() => useRunStore.getState().resetRuns())
afterEach(() => cleanup())

describe('RunMonitor', () => {
  it('shows a script badge on a script run, and none on an agent run', () => {
    useRunStore.getState().replaceRuns([base, scriptRun])
    render(<RunMonitor projectId="demo" />)
    expect(screen.getAllByText('script')).toHaveLength(1)
    const row = screen.getByText('script').closest('li')
    expect(row?.textContent).toContain('agents/a/workspace/tool.py')
  })

  it('shows the script path and the exit code in place of the stage list', () => {
    useRunStore.getState().replaceRuns([
      { ...scriptRun, status: 'finished', script: { ...scriptRun.script!, exit_code: 3, ended: 'exit', duration_s: 1.5 } },
    ])
    render(<RunMonitor projectId="demo" />)
    // A finished run starts collapsed: open it.
    fireEvent.click(screen.getByRole('button', { name: 'a' }))
    const detail = screen.getByTestId('run-script-detail')
    expect(detail.textContent).toContain('agents/a/workspace/tool.py --fast')
    expect(detail.textContent).toContain('exit code 3')
  })
})
