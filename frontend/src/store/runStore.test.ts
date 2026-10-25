import { beforeEach, describe, expect, it } from 'vitest'

import {
  activeRun,
  hitRateLabel,
  latestRun,
  liveAgentKey,
  runsForAgent,
  spendLabel,
  stageSummary,
  useRunStore,
} from './runStore'
import type { RunView, StageRunRecord, StageState, StageStatus } from '../api/runTypes'
import type { WsEvent } from '../api/types'

const stage = (folder: string, status: StageStatus = 'pending'): StageState => ({
  folder,
  status,
  attempts: status === 'pending' ? 0 : 1,
  started_at: null,
  finished_at: null,
  iterations: 0,
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  attempt_cache_reported: false,
  masking: [],
  compactions: [],
  attempt_iterations: 0,
  attempt_usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  outputs: [],
  reason: null,
  ended_by: null,
})

const run = (overrides: Partial<RunView> & { run_id: string }): RunView => ({
  project: 'demo',
  agent: 'extractor',
  agent_path: 'agents/extractor',
  kind: 'agent',
  status: 'running',
  created_at: '2026-09-02T10:00:00Z',
  finished_at: null,
  resumed_at: null,
  model: { label: 'glm', name: 'GLM-5.3-Flash' },
  inputs: [],
  upstream: [],
  stages: [stage('10-extract', 'running'), stage('20-classify')],
  usage: { prompt_tokens: 900, completion_tokens: 100, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  masking_settings: null, masking_trigger_tokens: null, compaction_settings: null, compaction_trigger_tokens: null,
  reason: null,
  budget: null,
  script_limits: null,
  script: null, stage_run: null,
  ...overrides,
})

const stageRecord = (folder: string): StageRunRecord => ({
  stage: folder,
  position: 2,
  total: 3,
  source: 'r0',
  copied: [],
  copy_done: true,
  copied_files: 0,
  copied_bytes: 0,
  warnings: [],
})

const frame = (payload: RunView, seq: number): WsEvent => ({
  type: 'run.changed',
  seq,
  payload,
  author: { kind: 'agent_run', id: payload.run_id },
})

beforeEach(() => useRunStore.getState().resetRuns())

describe('runStore', () => {
  it('takes the server run list verbatim', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' }), run({ run_id: 'r2' })], 1)
    expect(Object.keys(useRunStore.getState().runs).sort()).toEqual(['r1', 'r2'])
    expect(useRunStore.getState().seq).toBe(1)
  })

  it('drops a run the server no longer reports rather than merging it', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' }), run({ run_id: 'r2' })], 1)
    useRunStore.getState().replaceRuns([run({ run_id: 'r2' })], 2)
    expect(Object.keys(useRunStore.getState().runs)).toEqual(['r2'])
  })

  it('replaces the run an event names and leaves the others alone', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' }), run({ run_id: 'r2' })], 1)
    const before = useRunStore.getState().runs.r2
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r1', status: 'finished' }), 2))
    expect(useRunStore.getState().runs.r1.status).toBe('finished')
    expect(useRunStore.getState().runs.r2).toBe(before)
  })

  it('adds a run id it has never seen', () => {
    useRunStore.getState().replaceRuns([], 1)
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r9' }), 2))
    expect(useRunStore.getState().runs.r9.run_id).toBe('r9')
  })

  it('ignores an event whose seq is not newer', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })], 5)
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r1', status: 'failed' }), 5))
    expect(useRunStore.getState().runs.r1.status).toBe('running')
  })

  it('applies an event whose seq is newer', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })], 1)
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r1', status: 'failed' }), 2))
    expect(useRunStore.getState().runs.r1.status).toBe('failed')
  })

  it('ignores a frame that is not a run event', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })], 1)
    useRunStore.getState().applyRunEvent({
      type: 'canvas.changed',
      seq: 2,
      payload: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_declared: [] },
      author: { kind: 'user', id: 'local' },
    })
    expect(Object.keys(useRunStore.getState().runs)).toEqual(['r1'])
  })

  it('clears the high-water mark on resync, so a restarted backend is heard', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })], 40)
    useRunStore.getState().resyncRuns([run({ run_id: 'r1' })])
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r1', status: 'finished' }), 1))
    expect(useRunStore.getState().runs.r1.status).toBe('finished')
  })

  it('upserts a run returned by an HTTP call without disturbing the others', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })], 1)
    useRunStore.getState().upsertRun(run({ run_id: 'r2', status: 'pending' }))
    expect(Object.keys(useRunStore.getState().runs).sort()).toEqual(['r1', 'r2'])
  })

  // BUG-023: an HTTP response carrying no seq must not undo a terminal
  // status a run.changed frame already wrote for the same run.
  it('keeps a terminal run when a live HTTP response arrives after it', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1', status: 'running' })], 1)
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r1', status: 'finished' }), 2))
    useRunStore.getState().upsertRun(run({ run_id: 'r1', status: 'running' }))
    expect(useRunStore.getState().runs.r1.status).toBe('finished')
  })

  it('replaces a live run with a newer live HTTP response', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1', status: 'pending' })], 1)
    useRunStore.getState().upsertRun(run({ run_id: 'r1', status: 'running' }))
    expect(useRunStore.getState().runs.r1.status).toBe('running')
  })

  it('a runs read that is late never revives a finished run, and still drops a deleted one', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1', status: 'running' }), run({ run_id: 'r2', status: 'finished' })], 1)
    useRunStore.getState().applyRunEvent(frame(run({ run_id: 'r1', status: 'failed' }), 2))
    // The GET was answered before the last frame: it says r1 runs, and r2 is gone.
    useRunStore.getState().resyncRuns([run({ run_id: 'r1', status: 'running' }), run({ run_id: 'r3', status: 'running' })])
    const { runs, seq } = useRunStore.getState()
    expect(runs.r1.status).toBe('failed')
    expect(runs.r3.status).toBe('running')
    expect(runs.r2).toBeUndefined()
    expect(seq).toBe(0)
  })

  it('a runs read replaces a terminal run with another terminal state, and a live run with any state', () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1', status: 'failed' }), run({ run_id: 'r2', status: 'running' })], 1)
    useRunStore.getState().replaceRuns([run({ run_id: 'r1', status: 'finished' }), run({ run_id: 'r2', status: 'finished' })])
    expect(useRunStore.getState().runs.r1.status).toBe('finished')
    expect(useRunStore.getState().runs.r2.status).toBe('finished')
  })
})

describe('run selectors', () => {
  const runs = {
    old: run({ run_id: 'old', created_at: '2026-09-01T08:00:00Z', status: 'finished' }),
    mid: run({ run_id: 'mid', created_at: '2026-09-02T09:00:00Z', status: 'failed' }),
    other: run({ run_id: 'other', agent_path: 'agents/writer', created_at: '2026-09-03T09:00:00Z' }),
  }

  it('returns only the named agent’s runs, newest first', () => {
    expect(runsForAgent(runs, 'agents/extractor').map((r) => r.run_id)).toEqual(['mid', 'old'])
  })

  it('returns the newest run whatever its status', () => {
    expect(latestRun(runs, 'agents/extractor')?.run_id).toBe('mid')
  })

  it('reports no active run when every run has ended', () => {
    useRunStore.getState().replaceRuns(Object.values(runs), 1)
    expect(useRunStore.getState().activeRun('agents/extractor')).toBeUndefined()
  })

  it.each(['running', 'pending'] as const)('reports a %s run as active', (status) => {
    useRunStore.getState().replaceRuns(
      [...Object.values(runs), run({ run_id: 'live', created_at: '2026-09-04T09:00:00Z', status })],
      1,
    )
    expect(useRunStore.getState().activeRun('agents/extractor')?.run_id).toBe('live')
  })

  it('reads through the store methods the same way as the pure helpers', () => {
    useRunStore.getState().replaceRuns(Object.values(runs), 1)
    expect(useRunStore.getState().runsForAgent('agents/writer').map((r) => r.run_id)).toEqual(['other'])
  })
})

describe('liveAgentKey', () => {
  it('is empty when no run is live', () => {
    expect(liveAgentKey({ a: run({ run_id: 'a', status: 'finished' }) })).toBe('')
  })

  it('names each agent with a pending or running run once, sorted', () => {
    const key = liveAgentKey({
      a: run({ run_id: 'a', agent_path: 'agents/writer', status: 'pending' }),
      b: run({ run_id: 'b', status: 'running' }),
      c: run({ run_id: 'c', status: 'running' }),
      d: run({ run_id: 'd', agent_path: 'agents/idle', status: 'failed' }),
    })
    expect(key).toBe('agents/extractor\nagents/writer')
  })
})

describe('spendLabel', () => {
  it('sums prompt and completion tokens when usage is known', () => {
    expect(spendLabel({ prompt_tokens: 900, completion_tokens: 100, cached_tokens: 0 }, true)).toContain('1,000')
  })

  it('says unknown, never 0, when the provider reported no usage', () => {
    const label = spendLabel({ prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 }, false)
    expect(label).toBe('unknown')
    expect(label).not.toContain('0')
  })
})

describe('spendLabel with a budget', () => {
  it('shows spend over budget when a budget is given', () => {
    expect(spendLabel({ prompt_tokens: 12_000, completion_tokens: 340, cached_tokens: 0 }, true, 200_000)).toBe(
      '12,340 / 200,000 tok',
    )
  })
  it('still says unknown when usage is not known', () => {
    expect(spendLabel({ prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 }, false, 200_000)).toBe('unknown')
  })
})

describe('hitRateLabel', () => {
  const usage = { prompt_tokens: 1_000, completion_tokens: 50, cached_tokens: 820 }

  it('gives the share of prompt tokens the cache served, rounded down (a lower bound)', () => {
    expect(hitRateLabel(usage, true, true)).toBe('82% cached')
    expect(hitRateLabel({ ...usage, cached_tokens: 829 }, true, true)).toBe('82% cached')
    expect(hitRateLabel({ ...usage, cached_tokens: 999 }, true, true)).toBe('99% cached')
  })

  it('shows nothing when the usage is unknown', () => {
    expect(hitRateLabel(usage, false, true)).toBeNull()
  })

  it('shows nothing, never 0%, when no call reported a cache field', () => {
    expect(hitRateLabel({ ...usage, cached_tokens: 0 }, true, false)).toBeNull()
  })

  it('shows nothing when no prompt token was spent', () => {
    expect(hitRateLabel({ prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 }, true, true)).toBeNull()
  })

  it('shows a reported zero as 0%', () => {
    expect(hitRateLabel({ ...usage, cached_tokens: 0 }, true, true)).toBe('0% cached')
  })
})

describe('stageSummary', () => {
  it('names the running stage and how many stages are done', () => {
    expect(stageSummary(run({ run_id: 'r1' }))).toBe('10-extract · 0/2')
  })

  it('names the failed stage once the run has stopped', () => {
    const failed = run({
      run_id: 'r1',
      status: 'failed',
      stages: [stage('10-extract', 'finished'), stage('20-classify', 'failed')],
    })
    expect(stageSummary(failed)).toBe('20-classify · 1/2')
  })

  it('falls back to the run status when no stage is running or failed', () => {
    const done = run({
      run_id: 'r1',
      status: 'finished',
      stages: [stage('10-extract', 'finished'), stage('20-classify', 'finished')],
    })
    expect(stageSummary(done)).toBe('finished · 2/2')
  })

  it('stageSummary names a stage run as one stage', () => {
    const one = run({
      run_id: 't1',
      kind: 'stage',
      stages: [stage('20-classify', 'running')],
      stage_run: stageRecord('20-classify'),
    })
    expect(stageSummary(one)).toBe('20-classify · stage run')
    expect(stageSummary({ ...one, status: 'finished', stages: [stage('20-classify', 'finished')] })).toBe(
      '20-classify · stage run',
    )
  })
})

describe('run kind filters', () => {
  const agentRun = run({ run_id: 'a1', status: 'finished', created_at: '2026-09-02T10:00:00Z' })
  const scriptRun = run({
    run_id: 's1',
    kind: 'script',
    status: 'running',
    created_at: '2026-09-02T11:00:00Z',
    stages: [],
  })
  const runs = { a1: agentRun, s1: scriptRun }

  it('defaults the run filter to agent and stage runs', () => {
    const stageRun = run({
      run_id: 't1',
      kind: 'stage',
      status: 'running',
      created_at: '2026-09-02T10:30:00Z',
      stages: [stage('20-classify', 'running')],
      stage_run: stageRecord('20-classify'),
    })
    const all = { ...runs, a1: { ...agentRun, status: 'finished' as const }, t1: stageRun }
    expect(runsForAgent(all, 'agents/extractor').map((r) => r.run_id)).toEqual(['t1', 'a1'])
    expect(runsForAgent(all, 'agents/extractor', { kind: 'workflow' }).map((r) => r.run_id)).toEqual(['t1', 'a1'])
    expect(runsForAgent(all, 'agents/extractor', { kind: 'stage' }).map((r) => r.run_id)).toEqual(['t1'])
    expect(runsForAgent(all, 'agents/extractor', { kind: 'agent' }).map((r) => r.run_id)).toEqual(['a1'])
    expect(runsForAgent(all, 'agents/extractor', { kind: 'any' }).map((r) => r.run_id)).toEqual(['s1', 't1', 'a1'])
    expect(latestRun(all, 'agents/extractor')?.run_id).toBe('t1')
    expect(activeRun(all, 'agents/extractor')?.run_id).toBe('t1')
    expect(liveAgentKey({ t1: stageRun })).toBe('agents/extractor')
  })

  it('runsForAgent gives only workflow runs unless asked', () => {
    expect(runsForAgent(runs, 'agents/extractor').map((r) => r.run_id)).toEqual(['a1'])
    expect(runsForAgent(runs, 'agents/extractor', { kind: 'script' }).map((r) => r.run_id)).toEqual(['s1'])
    expect(runsForAgent(runs, 'agents/extractor', { kind: 'any' }).map((r) => r.run_id)).toEqual(['s1', 'a1'])
  })

  it('latestRun ignores a newer script run unless asked', () => {
    expect(latestRun(runs, 'agents/extractor')?.run_id).toBe('a1')
    expect(latestRun(runs, 'agents/extractor', { kind: 'any' })?.run_id).toBe('s1')
  })

  it('activeRun ignores a live script run unless asked', () => {
    expect(activeRun(runs, 'agents/extractor')).toBeUndefined()
    expect(activeRun(runs, 'agents/extractor', { kind: 'script' })?.run_id).toBe('s1')
  })

  it('liveAgentKey ignores a live script run unless asked', () => {
    expect(liveAgentKey(runs)).toBe('')
    expect(liveAgentKey(runs, { kind: 'any' })).toBe('agents/extractor')
  })
})
