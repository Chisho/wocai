import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import type { RunView, StageState } from '../api/runTypes'
import { useWindowStore } from '../store/windowStore'
import { StageTimeline } from './StageTimelineView'

const stage = (over: Partial<StageState>): StageState => ({
  folder: '10-extract',
  status: 'finished',
  attempts: 1,
  started_at: '2026-10-27T10:00:00Z',
  finished_at: '2026-10-27T10:01:05Z',
  time_limit_s: 1_200,
  session_file: null,
  sandbox: null,
  copilot_version: null,
  outputs: [],
  reason: null,
  ended_by: 'finish_stage',
  ...over,
})

const run = (stages: StageState[]): RunView =>
  ({ agent: 'a', agent_path: 'agents/a', run_id: 'r1', stages }) as unknown as RunView

beforeEach(() => useWindowStore.getState().reset())
afterEach(() => cleanup())

const row = (folder: string) => screen.getByText(folder).closest('li')!

describe('StageTimeline', () => {
  it('shows the time of each stage, and nothing about tokens', () => {
    render(<StageTimeline run={run([stage({})])} />)
    expect(row('10-extract').textContent).toContain('1m 05s')
    expect(row('10-extract').textContent).not.toMatch(/tok|cached|calls/)
  })

  it('names how a stage ended when it did not end with finish-stage', () => {
    render(
      <StageTimeline
        run={run([
          stage({ folder: '10-done' }),
          stage({ folder: '20-prose', status: 'failed', ended_by: 'no_result', reason: 'Copilot ended without `wocai finish-stage`.' }),
          stage({ folder: '30-broken', status: 'failed', ended_by: 'copilot_error', reason: 'not logged in' }),
          stage({ folder: '40-slow', status: 'failed', ended_by: 'time_limit', reason: 'The stage passed its time limit of 20 min.' }),
        ])}
      />,
    )
    expect(row('10-done').querySelector('.stage-ended')).toBeNull()
    expect(within(row('20-prose')).getByText('Ended without finish-stage')).toBeTruthy()
    expect(within(row('30-broken')).getByText('Copilot error')).toBeTruthy()
    expect(row('30-broken').textContent).toContain('not logged in')
    expect(within(row('40-slow')).getByText('Time limit')).toBeTruthy()
    expect(within(row('40-slow')).getByRole('alert').textContent).toBe(
      'Hard stop — this stage passed its time limit of 20 min. Raise the time limit in the agent’s settings, then resume.',
    )
  })

  it('has a Copilot session link when the stage has a session file; the link opens it', () => {
    render(
      <StageTimeline
        run={run([
          stage({ folder: '10-shared', session_file: '10-shared/copilot-session.md' }),
          stage({ folder: '20-none' }),
        ])}
      />,
    )
    expect(within(row('20-none')).queryByRole('button', { name: 'Copilot session' })).toBeNull()
    fireEvent.click(within(row('10-shared')).getByRole('button', { name: 'Copilot session' }))
    expect(useWindowStore.getState().windows['agents/a/runs/r1/10-shared/copilot-session.md']).toBeDefined()
  })
})
