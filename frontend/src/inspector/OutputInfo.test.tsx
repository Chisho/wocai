import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { RunView, StaleNote } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { staleSentence } from '../canvas/stale'
import { useRunStore } from '../store/runStore'
import { formatWhen } from '../time'
import { OutputInfo } from './OutputInfo'

const output = (overrides: Partial<NodeView>): NodeView => ({
  id: 'out:agents/a:report.md',
  type: 'output',
  path: 'agents/a/agent.json',
  position: null,
  parent: 'agents/a',
  label: 'report.md',
  status: 'ok',
  description: null,
  resolved_path: 'agents/a/runs/r1/report.md',
  stale: null,
  template_error: null,
  ...overrides,
})

const FINISHED = '2026-10-25T09:00:00Z'

const run = (overrides: Partial<RunView> & { run_id: string }): RunView => ({
  project: 'demo',
  agent: 'a',
  agent_path: 'agents/a',
  kind: 'agent',
  status: 'finished',
  created_at: '2026-10-25T08:00:00Z',
  finished_at: FINISHED,
  resumed_at: null,
  model: { label: 'm', name: 'm' },
  inputs: [],
  upstream: [],
  stages: [],
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  masking_settings: null,
  masking_trigger_tokens: null,
  compaction_settings: null,
  compaction_trigger_tokens: null,
  reason: null,
  budget: null,
  script_limits: null,
  script: null,
  stage_run: null,
  ...overrides,
})

beforeEach(() => {
  useRunStore.getState().resetRuns()
  vi.restoreAllMocks()
})

afterEach(() => cleanup())

describe('OutputInfo', () => {
  it('OutputInfo shows the run line, the placeholder text and the stale sentence', async () => {
    const when = formatWhen(FINISHED, new Date())
    const stageRun = run({
      run_id: 't1',
      kind: 'stage',
      stage_run: {
        stage: '20-classify',
        position: 2,
        total: 3,
        source: 'r1',
        copied: [],
        copy_done: true,
        copied_files: 1,
        copied_bytes: 10,
        warnings: [],
      },
    })
    const list = vi.spyOn(api, 'listAgentRuns').mockResolvedValue({ runs: [run({ run_id: 'r1' }), stageRun] })

    // The file of an agent run: the runs are read on mount.
    const first = render(<OutputInfo projectId="demo" node={output({})} />)
    expect(await screen.findByText(`Shows the file of run r1 (agent run, finished ${when})`)).toBeTruthy()
    expect(list).toHaveBeenCalledWith('demo', 'a')
    expect(screen.queryByText(/^Stale\./)).toBeNull()
    first.unmount()

    // The file of a stage run, and stale.
    const note: StaleNote = {
      run: 't1',
      made_by: '20-classify',
      stage: '10-extract',
      based_on: '2026-10-25T07:00:00Z',
      stage_run: 't2',
      since: '2026-10-25T10:00:00Z',
    }
    const second = render(
      <OutputInfo projectId="demo" node={output({ resolved_path: 'agents/a/runs/t1/report.md', stale: note })} />,
    )
    expect(
      await screen.findByText(`Shows the file of run t1 (stage run of 20-classify, finished ${when})`),
    ).toBeTruthy()
    expect(screen.getByText(staleSentence(note))).toBeTruthy()
    second.unmount()

    render(<OutputInfo projectId="demo" node={output({ status: 'placeholder', resolved_path: null })} />)
    expect(
      screen.getByText(
        'Not produced yet. This Output shows the file of the newest successful agent run, or of a newer successful stage run that made it. That run has no file of this name.',
      ),
    ).toBeTruthy()
    expect(screen.queryByText(/^Shows the file/)).toBeNull()
  })
})
