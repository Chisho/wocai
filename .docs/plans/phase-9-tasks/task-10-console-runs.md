### Task 10: Console and Runs panel

Contract note: `parseRunLog.ts` also exports `isStreamNote(line: ConsoleLine): boolean`. The first continuation line of a stream can be a note (`… (<N> characters before this are not shown)` or `… (the script worker did not keep all of this stream; the last line tells more)`, Task 5). It keeps the kind `stdout` or `stderr`; the Console shows it muted, and the "Errors" filter leaves it out. `ConsoleLine` does not change.

Contract note: the Console tails `run.log` only, for both run kinds. R4 puts the last 4,000 characters of each stream into `run.log`, after the `[script]` line of a script run and after the `tool_result` line of each `run_script` call. For a script run that ended, the Console offers "Open stdout.txt" and "Open stderr.txt" in a file window for the whole streams.

Contract note: `FileRange` has the field `end` (Task 3): the byte offset where the returned text ends. The next read starts at `end`, less the bytes of a part line that the Console keeps for the next read; never at `offset + text.length`.

Contract note: a run that is deleted sends no `run.changed` frame; the server sends `file.changed` for the run folder (`agents/<a>/runs/<r>`). `api/ws.ts` reads the runs again on that frame, so every open client loses the run. `useRunLogTail` also reads again on a `file.changed` for the folder of its file, and a 404 sets `gone`.

**Agent:** frontend-developer.

**Needs:** Task 9 (`readRange`, `RANGE_MAX_BYTES`, `src/time.ts`, `src/ui/Segmented.tsx`, `useFilesStore`, `FileManager` for the RF3 test).

**Files:**
- Create: `frontend/src/money.ts`, `frontend/src/console/parseRunLog.ts`, `frontend/src/console/useRunLogTail.ts`, `frontend/src/console/Console.tsx`, `frontend/src/runs/RunsPanel.tsx`, `frontend/src/runs/runActions.ts`, `frontend/src/runs/runStatus.ts`
- Modify: `frontend/src/api/runTypes.ts:445-450` (`Prices`), `frontend/src/api/ws.ts:18-124` (runs read again on a run folder change), `frontend/src/runs/RunLinks.tsx:1-69` ("Show in Files" in place of the inline listing), `frontend/src/inspector/AgentSettings.tsx:1-20, 44-45, 128-151, 197-268` (`runCall`, `deleteRun`, `canResume`), `frontend/src/shell/Layout.tsx` (the `console` and `runs` entries of the `components` map), `frontend/src/windows/MinimizedFilesTray.tsx:77` (comment), `frontend/src/app.css` (Console and Runs rules; the run monitor rules out), `frontend/e2e/happy-path.spec.ts:205-209`
- Delete: `frontend/src/runs/RunMonitor.tsx`, `frontend/src/runs/RunMonitor.test.tsx`
- Test: `frontend/src/money.test.ts`, `frontend/src/console/parseRunLog.test.ts`, `frontend/src/console/useRunLogTail.test.ts`, `frontend/src/console/Console.test.tsx`, `frontend/src/console/runDeleted.test.tsx`, `frontend/src/runs/RunsPanel.test.tsx`, `frontend/src/api/ws.test.ts`

**Interfaces:**
- Consumes: Task 3 (`GET /projects/{p}/file/range`, through `api.readRange`), Task 5 (the `run.log` format: `<ISO time> [<kind>] <detail>`; continuation lines `    stdout | ` and `    stderr | `; `ModelView.prices`), Task 8 (`PanelId` `'console'` and `'runs'`; the `components` map).
- Produces:
  - `src/console/parseRunLog.ts`: `type ConsoleKind`, `interface ConsoleLine`, `parseRunLog(text): ConsoleLine[]`, `isStreamNote(line): boolean`.
  - `src/console/useRunLogTail.ts`: `useRunLogTail(projectId, path): { text: string; gone: boolean }`; `TAIL_DEBOUNCE_MS = 250`.
  - `src/console/Console.tsx`: `Console({ projectId })`.
  - `src/runs/RunsPanel.tsx`: `RunsPanel({ projectId })`.
  - `src/money.ts`: `costOf(usage, prices): number | null`, `formatCost(usd): string`, `pricesFor(models, label): Prices | null`, `costLabel(usage, usageKnown, prices): string` (Task 12 uses them).
  - `src/runs/runActions.ts`: `isLiveRun`, `canResume`, `runCall`, `deleteRun`; `src/runs/runStatus.ts`: `runWord`, `runTone`.

- [ ] **Step 1: Write the failing tests**

`frontend/src/money.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import type { ModelView } from './api/runTypes'
import { costLabel, costOf, formatCost, pricesFor } from './money'

const usage = { prompt_tokens: 1_000_000, completion_tokens: 100_000, cached_tokens: 500_000 }

describe('money (R3)', () => {
  it('prices the fresh and the cached prompt tokens and the completion tokens', () => {
    // 0.5 M fresh at $1, 0.5 M cached at $0.10, 0.1 M out at $2.
    expect(costOf(usage, { input: 1, cached_input: 0.1, output: 2 })).toBeCloseTo(0.75, 10)
  })

  it('uses the input price for cached tokens when the entry has no cached price', () => {
    expect(costOf(usage, { input: 1, cached_input: null, output: 2 })).toBeCloseTo(1.2, 10)
  })

  it('has no cost without prices', () => {
    expect(costOf(usage, null)).toBeNull()
  })

  it('formats a cost: three decimals under one dollar, two from one dollar, a dash for none', () => {
    expect(formatCost(null)).toBe('—')
    expect(formatCost(0.1184)).toBe('$0.118')
    expect(formatCost(1)).toBe('$1.00')
    expect(formatCost(12.5)).toBe('$12.50')
  })

  it('finds the prices of a model entry, and shows a dash when the usage is not known', () => {
    const models = [{ label: 'm', prices: { input: 1, cached_input: null, output: 2 } } as ModelView]
    expect(pricesFor(models, 'm')).toEqual({ input: 1, cached_input: null, output: 2 })
    expect(pricesFor(models, 'other')).toBeNull()
    expect(costLabel(usage, false, pricesFor(models, 'm'))).toBe('—')
  })
})
```

`frontend/src/console/parseRunLog.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import { isStreamNote, parseRunLog } from './parseRunLog'

const T = '2026-10-01T10:00:00Z'

describe('parseRunLog', () => {
  it('puts a stage heading where the stage folder changes, and takes the folder out of the text', () => {
    const lines = parseRunLog(
      [
        `${T} [iteration] 10-extract #1 calling m`,
        `${T} [iteration] 10-extract #1 m replied [100p/5c]`,
        `${T} [iteration] 20-check #1 calling m`,
      ].join('\n'),
    )
    expect(lines.map((l) => [l.kind, l.text])).toEqual([
      ['stage', '10-extract'],
      ['event', 'calling m'],
      ['event', 'm replied [100p/5c]'],
      ['stage', '20-check'],
      ['event', 'calling m'],
    ])
    expect(lines[1]).toMatchObject({ time: T, stage: '10-extract' })
  })

  it('reads a tool call, an ok result and an error result', () => {
    const lines = parseRunLog(
      [
        `${T} [tool_call] 10-x #2 read_file {"path": "files/a.csv"}`,
        `${T} [tool_result] 10-x #2 read_file: ok — a,b`,
        `${T} [tool_result] 10-x #3 run_script: error — Traceback`,
      ].join('\n'),
    )
    expect(lines.slice(1).map((l) => [l.kind, l.text])).toEqual([
      ['tool', 'read_file {"path": "files/a.csv"}'],
      ['event', 'read_file: ok — a,b'],
      ['error', 'run_script: error — Traceback'],
    ])
  })

  it('reads the continuation lines of a script call as lines of the stage above them', () => {
    const lines = parseRunLog(
      [
        `${T} [tool_result] 10-x #3 run_script: error — exit 1`,
        '    stdout | rows: 3',
        '    stderr | Traceback (most recent call last):',
        '    stderr | ValueError: bad',
      ].join('\n'),
    )
    expect(lines.slice(2).map((l) => [l.kind, l.time, l.stage, l.text])).toEqual([
      ['stdout', null, '10-x', 'rows: 3'],
      ['stderr', null, '10-x', 'Traceback (most recent call last):'],
      ['stderr', null, '10-x', 'ValueError: bad'],
    ])
  })

  it('takes a continuation line only with exactly four spaces', () => {
    const [three, five] = parseRunLog('   stdout | a\n     stdout | b')
    expect(three).toMatchObject({ kind: 'event', text: '   stdout | a' })
    expect(five).toMatchObject({ kind: 'event', text: '     stdout | b' })
  })

  it('splits lines as Python splitlines does', () => {
    const lines = parseRunLog('    stdout | a\r\n    stdout | b\r    stdout | c     stdout | d')
    expect(lines.map((l) => l.text)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('reads the first line of a cut stream as a note of that stream, not as an error', () => {
    const lines = parseRunLog(
      [
        '    stderr | … (1200 characters before this are not shown)',
        '    stdout | … (the script worker did not keep all of this stream; the last line tells more)',
        '    stderr | … not a note',
      ].join('\n'),
    )
    expect(lines.map((l) => [l.kind, isStreamNote(l)])).toEqual([
      ['stderr', true],
      ['stdout', true],
      ['stderr', false],
    ])
  })

  it('reads a script run: the [script] line, its streams, then [end]', () => {
    const lines = parseRunLog(
      [
        `${T} [script] agents/a/workspace/tool.py --fast`,
        '    stdout | done',
        '    stderr | warning: slow',
        `${T} [end] finished`,
      ].join('\n'),
    )
    expect(lines.map((l) => [l.kind, l.stage, l.text])).toEqual([
      ['event', null, 'agents/a/workspace/tool.py --fast'],
      ['stdout', null, 'done'],
      ['stderr', null, 'warning: slow'],
      ['end', null, 'finished'],
    ])
  })

  it('reads a failed end, a [fail] line and an end that went well', () => {
    const lines = parseRunLog(
      [
        `${T} [end] 10-x #4 stage failed`,
        `${T} [fail] 10-x budget used up`,
        `${T} [end] failed: worker unavailable`,
        `${T} [end] 20-y #2 stage finished`,
      ].join('\n'),
    )
    expect(lines.filter((l) => l.kind !== 'stage').map((l) => l.kind)).toEqual(['error', 'error', 'error', 'end'])
  })

  it('skips empty lines and keeps a line out of the format as an event', () => {
    expect(parseRunLog('\n\nsomething else\n')).toEqual([{ kind: 'event', time: null, stage: null, text: 'something else' }])
  })
})
```

`frontend/src/console/useRunLogTail.test.ts`:

```ts
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api, RANGE_MAX_BYTES } from '../api/client'
import { useCanvasStore } from '../store/canvasStore'
import { useRunLogTail } from './useRunLogTail'

const LOG = 'agents/a/runs/r1/run.log'
const disk: { text: string | null } = { text: null }
let seq = 0

function change(path = LOG) {
  seq += 1
  act(() =>
    useCanvasStore.getState().applyEvent({ type: 'file.changed', seq, payload: { path }, author: { kind: 'agent_run', id: 'r1' } }),
  )
}

const flush = async (ms = 0) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

beforeEach(() => {
  vi.useFakeTimers()
  useCanvasStore.getState().reset()
  seq = 0
  // ASCII only: one character is one byte.
  vi.spyOn(api, 'readRange').mockImplementation(async (_p, path, offset, length = RANGE_MAX_BYTES) => {
    if (disk.text === null) throw new ApiError(404, 'not_found', 'gone')
    const start = offset < 0 ? Math.max(0, disk.text.length + offset) : offset
    const text = disk.text.slice(start, start + length)
    return { path, offset: start, end: start + text.length, size: disk.text.length, text }
  })
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('useRunLogTail (R8)', () => {
  it('first reads the last 256 KiB, and keeps whole lines only', async () => {
    disk.text = 'a\nb\npart'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    expect(api.readRange).toHaveBeenCalledWith('demo', LOG, -RANGE_MAX_BYTES)
    expect(result.current).toEqual({ text: 'a\nb\n', gone: false })
  })

  it('reads from the last offset 250 ms after a change', async () => {
    disk.text = 'a\nb\npart'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    disk.text = 'a\nb\npartial\nc\n'
    change()
    await flush(249)
    expect(api.readRange).toHaveBeenCalledTimes(1)
    await flush(1)
    expect(api.readRange).toHaveBeenLastCalledWith('demo', LOG, 4)
    expect(result.current.text).toBe('a\nb\npartial\nc\n')
  })

  it('makes one read for a burst of changes', async () => {
    disk.text = 'a\n'
    renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    for (let i = 0; i < 5; i += 1) {
      disk.text += `line ${i}\n`
      change()
      await flush(40)
    }
    await flush(250)
    expect(api.readRange).toHaveBeenCalledTimes(2)
  })

  it('drops the cut first line when the file is larger than one read', async () => {
    disk.text = 'z'.repeat(RANGE_MAX_BYTES) + '\nlast\n'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    expect(result.current.text).toBe('last\n')
  })

  it('reads the file again from its end when it became shorter', async () => {
    disk.text = 'a\nb\n'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    disk.text = 'x\n'
    change()
    await flush(250)
    expect(result.current.text).toBe('x\n')
  })

  it('says the file is gone and keeps the text when its run folder is deleted', async () => {
    disk.text = 'a\n'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    disk.text = null
    change('agents/a/runs/r1')
    await flush(250)
    expect(result.current).toEqual({ text: 'a\n', gone: true })
  })

  it('gives nothing for no path', () => {
    const { result } = renderHook(() => useRunLogTail('demo', null))
    expect(result.current).toEqual({ text: '', gone: false })
    expect(api.readRange).not.toHaveBeenCalled()
  })
})
```

`frontend/src/console/Console.test.tsx`:

```tsx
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
```

`frontend/src/console/runDeleted.test.tsx` (Review Focus 3, RF3):

```tsx
import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { ApiError, api, RANGE_MAX_BYTES } from '../api/client'
import type { ListingEntry } from '../api/types'
import type { RunView } from '../api/runTypes'
import { FileManager } from '../files/FileManager'
import { useFilesStore } from '../files/filesStore'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useRunStore } from '../store/runStore'
import { Console } from './Console'

const T = '2026-10-01T10:00:00Z'
const FOLDER = 'agents/a/runs/r1'
const LOG = `${FOLDER}/run.log`

const dir = (path: string): ListingEntry => ({ name: path.slice(path.lastIndexOf('/') + 1), path, kind: 'dir', size: null, modified_at: T, items: 1 })
const file = (path: string): ListingEntry => ({ name: path.slice(path.lastIndexOf('/') + 1), path, kind: 'file', size: 10, modified_at: T, items: null })

const disk: Record<string, string> = {}
const folders: Record<string, ListingEntry[]> = {}

const r1: RunView = {
  project: 'demo', agent: 'a', agent_path: 'agents/a', kind: 'agent', status: 'finished', created_at: T,
  finished_at: T, resumed_at: null, model: { label: 'm', name: 'm' }, inputs: [], upstream: [], stages: [],
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 }, usage_known: true, cache_reported: false,
  masking_settings: null, masking_trigger_tokens: null, reason: null, budget: null, script_limits: null, script: null,
  run_id: 'r1',
}

beforeEach(() => {
  Object.assign(disk, { [LOG]: `${T} [tool_call] 10-x #1 read_file {"path": "files/a.csv"}\n` })
  Object.assign(folders, {
    files: [],
    environment: [],
    agents: [dir('agents/a')],
    'agents/a': [dir('agents/a/runs')],
    'agents/a/runs': [dir(FOLDER)],
    [FOLDER]: [file(LOG)],
  })
  vi.spyOn(api, 'readRange').mockImplementation(async (_p, path, offset, length = RANGE_MAX_BYTES) => {
    const text = disk[path]
    if (text === undefined) throw new ApiError(404, 'not_found', 'gone')
    const start = offset < 0 ? Math.max(0, text.length + offset) : offset
    const part = text.slice(start, start + length)
    return { path, offset: start, end: start + part.length, size: text.length, text: part }
  })
  vi.spyOn(api, 'listFolder').mockImplementation(async (_p, path) => {
    const entries = folders[path]
    if (!entries) throw new ApiError(404, 'not_found', 'gone')
    return { path, entries }
  })
  useCanvasStore.getState().reset()
  useCanvasStore.setState({ projectId: 'demo' })
  useRunStore.getState().replaceRuns([r1])
  useFilesStore.getState().reset()
  useFilesStore.setState({ folder: FOLDER })
  useAppStore.setState({ runtime: null })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

it('a run deleted while the Console and the Files panel show it: the Console keeps its lines and says so, the Files panel goes up', async () => {
  render(
    <>
      <Console projectId="demo" />
      <FileManager projectId="demo" />
    </>,
  )
  expect(await screen.findByText('› read_file {"path": "files/a.csv"}')).toBeTruthy()
  expect(await screen.findByRole('option', { name: /run\.log/ })).toBeTruthy()

  // The server deletes the folder, then sends file.changed for it; the
  // socket reads the runs again (api/ws.ts), and the run is gone.
  delete disk[LOG]
  delete folders[FOLDER]
  folders['agents/a/runs'] = []
  act(() => {
    useRunStore.getState().replaceRuns([])
    useCanvasStore.getState().applyEvent({
      type: 'file.changed',
      seq: 10,
      payload: { path: FOLDER },
      author: { kind: 'user', id: 'local' },
    })
  })

  expect(await screen.findByText('This run was deleted. The lines below are what the Console showed.')).toBeTruthy()
  expect(screen.getByText('› read_file {"path": "files/a.csv"}')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Open run.log' })).toHaveProperty('disabled', true)
  await waitFor(() => expect(useFilesStore.getState().folder).toBe('agents/a/runs'))
  expect(await screen.findByText('This folder is empty.')).toBeTruthy()
})
```

`frontend/src/runs/RunsPanel.test.tsx` (replaces `RunMonitor.test.tsx`; its three cases move here):

```tsx
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { ModelView, RunView } from '../api/runTypes'
import type { MutationResponse } from '../api/types'
import { useAppStore } from '../store/appStore'
import { useRunStore } from '../store/runStore'
import { RunsPanel } from './RunsPanel'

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
  masking_settings: null,
  masking_trigger_tokens: null,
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
  script: { path: 'agents/a/workspace/tool.py', args: ['--fast'], exit_code: null, ended: null, duration_s: null, made: [], made_truncated: false },
}

const model = (prices: ModelView['prices']): ModelView =>
  ({ label: 'm', base_url: 'https://x', model: 'm', key_set: true, key_file: null, temperature: 0, max_tokens: 1, context_window: null, prices }) as ModelView

const row = (name: string) => screen.getAllByRole('option').find((option) => option.textContent?.includes(name)) as HTMLElement

beforeEach(() => {
  useRunStore.getState().resetRuns()
  useAppStore.setState({ models: [] })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('RunsPanel', () => {
  it('lists every run newest first, with a script badge on a script run', () => {
    useRunStore.getState().replaceRuns([base, scriptRun])
    render(<RunsPanel projectId="demo" />)
    const options = screen.getAllByRole('option')
    expect(options[0].textContent).toContain('script')
    expect(options[0].textContent).toContain('tool.py')
    expect(options[1].textContent).not.toContain('script')
  })

  it('shows the cost from the prices of the model, and a dash without prices', () => {
    const usage = { prompt_tokens: 1_000_000, completion_tokens: 100_000, cached_tokens: 500_000 }
    useRunStore.getState().replaceRuns([{ ...base, usage }])
    useAppStore.setState({ models: [model({ input: 1, cached_input: 0.1, output: 2 })] })
    const { unmount } = render(<RunsPanel projectId="demo" />)
    expect(row('a').textContent).toContain('$0.750')
    unmount()
    useAppStore.setState({ models: [model(null)] })
    render(<RunsPanel projectId="demo" />)
    expect(row('a').textContent).toContain('—')
  })

  it('shows the script path and the exit code of the selected script run', () => {
    useRunStore.getState().replaceRuns([
      { ...scriptRun, status: 'finished', script: { ...scriptRun.script!, exit_code: 3, ended: 'exit', duration_s: 1.5 } },
    ])
    render(<RunsPanel projectId="demo" />)
    const detail = screen.getByTestId('run-script-detail')
    expect(detail.textContent).toContain('agents/a/workspace/tool.py --fast')
    expect(detail.textContent).toContain('exit code 3')
  })

  it('shows the stage timeline of the run the user selects', () => {
    useRunStore.getState().replaceRuns([
      { ...base, run_id: 'r1', stages: [] },
      {
        ...base,
        run_id: 'r2',
        created_at: '2026-09-27T09:00:00Z',
        stages: [
          {
            folder: '10-extract', status: 'finished', attempts: 1, iterations: 2, attempt_iterations: 2,
            usage: { prompt_tokens: 10, completion_tokens: 1, cached_tokens: 0 },
            attempt_usage: { prompt_tokens: 10, completion_tokens: 1, cached_tokens: 0 },
            usage_known: true, cache_reported: false, attempt_cache_reported: false, ended_by: 'finish_stage',
            reason: null, started_at: null, finished_at: null, outputs: [], masking: [],
          },
        ],
      },
    ])
    render(<RunsPanel projectId="demo" />)
    fireEvent.click(screen.getAllByRole('option')[1])
    expect(within(screen.getByTestId('stage-timeline')).getByText('10-extract')).toBeTruthy()
  })

  it('shows the cache hit rate only when the provider reported the cache', () => {
    const usage = { prompt_tokens: 1_000, completion_tokens: 20, cached_tokens: 820 }
    useRunStore.getState().replaceRuns([{ ...base, usage, cache_reported: true }])
    const { unmount } = render(<RunsPanel projectId="demo" />)
    expect(screen.getByText('82% cached')).toBeTruthy()
    unmount()
    useRunStore.getState().replaceRuns([{ ...base, usage, cache_reported: false }])
    render(<RunsPanel projectId="demo" />)
    expect(screen.queryByText(/cached/)).toBeNull()
  })

  it('offers Resume on a failed agent run only', () => {
    useRunStore.getState().replaceRuns([{ ...base, status: 'failed' }])
    const { unmount } = render(<RunsPanel projectId="demo" />)
    expect(screen.getByRole('button', { name: 'Resume' })).toBeTruthy()
    unmount()
    useRunStore.getState().replaceRuns([{ ...scriptRun, status: 'failed' }])
    render(<RunsPanel projectId="demo" />)
    expect(screen.queryByRole('button', { name: 'Resume' })).toBeNull()
  })

  it('Delete asks, deletes the run and reads the runs again', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const answer: MutationResponse = {
      project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_declared: [] },
      edge_id: null,
      node_id: null,
      renamed: {},
    }
    const remove = vi.spyOn(api, 'deleteRun').mockResolvedValue(answer)
    vi.spyOn(api, 'listRuns').mockResolvedValue({ runs: [] })
    useRunStore.getState().replaceRuns([base])
    render(<RunsPanel projectId="demo" />)
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    expect(remove).toHaveBeenCalledWith('demo', 'a', 'r1')
    await waitFor(() => expect(useRunStore.getState().runs).toEqual({}))
  })
})
```

Add to `frontend/src/api/ws.test.ts`:

```ts
it('reads the runs again when a run folder itself changes (a run deleted or made)', async () => {
  const { api } = await import('./client')
  const listRuns = vi.spyOn(api, 'listRuns').mockResolvedValue({ runs: [] })
  connectCanvasSocket('demo', vi.fn())
  const socket = FakeSocket.instances[0]
  socket.onopen?.()
  listRuns.mockClear()
  const frame = (seq: number, path: string) => ({
    data: JSON.stringify({ type: 'file.changed', seq, payload: { path }, author: { kind: 'user', id: 'local' } }),
  })
  socket.onmessage?.(frame(1, 'agents/a/runs/r1'))
  expect(listRuns).toHaveBeenCalledWith('demo')
  listRuns.mockClear()
  socket.onmessage?.(frame(2, 'agents/a/runs/r1/run.log'))
  expect(listRuns).not.toHaveBeenCalled()
  listRuns.mockRestore()
})
```

- [ ] **Step 2: Run to see them fail**

Run: `cd frontend && npx vitest run src/money.test.ts src/console src/runs/RunsPanel.test.tsx src/api/ws.test.ts`
Expected: FAIL (`Cannot find module './money'`, `'./parseRunLog'`, `'./useRunLogTail'`, `'./Console'`, `'./RunsPanel'`; `listRuns` is not called for a run folder).

- [ ] **Step 3: Implement**

`frontend/src/api/runTypes.ts` — add after `OutputEntry` (:445), unless `grep -n "export type Prices" frontend/src/api/runTypes.ts` shows that Task 7 added it for the model form:

```ts
/** The optional prices of a model entry (R3): USD per million tokens for
 *  input, cached input (null: the input price) and output. */
export type Prices = Wire<components['schemas']['Prices']>
```

`frontend/src/money.ts`:

```ts
import type { ModelView, Prices, Usage } from './api/runTypes'

const MILLION = 1_000_000

/**
 * What a usage costs in USD (R3), or null when the model entry has no
 * prices. The panels calculate it when they show it; nothing stores it. A
 * cached prompt token costs the cached price (the input price when the entry
 * has none); every other prompt token costs the input price.
 */
export function costOf(
  usage: { prompt_tokens: number; completion_tokens: number; cached_tokens: number },
  prices: Prices | null,
): number | null {
  if (!prices) return null
  const cached = Math.min(usage.cached_tokens, usage.prompt_tokens)
  const fresh = usage.prompt_tokens - cached
  const cachedPrice = prices.cached_input ?? prices.input
  return (fresh * prices.input + cached * cachedPrice + usage.completion_tokens * prices.output) / MILLION
}

/** "—" with no cost, "$0.118" under one dollar, "$12.50" from one dollar. */
export function formatCost(usd: number | null): string {
  if (usd === null) return '—'
  return `$${usd.toFixed(usd < 1 ? 3 : 2)}`
}

/** The prices of the model entry `label`, or null (no such entry, no prices). */
export function pricesFor(models: ModelView[], label: string | null | undefined): Prices | null {
  if (!label) return null
  return models.find((model) => model.label === label)?.prices ?? null
}

/** The cost as a panel shows it: a dash when the provider gave no usage,
 *  because a cost of $0.000 there would not be true. */
export function costLabel(usage: Usage, usageKnown: boolean, prices: Prices | null): string {
  return formatCost(usageKnown ? costOf(usage, prices) : null)
}
```

`frontend/src/console/parseRunLog.ts`:

```ts
/**
 * `run.log` as Console lines (SPEC §4, Console.md). The format (Task 5,
 * `runtime/report.py`): each event is one line,
 * `<ISO time> [<kind>] <detail>`, and the detail of a stage event starts
 * with the stage folder (`10-extract #3 …`). A line of exactly four spaces
 * and `stdout | ` or `stderr | ` continues the event above it: the redacted
 * streams of a `run_script` call, or of a script run.
 */
export type ConsoleKind = 'stage' | 'event' | 'tool' | 'stdout' | 'stderr' | 'error' | 'end'

export interface ConsoleLine {
  kind: ConsoleKind
  /** The ISO time of the event; null for a heading and a stream line. */
  time: string | null
  /** The stage folder the line belongs to; null outside a stage. */
  stage: string | null
  text: string
}

// The line breaks of Python's `str.splitlines`, which the backend uses for
// the stream lines.
const LINE_BREAK = /\r\n|[\n\r\v\f\x1c\x1d\x1e\x85  ]/
const EVENT = /^(\S+) \[([a-z_]+)\] ?(.*)$/
const STREAM = /^ {4}(stdout|stderr) \|(?: (.*))?$/
const STAGE = /^(\d+-[^\s#]+)(?: #\d+)?(?: (.*))?$/
const NOTE = /^… \(.*\)$/

export function parseRunLog(text: string): ConsoleLine[] {
  const lines: ConsoleLine[] = []
  let stage: string | null = null
  for (const raw of text.split(LINE_BREAK)) {
    if (raw.trim() === '') continue
    const stream = STREAM.exec(raw)
    if (stream) {
      lines.push({ kind: stream[1] as 'stdout' | 'stderr', time: null, stage, text: stream[2] ?? '' })
      continue
    }
    const event = EVENT.exec(raw)
    if (!event) {
      lines.push({ kind: 'event', time: null, stage, text: raw })
      continue
    }
    const [, time, kind, detail] = event
    const located = STAGE.exec(detail)
    let body = detail
    if (located) {
      if (located[1] !== stage) {
        stage = located[1]
        lines.push({ kind: 'stage', time: null, stage, text: stage })
      }
      body = located[2] ?? ''
    } else if (kind === 'script') {
      stage = null
    }
    lines.push({ kind: classify(kind, body), time, stage, text: body })
  }
  return lines
}

function classify(kind: string, body: string): ConsoleKind {
  if (kind === 'tool_call') return 'tool'
  if (kind === 'fail') return 'error'
  if (kind === 'tool_result') return /^[^\s:]+: error\b/.test(body) ? 'error' : 'event'
  if (kind === 'end') return /\bfailed\b/.test(body) ? 'error' : 'end'
  return 'event'
}

/** The first line of a cut stream says what is not shown: the Console shows
 *  it muted, as part of its stream, and never as an error. */
export function isStreamNote(line: ConsoleLine): boolean {
  return (line.kind === 'stdout' || line.kind === 'stderr') && NOTE.test(line.text)
}
```

`frontend/src/console/useRunLogTail.ts`:

```ts
import { useCallback, useEffect, useRef, useState } from 'react'

import { ApiError, api, RANGE_MAX_BYTES } from '../api/client'
import { fileChangeSeq, useCanvasStore } from '../store/canvasStore'
import { splitPath } from '../windows/paths'

/** A burst of writes makes one read (R8). */
export const TAIL_DEBOUNCE_MS = 250
const MAX_ROUNDS = 64
const encoder = new TextEncoder()

interface Shown {
  path: string | null
  text: string
  gone: boolean
}

interface Job {
  /** Moves on each new path: an answer for an older path is dropped. */
  generation: number
  /** The byte where the next read starts; null before the first read. */
  offset: number | null
  timer: ReturnType<typeof setTimeout> | null
  reading: boolean
  again: boolean
}

/**
 * Reads what the file got since the last read: whole lines only, and the
 * byte where the next read starts. The server says where its text ends
 * (`FileRange.end`, a byte offset); a part of a line after the last line
 * break is read again next time. With no offset yet it reads the last
 * 256 KiB and drops the first line, which can be cut. A file that is now
 * shorter than the offset was written again: it is read again from its end.
 */
async function readNew(projectId: string, path: string, from: number | null) {
  let offset = from
  let replace = from === null
  let text = ''
  for (let round = 0; round < MAX_ROUNDS; round += 1) {
    const range = await api.readRange(projectId, path, offset ?? -RANGE_MAX_BYTES)
    if (offset !== null && range.size < offset) {
      offset = null
      replace = true
      text = ''
      continue
    }
    let chunk = range.text
    if (offset === null && range.offset > 0) chunk = chunk.slice(chunk.indexOf('\n') + 1)
    const end = range.end
    const cut = chunk.lastIndexOf('\n') + 1
    text += chunk.slice(0, cut)
    offset = end - encoder.encode(chunk.slice(cut)).length
    if (end >= range.size) break
  }
  return { text, offset: offset ?? 0, replace }
}

/**
 * The text of a growing log file (R8). The first read takes the last
 * 256 KiB. After that, each `file.changed` frame for the file, or for its
 * folder (a deleted run), starts a read from the last offset 250 ms later;
 * the changes in those 250 ms go into the same read. A 404 sets `gone` and
 * keeps the text that was shown. No new file, event or server state.
 */
export function useRunLogTail(projectId: string, path: string | null): { text: string; gone: boolean } {
  const fileSeq = useCanvasStore(fileChangeSeq(path))
  const folderSeq = useCanvasStore(fileChangeSeq(path === null ? null : splitPath(path).folder))
  const [shown, setShown] = useState<Shown>({ path: null, text: '', gone: false })
  const job = useRef<Job>({ generation: 0, offset: null, timer: null, reading: false, again: false })

  const schedule = useCallback(
    (delay: number) => {
      const current = job.current
      if (path === null) return
      if (current.reading) {
        current.again = true
        return
      }
      if (current.timer !== null) return
      const generation = current.generation
      current.timer = setTimeout(() => {
        current.timer = null
        current.reading = true
        readNew(projectId, path, current.offset)
          .then(
            (result) => {
              if (generation !== current.generation) return
              current.offset = result.offset
              setShown((before) => ({
                path,
                gone: false,
                text: result.replace || before.path !== path ? result.text : before.text + result.text,
              }))
            },
            (failure: unknown) => {
              if (generation !== current.generation) return
              if (failure instanceof ApiError && failure.status === 404) {
                setShown((before) => ({ path, gone: true, text: before.path === path ? before.text : '' }))
              }
              // Another failure keeps what is shown; the next change reads again.
            },
          )
          .finally(() => {
            if (generation !== current.generation) return
            current.reading = false
            if (current.again) {
              current.again = false
              schedule(TAIL_DEBOUNCE_MS)
            }
          })
      }, delay)
    },
    [projectId, path],
  )

  // A new path starts again from nothing.
  useEffect(() => {
    const current = job.current
    current.generation += 1
    current.offset = null
    current.reading = false
    current.again = false
    if (current.timer !== null) clearTimeout(current.timer)
    current.timer = null
    schedule(0)
    return () => {
      current.generation += 1
      if (current.timer !== null) clearTimeout(current.timer)
      current.timer = null
      current.reading = false
    }
  }, [schedule])

  useEffect(() => {
    schedule(TAIL_DEBOUNCE_MS)
  }, [schedule, fileSeq, folderSeq])

  if (path === null || shown.path !== path) return { text: '', gone: false }
  return { text: shown.text, gone: shown.gone }
}
```

`frontend/src/runs/runStatus.ts`:

```ts
import type { RunView } from '../api/runTypes'

/** The tone of a state dot (ListRow.md, StateIndicators.md). */
export type DotTone = 'running' | 'success' | 'danger' | 'warning' | 'idle'

const WORDS: Record<RunView['status'], string> = {
  pending: 'Starting',
  running: 'Running',
  finished: 'Finished',
  failed: 'Failed',
  cancelled: 'Cancelled',
  interrupted: 'Interrupted',
}

const TONES: Record<RunView['status'], DotTone> = {
  pending: 'running',
  running: 'running',
  finished: 'success',
  failed: 'danger',
  cancelled: 'warning',
  interrupted: 'warning',
}

/** The word that goes with a dot: a color is never the only sign. */
export const runWord = (status: RunView['status']): string => WORDS[status]

export const runTone = (status: RunView['status']): DotTone => TONES[status]
```

`frontend/src/runs/runActions.ts`:

```ts
import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { RunView } from '../api/runTypes'
import { useCanvasStore } from '../store/canvasStore'
import { useRunStore } from '../store/runStore'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'

const LIVE: ReadonlySet<RunView['status']> = new Set(['pending', 'running'])

export function isLiveRun(run: RunView): boolean {
  return LIVE.has(run.status)
}

/** SPEC §5: a run of the workflow continues from the stage that stopped. A
 *  script run has no stage: the user runs it again. */
export function canResume(run: RunView): boolean {
  return run.kind === 'agent' && (run.status === 'failed' || run.status === 'cancelled' || run.status === 'interrupted')
}

/**
 * Start, resume or cancel. The run in the answer goes into the store at
 * once; the `run.changed` frames come after it. When the environment is
 * not ready for the run (Phase 8C), the Environment panel opens: its state
 * and its failed log are there.
 */
export function runCall(call: Promise<RunView>): void {
  call
    .then((run) => useRunStore.getState().upsertRun(run))
    .catch((failure) => {
      useToastStore.getState().push({ kind: 'error', message: errorMessage(failure) })
      if (failure instanceof ApiError && failure.code === 'environment_not_ready') useShellStore.getState().openPanel('environment')
    })
}

/**
 * Deletes a run and its folder after a confirmation. SPEC §7: the files of
 * a run are records, and this delete cannot be undone. The server sends no
 * `run.changed` frame for a delete, so the runs are read again.
 */
export function deleteRun(projectId: string, run: RunView): void {
  if (!window.confirm(`Delete run ${run.run_id} and its whole folder? This cannot be undone.`)) return
  api
    .deleteRun(projectId, run.agent, run.run_id)
    .then((res) => {
      useCanvasStore.getState().replaceFromServer(res.project)
      return api.listRuns(projectId)
    })
    .then((result) => useRunStore.getState().replaceRuns(result.runs))
    .catch((failure) => useToastStore.getState().push({ kind: 'error', message: errorMessage(failure) }))
}
```

`frontend/src/console/Console.tsx`:

```tsx
import { useLayoutEffect, useMemo, useRef, useState } from 'react'

import type { RunView } from '../api/runTypes'
import { isLiveRun } from '../runs/runActions'
import { runTone, runWord } from '../runs/runStatus'
import { useRunStore } from '../store/runStore'
import { formatClock, formatWhen } from '../time'
import { Segmented } from '../ui/Segmented'
import { splitPath } from '../windows/paths'
import { useOpenWindow } from '../windows/useOpenWindow'
import { isStreamNote, parseRunLog, type ConsoleKind, type ConsoleLine } from './parseRunLog'
import { useRunLogTail } from './useRunLogTail'

/** The Console shows the last 2,000 lines; "Open run.log" shows them all. */
export const CONSOLE_LINE_LIMIT = 2_000
const FOLLOW_SLACK_PX = 8

const ROW_CLASS: Record<ConsoleKind, string> = {
  stage: 'stage',
  event: '',
  tool: 'tool',
  stdout: 'out',
  stderr: 'err',
  error: 'err',
  end: 'ok',
}

const PREFIX: Partial<Record<ConsoleKind, string>> = { tool: '› ', end: '✓ ' }

interface Shown {
  runId: string
  folder: string
  label: string
  /** True when the user chose the run: a new run does not take its place. */
  chosen: boolean
}

const newestFirst = (a: RunView, b: RunView) => (a.created_at < b.created_at ? 1 : -1)

const showRun = (run: RunView, chosen: boolean, now: Date): Shown => ({
  runId: run.run_id,
  folder: `${run.agent_path}/runs/${run.run_id}`,
  label: runLabel(run, now),
  chosen,
})

function runLabel(run: RunView, now: Date): string {
  const kind = run.kind === 'script' ? ' · script' : ''
  return `${run.agent}${kind} · ${formatWhen(run.created_at, now)} · ${runWord(run.status)}`
}

const isErrorLine = (line: ConsoleLine) =>
  line.kind === 'stage' || line.kind === 'error' || (line.kind === 'stderr' && !isStreamNote(line))

/**
 * The live log of a run (SPEC §4, Console.md): stage headings, tool calls,
 * script output, errors. It reads `run.log` of the run and adds no state.
 */
export function Console({ projectId }: { projectId: string }) {
  const runs = useRunStore((s) => s.runs)
  const openWindow = useOpenWindow()
  const ordered = useMemo(() => Object.values(runs).sort(newestFirst), [runs])
  const auto = ordered.find(isLiveRun) ?? ordered[0]
  // eslint-disable-next-line react/purity -- read once per render, not stored
  const now = new Date()
  const [shown, setShown] = useState<Shown | null>(null)

  // Which run to show: the running run, else the newest. A run that starts
  // later takes the place of the shown one, unless the user chose a run. A
  // shown run that is deleted stays, with a note. Adjusted during render,
  // React's pattern for state that follows a store value.
  if (auto && (shown === null || (!shown.chosen && shown.runId !== auto.run_id && runs[shown.runId] !== undefined))) {
    setShown(showRun(auto, false, now))
  }

  const run = shown ? runs[shown.runId] : undefined
  const deleted = shown !== null && run === undefined
  const { text, gone } = useRunLogTail(projectId, shown ? `${shown.folder}/run.log` : null)
  const lines = useMemo(() => parseRunLog(text), [text])
  const [errorsOnly, setErrorsOnly] = useState(false)
  const filtered = useMemo(() => (errorsOnly ? lines.filter(isErrorLine) : lines), [lines, errorsOnly])
  const visible = filtered.length > CONSOLE_LINE_LIMIT ? filtered.slice(-CONSOLE_LINE_LIMIT) : filtered
  const live = run !== undefined && isLiveRun(run)

  // Follow (Console.md): keep the view at the end while the user is there.
  const [follow, setFollow] = useState(true)
  const scrollRef = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const element = scrollRef.current
    if (follow && element) element.scrollTop = element.scrollHeight
  }, [visible, follow])
  const onScroll = () => {
    const element = scrollRef.current
    if (!element) return
    const atEnd = element.scrollHeight - element.scrollTop - element.clientHeight < FOLLOW_SLACK_PX
    if (atEnd !== follow) setFollow(atEnd)
  }

  if (shown === null) {
    return (
      <section className="wc-console-panel" aria-label="Console" data-testid="console">
        <p className="wc-files-empty">No runs yet. The log of a run shows here when it starts.</p>
      </section>
    )
  }

  const choose = (runId: string) => {
    const next = runs[runId]
    if (next) setShown(showRun(next, true, now))
  }

  const script = run?.script ?? null

  return (
    <section className="wc-console-panel" aria-label="Console" data-testid="console">
      <div className="wc-console-bar">
        <span className={`wc-dot ${run ? runTone(run.status) : 'idle'}`} aria-hidden="true" />
        <select className="wc-field wc-select" aria-label="Run" value={shown.runId} onChange={(event) => choose(event.target.value)}>
          {deleted && <option value={shown.runId}>{`${shown.label} (deleted)`}</option>}
          {ordered.map((candidate) => (
            <option key={candidate.run_id} value={candidate.run_id}>
              {runLabel(candidate, now)}
            </option>
          ))}
        </select>
        <Segmented
          label="Show"
          value={errorsOnly ? 'errors' : 'all'}
          options={[
            { value: 'all', label: 'All' },
            { value: 'errors', label: 'Errors' },
          ]}
          onChange={(value) => setErrorsOnly(value === 'errors')}
        />
        <span className="wc-spacer" />
        <button type="button" className="wc-btn" aria-pressed={follow} title="Keep the view at the end of the log" onClick={() => setFollow(true)}>
          Follow
        </button>
        {script && script.ended !== null && !deleted && (
          <>
            <button type="button" className="wc-btn" onClick={() => openWindow(`${shown.folder}/stdout.txt`)}>
              Open stdout.txt
            </button>
            <button type="button" className="wc-btn" onClick={() => openWindow(`${shown.folder}/stderr.txt`)}>
              Open stderr.txt
            </button>
          </>
        )}
        <button type="button" className="wc-btn" disabled={deleted || gone} onClick={() => openWindow(`${shown.folder}/run.log`)}>
          Open run.log
        </button>
      </div>
      {(deleted || gone) && (
        <p className="wc-console-note" role="status">
          {deleted
            ? 'This run was deleted. The lines below are what the Console showed.'
            : 'run.log is gone. The lines below are what the Console showed.'}
        </p>
      )}
      <div className="wc-console" ref={scrollRef} onScroll={onScroll} role="log" aria-label="Run log">
        {filtered.length > CONSOLE_LINE_LIMIT && (
          <div className="wc-line note">
            <span className="t" />
            <span className="m">Earlier lines are in run.log.</span>
          </div>
        )}
        {visible.map((line, index) => {
          const note = isStreamNote(line)
          const tail = live && index === visible.length - 1 ? ' live' : ''
          return (
            <div key={index} className={`wc-line ${note ? 'out note' : ROW_CLASS[line.kind]}${tail}`}>
              <span className="t">{line.time ? formatClock(line.time) : ''}</span>
              <span className="m">
                {PREFIX[line.kind] ?? ''}
                {line.text}
              </span>
            </div>
          )
        })}
        {script && script.ended === null && (
          <div className="wc-line out live">
            <span className="t" />
            <span className="m">
              Running <code>{splitPath(script.path).name}</code>…
            </span>
          </div>
        )}
      </div>
    </section>
  )
}
```

`frontend/src/runs/RunsPanel.tsx`:

```tsx
import { useMemo, useState, type KeyboardEvent } from 'react'

import { api } from '../api/client'
import type { RunView } from '../api/runTypes'
import { costLabel, pricesFor } from '../money'
import { useAppStore } from '../store/appStore'
import { spendLabel, stageSummary, useRunStore } from '../store/runStore'
import { formatDuration, formatWhen } from '../time'
import { splitPath } from '../windows/paths'
import { CacheRate } from './CacheRate'
import { RunLinks } from './RunLinks'
import { canResume, deleteRun, isLiveRun, runCall } from './runActions'
import { runTone, runWord } from './runStatus'
import { ScriptDetail } from './ScriptDetail'
import { StageTimeline } from './StageTimelineView'

const newestFirst = (a: RunView, b: RunView) => (a.created_at < b.created_at ? 1 : -1)

/**
 * The runs of the project (SPEC §4): newest first, each with its state,
 * cost and time; under the list, the selected run (the newest one at first):
 * its stage timeline or its script, Cancel, Resume (agent runs) and Delete.
 * It reads `run.changed` state from the store and never tails `run.log`;
 * the Console does that.
 */
export function RunsPanel({ projectId }: { projectId: string }) {
  const runs = useRunStore((s) => s.runs)
  const models = useAppStore((s) => s.models)
  const ordered = useMemo(() => Object.values(runs).sort(newestFirst), [runs])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const selected = (selectedId !== null ? runs[selectedId] : undefined) ?? ordered[0]
  // No timer: the next run.changed frame renders the times again.
  // eslint-disable-next-line react/purity -- read once per render, not stored
  const now = Date.now()

  if (ordered.length === 0) {
    return (
      <section className="wc-runs" aria-label="Runs" data-testid="runs-panel">
        <p className="wc-files-empty">No runs yet.</p>
      </section>
    )
  }

  const onRowKey = (event: KeyboardEvent<HTMLLIElement>, runId: string) => {
    if (event.key !== 'Enter' && event.key !== ' ') return
    event.preventDefault()
    setSelectedId(runId)
  }

  return (
    <section className="wc-runs" aria-label="Runs" data-testid="runs-panel">
      <ul className="wc-list wc-runs-list" role="listbox" aria-label="Runs">
        {ordered.map((run) => (
          <li
            key={run.run_id}
            role="option"
            aria-selected={run.run_id === selected?.run_id}
            tabIndex={0}
            className="wc-list-row"
            onClick={() => setSelectedId(run.run_id)}
            onKeyDown={(event) => onRowKey(event, run.run_id)}
          >
            <span className={`wc-dot ${runTone(run.status)}`} aria-hidden="true" />
            <span className="wc-name">{run.agent}</span>
            {run.kind === 'script' && <span className="wc-badge">script</span>}
            <span className={`wc-run-word ${run.status}`}>{runWord(run.status)}</span>
            <span className="wc-meta wc-run-where">{run.script ? splitPath(run.script.path).name : stageSummary(run)}</span>
            <span className="wc-meta" title="The cost, from the prices of the model">
              {costLabel(run.usage, run.usage_known, pricesFor(models, run.model.label))}
            </span>
            <span className="wc-meta">{formatWhen(run.created_at, new Date(now))}</span>
          </li>
        ))}
      </ul>
      {selected && <RunDetail projectId={projectId} run={selected} now={now} />}
    </section>
  )
}

function RunDetail({ projectId, run, now }: { projectId: string; run: RunView; now: number }) {
  const live = isLiveRun(run)
  const end = run.finished_at ? Date.parse(run.finished_at) : now
  return (
    <div className="wc-run-detail" aria-label={`Run ${run.run_id}`}>
      <div className="wc-run-detail-head">
        <code>{run.run_id}</code>
        <span className="wc-meta">{formatDuration(end - Date.parse(run.created_at))}</span>
        {/* A budget is per stage (SPEC §11): the run total has no denominator. */}
        <span className="run-spend">{spendLabel(run.usage, run.usage_known)}</span>
        <CacheRate usage={run.usage} usageKnown={run.usage_known} cacheReported={run.cache_reported} />
        <span className="wc-spacer" />
        {live && (
          <button type="button" className="wc-btn" onClick={() => runCall(api.cancelRun(projectId, run.agent, run.run_id))}>
            Cancel
          </button>
        )}
        {canResume(run) && (
          <button type="button" className="wc-btn" onClick={() => runCall(api.resumeRun(projectId, run.agent, run.run_id))}>
            Resume
          </button>
        )}
        <button
          type="button"
          className="wc-btn danger"
          disabled={live}
          title={live ? 'Cancel the run before you delete it.' : 'Delete the run and its folder'}
          onClick={() => deleteRun(projectId, run)}
        >
          Delete
        </button>
      </div>
      {run.reason && <p className="wc-run-reason">{run.reason}</p>}
      {run.script ? <ScriptDetail script={run.script} /> : <StageTimeline run={run} />}
      <RunLinks projectId={projectId} run={run} />
    </div>
  )
}
```

`frontend/src/runs/RunLinks.tsx` — replace the whole file:

```tsx
import type { RunView } from '../api/runTypes'
import { useFilesStore } from '../files/filesStore'
import { useShellStore } from '../store/shellStore'
import { OpenInVsCode } from '../vscode/OpenInVsCode'
import { useOpenWindow } from '../windows/useOpenWindow'

/**
 * Quick links into a run (SPEC §4): the report and the log in file windows
 * (read-only, `isRecord`), the run folder in the Files panel — the trail of
 * a failed attempt: scratch scripts, dumps, the files the agent wrote —
 * and "Open in VS Code" on the run folder.
 */
export function RunLinks({ projectId, run }: { projectId: string; run: RunView }) {
  const openWindow = useOpenWindow()
  const openFolder = useFilesStore((s) => s.openFolder)
  const openPanel = useShellStore((s) => s.openPanel)
  const folder = `${run.agent_path}/runs/${run.run_id}`

  return (
    <div className="run-links">
      <button type="button" className="link" onClick={() => openWindow(`${folder}/run-report.md`)}>
        Report
      </button>
      <button type="button" className="link" onClick={() => openWindow(`${folder}/run.log`)}>
        Log
      </button>
      <button
        type="button"
        className="link"
        onClick={() => {
          openFolder(folder)
          openPanel('files')
        }}
      >
        Show in Files
      </button>
      <OpenInVsCode projectId={projectId} relpath={folder} kind="folder" label="Open run folder in VS Code" />
    </div>
  )
}
```

`frontend/src/inspector/AgentSettings.tsx` — the run actions move to `runs/runActions.ts`:
- imports: `import { api } from '../api/client'` (no `ApiError`); `import type { AgentSettingsView } from '../api/runTypes'` (no `RunView`); add `import { canResume, deleteRun, runCall } from '../runs/runActions'`; delete `import { useShellStore } from '../store/shellStore'`.
- delete `const openPanel = useShellStore((s) => s.openPanel)` (:45), the function `act` (:128-135) and the function `removeRun` (:137-151).
- Run: `onClick={() => runCall(api.startRun(projectId, slug))}`; Cancel: `onClick={() => runCall(api.cancelRun(projectId, slug, run.run_id))}`; the Resume condition becomes `{canResume(run) && (` with `onClick={() => runCall(api.resumeRun(projectId, slug, run.run_id))}`; Delete: `onClick={() => deleteRun(projectId, run)}`.

`frontend/src/api/ws.ts` — import `parseRunPath` from `'../runPath'`; in `connectCanvasSocket`, put the runs read into one function beside `reloadEnvironment`:

```ts
  // The runs, read again: on every open (the resync), and when a run folder
  // itself is made or deleted. A delete sends no `run.changed` frame, and
  // without this read a deleted run stays in the Runs panel and the Console
  // of every other client.
  const reloadRuns = () => {
    api
      .listRuns(projectId)
      .then((result) => useRunStore.getState().resyncRuns(result.runs))
      .catch(() => {
        // Same transport as the socket: if this GET fails, the socket is
        // about to drop too and the next reconnect retries.
      })
  }
```

`onopen` calls `reloadRuns()` in place of its own `api.listRuns(…)` block (:51-60). In `onmessage`, before the `environment/` check (:106):

```ts
      if (frame.type === 'file.changed') {
        const changed = parseRunPath((frame.payload as FileChangedPayload).path)
        if (changed && changed.rest.length === 0) reloadRuns()
      }
```

Note: `resyncRuns` sets the run store's high-water mark to 0, the same as at an open; a `run.changed` frame after it still lands.

`frontend/src/shell/Layout.tsx` — the `console` and `runs` entries of the `components` map (Task 8 gave them first entries; these replace them) and their imports; delete `import { RunMonitor } from '../runs/RunMonitor'`:

```tsx
import { Console } from '../console/Console'
import { RunsPanel } from '../runs/RunsPanel'
// …
      console: () => <Console projectId={projectId} />,
      runs: () => <RunsPanel projectId={projectId} />,
```

`frontend/src/windows/MinimizedFilesTray.tsx:76-77` — the comment ends "Hidden entirely when nothing is minimized: an empty state costs nothing."

Delete `frontend/src/runs/RunMonitor.tsx` and `frontend/src/runs/RunMonitor.test.tsx`.

`frontend/src/app.css` — delete `.run-monitor`, `.run-monitor-bar`, `.run-monitor-summary`, `.run-monitor-list`, `.run-row`, `.run-row-line`, `.run-row-agent`, `.run-row-stage`, `.run-row-reason`, `.run-files`, `.run-file-folder` and the comment "A dockview panel of its own, tabbed with Unplaced files and History …"; rename the section comment "Run monitor, run list, stage timeline" to "Run list and stage timeline"; add:

```css
/* -- Console (SPEC §4, Console.md) ----------------------------------------- */
.wc-console-panel { height: 100%; display: flex; flex-direction: column; min-height: 0; background: var(--surface-1); }
.wc-console-bar { display: flex; align-items: center; gap: var(--space-3); padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--hairline); flex-wrap: wrap; }
.wc-console-bar .wc-select { width: auto; max-width: 260px; font-size: var(--fs-secondary); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.wc-console-note { margin: 0; padding: var(--space-3) var(--space-5); font-size: var(--fs-secondary); color: var(--text-secondary); background: var(--surface-2); border-bottom: 1px solid var(--hairline); }
.wc-console { flex: 1; min-height: 0; overflow: auto; margin: 0; padding: var(--space-3) 0; background: var(--surface-2); font-family: var(--font-mono); font-size: var(--fs-secondary); line-height: 1.6; }
.wc-line { display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: var(--space-4); padding: 0 var(--space-5); white-space: pre-wrap; overflow-wrap: anywhere; }
.wc-line .t { color: var(--text-tertiary); font-variant-numeric: tabular-nums; }
.wc-line.stage { color: var(--text-primary); font-weight: 600; margin-top: var(--space-2); }
.wc-line.tool .m { color: var(--accent-text); }
.wc-line.out .m { color: var(--text-secondary); }
.wc-line.err { background: var(--surface-3); }
.wc-line.err .m { color: var(--status-danger); }
.wc-line.ok .m { color: var(--status-success); }
.wc-line.note .m { color: var(--text-tertiary); }
.wc-line.live .m::after { content: ''; display: inline-block; width: 7px; height: 13px; margin-left: 2px; vertical-align: -2px; background: var(--accent-ring); animation: wc-blink 1s steps(1) infinite; }
@keyframes wc-blink { 50% { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .wc-line.live .m::after { animation: none; } }

/* -- Runs panel (SPEC §4) --------------------------------------------------- */
.wc-runs { height: 100%; display: flex; flex-direction: column; min-height: 0; background: var(--surface-1); }
.wc-runs-list { flex: 1; min-height: 0; overflow: auto; }
.wc-runs-list .wc-list-row:focus-visible { outline: var(--focus-width) solid var(--accent-ring); outline-offset: -2px; }
.wc-run-word { font-size: var(--fs-caption); font-weight: 600; color: var(--text-secondary); }
.wc-run-word.running,
.wc-run-word.pending { color: var(--accent-text); }
.wc-run-word.failed { color: var(--status-danger); }
.wc-run-word.finished { color: var(--status-success); }
.wc-run-where { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.wc-run-detail { border-top: 1px solid var(--hairline); padding: var(--space-4) var(--space-5); overflow: auto; max-height: 55%; display: flex; flex-direction: column; gap: var(--space-3); }
.wc-run-detail-head { display: flex; align-items: center; gap: var(--space-3); font-size: var(--fs-secondary); flex-wrap: wrap; }
.wc-run-reason { margin: 0; color: var(--status-danger); font-size: var(--fs-secondary); }
```

`frontend/e2e/happy-path.spec.ts` — the run check after step 8 (:205-209) reads the Runs panel, which is a tab of the Console group:

```ts
  // The Runs panel lists the run and its end (BUG-023 fixed: an HTTP
  // response with a live snapshot cannot overwrite a terminal one that a
  // run.changed frame already wrote).
  await page.getByRole('tab', { name: 'Runs', exact: true }).click()
  await expect(page.getByTestId('runs-panel')).toContainText('Finished', { timeout: 30_000 })
  // The Console shows the log of the same run.
  await page.getByRole('tab', { name: 'Console', exact: true }).click()
  await expect(page.getByTestId('console')).toContainText('10-extract', { timeout: 30_000 })
```

- [ ] **Step 4: Run the tests**

Run: `cd frontend && npx vitest run src/money.test.ts src/console src/runs src/api/ws.test.ts src/inspector`
Expected: PASS.

Then: `cd frontend && npm test && npm run lint && npm run build && npm run e2e` → PASS, and this grep returns nothing:

```bash
cd frontend && grep -rn "RunMonitor\|run-monitor\|run-row\|run-files\|run-file-folder" src e2e
```

- [ ] **Step 5: Commit**

```bash
git add -A frontend
git commit -m "9: the Console tails run.log; the Runs panel replaces the run monitor

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
