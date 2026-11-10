import { describe, expect, it } from 'vitest'

import type { RunView, StageState } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { folderNumber, movedOrder, stageFolder, stageNumber, stageOutputsOf, stageRows, stagesOf } from './stages'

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
  stage_folders: [],
  stages_not_on_canvas: [],
  stages_error: null,
  ...overrides,
})

const stageState = (folder: string, outputs: string[] = []): StageState => ({
  folder,
  status: 'pending',
  attempts: 0,
  started_at: null,
  finished_at: null,
  time_limit_s: null,
  session_file: null,
  sandbox: null,
  copilot_version: null,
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
  model: 'glm',
  inputs: [],
  upstream: [],
  stages,
  reason: null,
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

describe('stageRows', () => {
  const stage = (folder: string) => node({ id: `agents/a/workflow/${folder}`, path: `agents/a/workflow/${folder}`, label: folder })
  const shape = (rows: ReturnType<typeof stageRows>) => rows.map((row) => [row.folder, row.number, row.stage?.id ?? null])

  it('merges the stage nodes and the folders with no node in number order', () => {
    const rows = stageRows([stage('10-x'), stage('30-z')], ['05-first', '20-y', '40-last'])
    expect(shape(rows)).toEqual([
      ['05-first', 5, null],
      ['10-x', 10, 'agents/a/workflow/10-x'],
      ['20-y', 20, null],
      ['30-z', 30, 'agents/a/workflow/30-z'],
      ['40-last', 40, null],
    ])
  })

  it('compares numbers, not text: 100 comes after 20', () => {
    expect(stageRows([stage('100-z')], ['20-y']).map((row) => row.folder)).toEqual(['20-y', '100-z'])
  })

  it('orders two folders with one number by name, as a run does', () => {
    expect(stageRows([stage('10-b')], ['10-a', '10-c']).map((row) => row.folder)).toEqual(['10-a', '10-b', '10-c'])
  })

  it('works with no stage nodes, and with no folders', () => {
    expect(shape(stageRows([], ['10-x']))).toEqual([['10-x', 10, null]])
    expect(stageRows([stage('10-x')], []).map((row) => row.folder)).toEqual(['10-x'])
    expect(stageRows([], [])).toEqual([])
  })
})

describe('movedOrder', () => {
  const folders = ['10-a', '20-b', '30-c']

  it('swaps the folder with its neighbour and leaves the list as it was', () => {
    expect(movedOrder(folders, '20-b', -1)).toEqual(['20-b', '10-a', '30-c'])
    expect(movedOrder(folders, '20-b', 1)).toEqual(['10-a', '30-c', '20-b'])
    expect(folders).toEqual(['10-a', '20-b', '30-c'])
  })

  it('is null at the ends of the list', () => {
    expect(movedOrder(folders, '10-a', -1)).toBeNull()
    expect(movedOrder(folders, '30-c', 1)).toBeNull()
  })

  it('is null for a folder that is not in the list, by the exact name', () => {
    expect(movedOrder(folders, '20-gone', -1)).toBeNull()
    expect(movedOrder(folders, '20-gone', 1)).toBeNull()
    expect(movedOrder(folders, '20-B', 1)).toBeNull()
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

  it('reads the leading digits of a folder name with no node', () => {
    expect(folderNumber('30-3d-render')).toBe(30)
    expect(folderNumber('007-x')).toBe(7)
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
