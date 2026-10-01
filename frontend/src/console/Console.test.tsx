import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api, RANGE_MAX_BYTES } from '../api/client'
import type { RunView } from '../api/runTypes'
import { useCanvasStore } from '../store/canvasStore'
import { useRunStore } from '../store/runStore'
import { useWindowStore } from '../store/windowStore'
import { Console } from './Console'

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
  reason: null,
  budget: null,
  script_limits: null,
  script: null,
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

  it('opens run.log in a file window', () => {
    logs['agents/a/runs/r1/run.log'] = ''
    useRunStore.getState().replaceRuns([run({ run_id: 'r1' })])
    render(<Console projectId="demo" />)
    fireEvent.click(screen.getByRole('button', { name: 'Open run.log' }))
    expect(useWindowStore.getState().windows['agents/a/runs/r1/run.log']).toBeDefined()
  })

  it('says that a script runs until it ends, then offers its two streams', () => {
    logs['agents/a/runs/s1/run.log'] = ''
    const script = { path: 'agents/a/workspace/tool.py', args: [], exit_code: null, ended: null, duration_s: null, made: [], made_truncated: false }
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
})
