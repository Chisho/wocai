import { describe, expect, it } from 'vitest'

import type { RunView, StageState } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { stageFolder, stageNumber, stageOutputsOf, stagesOf } from './stages'

const node = (overrides: Partial<NodeView>): NodeView => ({
  id: 'x',
  type: 'stage',
  path: 'agents/a/workflow/10-x',
  position: null,
  parent: 'agents/a',
  label: '10-x',
  status: 'ok',
  description: null,
  resolved_path: null,
  stale: null,
  template_error: null,
  ...overrides,
})

const stageState = (folder: string, outputs: string[] = []): StageState => ({
  folder,
  status: 'pending',
  attempts: 0,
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
  outputs,
  reason: null,
  ended_by: null,
})

const run = (stages: StageState[], overrides: Partial<RunView> = {}): RunView => ({
  project: 'demo',
  agent: 'a',
  agent_path: 'agents/a',
  kind: 'agent',
  run_id: 'r1',
  status: 'running',
  created_at: '2026-09-02T10:00:00Z',
  finished_at: null,
  resumed_at: null,
  model: { label: 'glm', name: 'GLM' },
  inputs: [],
  upstream: [],
  stages,
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  masking_settings: null, masking_trigger_tokens: null, compaction_settings: null, compaction_trigger_tokens: null,
  reason: null,
  budget: null,
  script_limits: null,
  script: null, stage_run: null,
  ...overrides,
})

describe('stagesOf', () => {
  it('keeps only stage rows docked to the given agent, in folder-number order', () => {
    const nodes = [
      node({ id: 'agents/a/workflow/20-y', path: 'agents/a/workflow/20-y', label: '20-y' }),
      node({ id: 'agents/a/workflow/10-x', path: 'agents/a/workflow/10-x', label: '10-x' }),
      node({ id: 'agents/other/workflow/10-z', path: 'agents/other/workflow/10-z', parent: 'agents/other' }),
    ]
    expect(stagesOf(nodes, 'agents/a').map((n) => n.id)).toEqual([
      'agents/a/workflow/10-x',
      'agents/a/workflow/20-y',
    ])
  })

  it('is empty for an agent with no stages', () => {
    expect(stagesOf([node({ type: 'agent', parent: null, id: 'agents/a', path: 'agents/a' })], 'agents/a')).toEqual(
      [],
    )
  })
})

describe('stageFolder / stageNumber', () => {
  it('reads the folder name and its leading number', () => {
    const stage = node({ path: 'agents/a/workflow/20-classify' })
    expect(stageFolder(stage)).toBe('20-classify')
    expect(stageNumber(stage)).toBe(20)
  })

  it('handles a slug that itself contains digits and hyphens', () => {
    const stage = node({ path: 'agents/a/workflow/30-3d-render' })
    expect(stageFolder(stage)).toBe('30-3d-render')
    expect(stageNumber(stage)).toBe(30)
  })
})

describe('stageOutputsOf', () => {
  const stage = node({ path: 'agents/a/workflow/20-classify' })

  it('is empty when there is no run yet', () => {
    expect(stageOutputsOf(stage, [])).toEqual([])
  })

  it('is empty when the newest run has not declared anything for this stage', () => {
    const older = run([stageState('20-classify', ['agents/a/runs/r0/old.md'])], { run_id: 'r0' })
    expect(stageOutputsOf(stage, [run([stageState('10-extract'), stageState('20-classify')]), older])).toEqual([])
  })

  it("reads the matching stage's declared outputs from the run", () => {
    const outputs = ['agents/a/runs/r1/report.md']
    expect(
      stageOutputsOf(stage, [run([stageState('10-extract'), stageState('20-classify', outputs)])]),
    ).toEqual(outputs)
  })

  it('stageOutputsOf takes the newest workflow run that ran the stage', () => {
    // Newest first: a stage run of 20-classify, then a full run.
    const full = run(
      [stageState('10-extract', ['agents/a/runs/r1/pages.json']), stageState('20-classify', ['agents/a/runs/r1/labels.json'])],
      { run_id: 'r1' },
    )
    const stageRun = run([stageState('20-classify', ['agents/a/runs/t1/labels.json'])], { run_id: 't1', kind: 'stage' })
    const extract = node({ path: 'agents/a/workflow/10-extract' })
    expect(stageOutputsOf(stage, [stageRun, full])).toEqual(['agents/a/runs/t1/labels.json'])
    // The stage run has no state of 10-extract: its row keeps the full run's results.
    expect(stageOutputsOf(extract, [stageRun, full])).toEqual(['agents/a/runs/r1/pages.json'])
  })
})
