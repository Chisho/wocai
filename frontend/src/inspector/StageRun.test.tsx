import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { RunView, StageRunPlan } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { useRunStore } from '../store/runStore'
import { useToastStore } from '../store/toastStore'
import { formatWhen } from '../time'
import { StageRun } from './StageRun'

const stage: NodeView = {
  id: 'agents/a/workflow/20-classify',
  type: 'stage',
  path: 'agents/a/workflow/20-classify',
  position: null,
  parent: 'agents/a',
  label: '20-classify',
  status: 'ok',
  description: null,
  resolved_path: null,
  stale: null,
  template_error: null,
}

const plan = (overrides: Partial<StageRunPlan>): StageRunPlan => ({
  stage: '20-classify',
  position: 2,
  total: 3,
  source: 'r1',
  stages: [{ folder: '10-extract', made_in: 'r1', finished_at: '2026-10-25T09:00:00Z', files: 2 }],
  files: 2,
  bytes: 2048,
  warnings: [],
  refusal: null,
  ...overrides,
})

const run = (overrides: Partial<RunView> & { run_id: string }): RunView => ({
  project: 'demo',
  agent: 'a',
  agent_path: 'agents/a',
  kind: 'agent',
  status: 'running',
  created_at: '2026-10-25T10:00:00Z',
  finished_at: null,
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

const changed = (payload: RunView, seq: number) =>
  useRunStore.getState().applyRunEvent({
    type: 'run.changed',
    seq,
    payload,
    author: { kind: 'agent_run', id: payload.run_id },
  })

beforeEach(() => {
  useCanvasStore.getState().reset()
  useCanvasStore.setState({ projectId: 'demo' })
  useRunStore.getState().resetRuns()
  useToastStore.getState().reset()
  vi.restoreAllMocks()
})

afterEach(() => cleanup())

describe('StageRun', () => {
  it('StageRun shows the source line, the first-stage line, the refusal and the warnings, and fetches again on run.changed', async () => {
    const warning = 'Stage 10-extract declared no result in run r1, so nothing of it was copied.'
    const getPlan = vi.spyOn(api, 'getStageRunPlan').mockResolvedValue(plan({ warnings: [warning] }))
    const { unmount } = render(<StageRun projectId="demo" stage={stage} />)

    const when = formatWhen('2026-10-25T09:00:00Z', new Date())
    expect(await screen.findByText(`Uses the results of 10-extract from run r1 (finished ${when})`)).toBeTruthy()
    expect(screen.getByText(warning)).toBeTruthy()
    expect(getPlan).toHaveBeenCalledWith('demo', 'a', '20-classify')
    expect(getPlan).toHaveBeenCalledTimes(1)

    // A run of this agent changed: the plan is read again.
    act(() => changed(run({ run_id: 'r2' }), 1))
    await act(async () => {})
    expect(getPlan).toHaveBeenCalledTimes(2)
    // A frame that changes no status, and a run of another agent, do not.
    act(() => changed(run({ run_id: 'r2', usage: { prompt_tokens: 5, completion_tokens: 1, cached_tokens: 0 } }), 2))
    act(() => changed(run({ run_id: 'b1', agent: 'b', agent_path: 'agents/b' }), 3))
    await act(async () => {})
    expect(getPlan).toHaveBeenCalledTimes(2)
    unmount()

    // Three stages before it: "to"; the time is the one of the last of them.
    getPlan.mockResolvedValue(
      plan({
        stage: '40-check',
        stages: [
          { folder: '10-extract', made_in: 'r1', finished_at: '2026-10-25T08:00:00Z', files: 1 },
          { folder: '20-classify', made_in: 'r1', finished_at: '2026-10-25T08:30:00Z', files: 1 },
          { folder: '30-report', made_in: 'r1', finished_at: '2026-10-25T09:00:00Z', files: 1 },
        ],
      }),
    )
    const fortieth = { ...stage, id: 'agents/a/workflow/40-check', path: 'agents/a/workflow/40-check', label: '40-check' }
    const second = render(<StageRun projectId="demo" stage={fortieth} />)
    expect(
      await screen.findByText(`Uses the results of 10-extract to 30-report from run r1 (finished ${when})`),
    ).toBeTruthy()
    second.unmount()

    getPlan.mockResolvedValue(plan({ stage: '10-extract', position: 1, source: null, stages: [], files: 0, bytes: 0 }))
    const first = { ...stage, id: 'agents/a/workflow/10-extract', path: 'agents/a/workflow/10-extract', label: '10-extract' }
    const third = render(<StageRun projectId="demo" stage={first} />)
    expect(await screen.findByText('First stage: uses only the wired inputs')).toBeTruthy()
    third.unmount()

    const refusal =
      'Stage 20-classify needs the results of 10-extract. No run has finished 10-extract. Run the agent, or run stage 10-extract first.'
    getPlan.mockResolvedValue(
      plan({ source: null, stages: [], files: 0, bytes: 0, refusal: { code: 'upstream_not_produced', message: refusal } }),
    )
    render(<StageRun projectId="demo" stage={stage} />)
    expect(await screen.findByText(refusal)).toBeTruthy()
    expect(screen.queryByText(/^Uses the results/)).toBeNull()
  })

  it('reads the plan again when agent.json changes (the plan checks the model)', async () => {
    const getPlan = vi.spyOn(api, 'getStageRunPlan').mockResolvedValue(plan({}))
    render(<StageRun projectId="demo" stage={stage} />)
    await screen.findByText(/^Uses the results of 10-extract/)
    expect(getPlan).toHaveBeenCalledTimes(1)

    act(() =>
      useCanvasStore.getState().applyEvent({
        type: 'file.changed',
        seq: 1,
        payload: { path: 'agents/a/agent.json' },
        author: { kind: 'user', id: 'local' },
      }),
    )
    await act(async () => {})
    expect(getPlan).toHaveBeenCalledTimes(2)
    // A change of another file does not.
    act(() =>
      useCanvasStore.getState().applyEvent({
        type: 'file.changed',
        seq: 2,
        payload: { path: 'agents/a/soul.md' },
        author: { kind: 'user', id: 'local' },
      }),
    )
    await act(async () => {})
    expect(getPlan).toHaveBeenCalledTimes(2)
  })

  it('sends one start at a time: a second press while the first is pending does nothing', async () => {
    vi.spyOn(api, 'getStageRunPlan').mockResolvedValue(plan({}))
    let answer!: (value: RunView) => void
    const start = vi
      .spyOn(api, 'startStageRun')
      .mockReturnValue(new Promise<RunView>((resolve) => (answer = resolve)))
    render(<StageRun projectId="demo" stage={stage} />)

    const button = await screen.findByRole('button', { name: 'Run this stage' })
    fireEvent.click(button)
    fireEvent.click(button)
    expect(start).toHaveBeenCalledTimes(1)
    expect(useToastStore.getState().toasts).toEqual([])

    await act(async () => answer(run({ run_id: 't1', kind: 'stage', status: 'finished' })))
    fireEvent.click(button)
    expect(start).toHaveBeenCalledTimes(2)
  })

  it('sends a start again after a refusal: the busy guard resets', async () => {
    vi.spyOn(api, 'getStageRunPlan').mockResolvedValue(plan({}))
    const start = vi
      .spyOn(api, 'startStageRun')
      .mockRejectedValueOnce(new Error("Agent 'a' already has a run in progress"))
      .mockResolvedValueOnce(run({ run_id: 't1', kind: 'stage' }))
    render(<StageRun projectId="demo" stage={stage} />)

    const button = await screen.findByRole('button', { name: 'Run this stage' })
    fireEvent.click(button)
    await act(async () => {})
    expect(start).toHaveBeenCalledTimes(1)
    expect(useToastStore.getState().toasts).toHaveLength(1)

    fireEvent.click(button)
    await act(async () => {})
    expect(start).toHaveBeenCalledTimes(2)
    expect(useRunStore.getState().runs.t1).toBeDefined()
  })

  it('"Run this stage" starts a stage run, and a refusal shows as a toast', async () => {
    vi.spyOn(api, 'getStageRunPlan').mockResolvedValue(plan({}))
    const start = vi.spyOn(api, 'startStageRun').mockResolvedValueOnce(run({ run_id: 't1', kind: 'stage' }))
    render(<StageRun projectId="demo" stage={stage} />)

    fireEvent.click(await screen.findByRole('button', { name: 'Run this stage' }))
    expect(start).toHaveBeenCalledWith('demo', 'a', '20-classify')
    await act(async () => {})
    expect(useRunStore.getState().runs.t1).toBeDefined()

    start.mockRejectedValueOnce(new Error("Agent 'a' already has a run in progress"))
    fireEvent.click(screen.getByRole('button', { name: 'Run this stage' }))
    await act(async () => {})
    expect(useToastStore.getState().toasts.map((toast) => toast.message)).toEqual([
      "Agent 'a' already has a run in progress",
    ])
  })
})
