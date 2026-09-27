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
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  masking_settings: null, masking_trigger_tokens: null,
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

  it('shows the cache hit rate beside the spend only when the provider reported the cache', () => {
    const usage = { prompt_tokens: 1_000, completion_tokens: 20, cached_tokens: 820 }
    useRunStore.getState().replaceRuns([
      { ...base, run_id: 'r1', agent: 'reported', usage, cache_reported: true },
      { ...base, run_id: 'r2', agent: 'silent', usage, cache_reported: false },
      { ...base, run_id: 'r3', agent: 'unknown', usage, cache_reported: true, usage_known: false },
    ])
    render(<RunMonitor projectId="demo" />)
    const row = (agent: string) => screen.getByRole('button', { name: agent }).closest('li')!
    expect(row('reported').textContent).toContain('82% cached')
    expect(row('silent').textContent).not.toContain('cached')
    expect(row('unknown').textContent).not.toContain('cached')
  })
})
