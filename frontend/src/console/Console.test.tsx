import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api, RANGE_MAX_BYTES } from '../api/client'
import type { RunView } from '../api/runTypes'
import { useCanvasStore } from '../store/canvasStore'
import { useRunStore } from '../store/runStore'
import { useWindowStore } from '../store/windowStore'
import { formatWhen } from '../time'
import { Console } from './Console'
import { TAIL_MAX_LINES } from './useRunLogTail'

const T = '2026-10-01T10:00:00Z'

const run = (overrides: Partial<RunView> & { run_id: string }): RunView => ({
  project: 'demo',
  agent: 'a',
  agent_path: 'agents/a',
  kind: 'agent',
  status: 'finished',
  created_at: '2026-10-01T10:00:00Z',
  finished_at: '2026-10-01T10:00:05Z',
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
  script: null, stage_run: null,
  ...overrides,
})

const logs: Record<string, string> = {}

beforeEach(() => {
  useRunStore.getState().resetRuns()
  useCanvasStore.getState().reset()
  useWindowStore.getState().reset()
  for (const key of Object.keys(logs)) delete logs[key]
  vi.spyOn(api, 'readRange').mockImplementation(async (_p, path, offset, length = RANGE_MAX_BYTES) => {
    const text = logs[path]
    if (text === undefined) throw new ApiError(404, 'not_found', 'gone')
    const start = offset < 0 ? Math.max(0, text.length + offset) : offset
    const part = text.slice(start, start + length)
    return { path, offset: start, end: start + part.length, size: text.length, text: part }
  })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('Console', () => {
  it('keeps a capped tail of a very long log, and says earlier lines are in run.log even under "Errors"', async () => {
    const quiet = Array.from({ length: TAIL_MAX_LINES + 10 }, (_, i) => `    stdout | line ${i}`)
    logs['agents/a/runs/r1/run.log'] = [...quiet, '    stderr | ValueError: bad', ''].join('\n')
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })])
    render(<Console projectId="demo" />)
    await screen.findByText('ValueError: bad')
    fireEvent.click(screen.getByRole('radio', { name: 'Errors' }))
    expect(screen.getByText('ValueError: bad')).toBeTruthy()
    expect(screen.getByText('Earlier lines are in run.log.')).toBeTruthy()
  })

  it('shows the running run first, with its stage headings and tool calls', async () => {
    logs['agents/a/runs/r2/run.log'] = `${T} [tool_call] 10-extract #1 read_file {"path": "files/a.csv"}\n`
    useRunStore.getState().replaceRuns([
      run({ run_id: 'r1', created_at: '2026-10-01T09:00:00Z' }),
      run({ run_id: 'r2', status: 'running', finished_at: null }),
    ])
    render(<Console projectId="demo" />)
    expect(await screen.findByText('› read_file {"path": "files/a.csv"}')).toBeTruthy()
    expect(screen.getByText('10-extract')).toBeTruthy()
    expect((screen.getByLabelText('Run') as HTMLSelectElement).value).toBe('r2')
  })

  it('"Errors" keeps the stage headings, the errors and stderr', async () => {
    logs['agents/a/runs/r1/run.log'] = [
      `${T} [tool_call] 10-x #1 run_script {"path": "t.py"}`,
      `${T} [tool_result] 10-x #1 run_script: error — exit 1`,
      '    stdout | rows: 3',
      '    stderr | ValueError: bad',
      '',
    ].join('\n')
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })])
    render(<Console projectId="demo" />)
    await screen.findByText('rows: 3')
    fireEvent.click(screen.getByRole('radio', { name: 'Errors' }))
    expect(screen.queryByText('rows: 3')).toBeNull()
    expect(screen.queryByText('› run_script {"path": "t.py"}')).toBeNull()
    expect(screen.getByText('10-x')).toBeTruthy()
    expect(screen.getByText('run_script: error — exit 1')).toBeTruthy()
    expect(screen.getByText('ValueError: bad')).toBeTruthy()
  })

  it('a new run takes the place of the shown run, unless the user chose a run', async () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })])
    render(<Console projectId="demo" />)
    const select = () => screen.getByLabelText('Run') as HTMLSelectElement
    expect(select().value).toBe('r1')
    act(() => useRunStore.getState().upsertRun(run({ run_id: 'r2', status: 'running', created_at: '2026-10-01T11:00:00Z' })))
    expect(select().value).toBe('r2')
    fireEvent.change(select(), { target: { value: 'r1' } })
    act(() => useRunStore.getState().upsertRun(run({ run_id: 'r3', status: 'running', created_at: '2026-10-01T12:00:00Z' })))
    expect(select().value).toBe('r1')
  })

  it('the Console label names the stage run', () => {
    logs['agents/a/runs/t1/run.log'] = ''
    const record = { stage: '20-classify', position: 2, total: 3, source: 'r0', copied: [], copy_done: true, copied_files: 0, copied_bytes: 0, warnings: [] }
    useRunStore.getState().replaceRuns([run({ run_id: 't1', kind: 'stage', status: 'failed', stage_run: record })])
    render(<Console projectId="demo" />)
    const label = `a · stage 20-classify · ${formatWhen('2026-10-01T10:00:00Z', new Date())} · Failed`
    expect(screen.getByRole('option', { name: label })).toBeTruthy()
  })

  it('opens run.log in a file window', () => {
    logs['agents/a/runs/r1/run.log'] = ''
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })])
    render(<Console projectId="demo" />)
    fireEvent.click(screen.getByRole('button', { name: 'Open run.log' }))
    expect(useWindowStore.getState().windows['agents/a/runs/r1/run.log']).toBeDefined()
  })

  it('says that a script runs until it ends, then offers its two streams', () => {
    logs['agents/a/runs/s1/run.log'] = ''
    const script = { path: 'agents/a/workspace/tool.py', args: [], exit_code: null, ended: null, duration_s: null, made: [], made_truncated: false, made_hidden: 0 }
    useRunStore.getState().replaceRuns([run({ run_id: 's1', kind: 'script', status: 'running', finished_at: null, script })])
    render(<Console projectId="demo" />)
    expect(screen.getByText('tool.py')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Open stdout.txt' })).toBeNull()
    act(() =>
      useRunStore.getState().replaceRuns([
        run({ run_id: 's1', kind: 'script', script: { ...script, exit_code: 0, ended: 'exit', duration_s: 1 } }),
      ]),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Open stdout.txt' }))
    expect(useWindowStore.getState().windows['agents/a/runs/s1/stdout.txt']).toBeDefined()
  })

  it('says so when the project has no runs', () => {
    render(<Console projectId="demo" />)
    expect(screen.getByText('No runs yet. The log of a run shows here when it starts.')).toBeTruthy()
  })

  it('a new live run replaces a shown run that was deleted; with no live run the deleted run stays', async () => {
    logs['agents/a/runs/r1/run.log'] = `${T} [tool_call] 10-x #1 read_file {"path": "a"}
`
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })])
    render(<Console projectId="demo" />)
    const select = () => screen.getByLabelText('Run') as HTMLSelectElement
    await screen.findByText('› read_file {"path": "a"}')
    act(() => useRunStore.getState().replaceRuns([run({ run_id: 'r0', created_at: '2026-10-01T08:00:00Z' })]))
    expect(select().value).toBe('r1')
    expect(screen.getByText('This run was deleted. The lines below are what the Console showed.')).toBeTruthy()
    act(() => useRunStore.getState().upsertRun(run({ run_id: 'r2', status: 'running', finished_at: null, created_at: '2026-10-01T12:00:00Z' })))
    expect(select().value).toBe('r2')
    expect(screen.queryByText('This run was deleted. The lines below are what the Console showed.')).toBeNull()
  })

  it('offers the two streams of a script run only when the run wrote them', () => {
    logs['agents/a/runs/s1/run.log'] = ''
    const script = { path: 'agents/a/workspace/tool.py', args: [], exit_code: null, ended: null, duration_s: null, made: [], made_truncated: false, made_hidden: 0 }
    const show = (ended: 'exit' | 'timeout' | 'killed' | 'cancelled' | 'infrastructure') =>
      act(() =>
        useRunStore.getState().replaceRuns([run({ run_id: 's1', kind: 'script', status: 'failed', script: { ...script, ended } })]),
      )
    render(<Console projectId="demo" />)
    for (const ended of ['exit', 'timeout', 'killed'] as const) {
      show(ended)
      expect(screen.getByRole('button', { name: 'Open stdout.txt' })).toBeTruthy()
    }
    for (const ended of ['cancelled', 'infrastructure'] as const) {
      show(ended)
      expect(screen.queryByRole('button', { name: 'Open stdout.txt' })).toBeNull()
      expect(screen.queryByRole('button', { name: 'Open stderr.txt' })).toBeNull()
    }
  })

  it('says run.log is gone only when lines were shown; a run with no log yet has no note', async () => {
    useRunStore.getState().replaceRuns([run({ run_id: 'r1', status: 'running', finished_at: null })])
    render(<Console projectId="demo" />)
    // No log yet: the read answers 404, and there is nothing to say.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50))
    })
    expect(screen.queryByRole('status')).toBeNull()
    // The log is written, then it disappears.
    logs['agents/a/runs/r1/run.log'] = `${T} [tool_call] 10-x #1 read_file {"path": "a"}
`
    act(() =>
      useCanvasStore.getState().applyEvent({ type: 'file.changed', seq: 1, payload: { path: 'agents/a/runs/r1/run.log' }, author: { kind: 'agent_run', id: 'r1' } }),
    )
    await screen.findByText('› read_file {"path": "a"}', {}, { timeout: 2000 })
    delete logs['agents/a/runs/r1/run.log']
    act(() =>
      useCanvasStore.getState().applyEvent({ type: 'file.changed', seq: 2, payload: { path: 'agents/a/runs/r1/run.log' }, author: { kind: 'agent_run', id: 'r1' } }),
    )
    expect(await screen.findByText('run.log is gone. The lines below are what the Console showed.', {}, { timeout: 2000 })).toBeTruthy()
  })
})
