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
  compaction_settings: null,
  compaction_trigger_tokens: null,
  reason: null,
  budget: null,
  script_limits: null,
  script: null, stage_run: null,
  run_id: 'r1',
}

const scriptRun: RunView = {
  ...base,
  run_id: 's1',
  kind: 'script',
  status: 'running',
  created_at: '2026-09-27T11:00:00Z',
  finished_at: null,
  script: { path: 'agents/a/workspace/tool.py', args: ['--fast'], exit_code: null, ended: null, duration_s: null, made: [], made_truncated: false, made_hidden: 0 },
}

const model = (prices: ModelView['prices']): ModelView =>
  ({ label: 'm', base_url: 'https://x', model: 'm', key_set: true, key_file: null, temperature: 0, max_tokens: 1, context_window: null, prices }) as ModelView

const rows = () => within(screen.getByRole('list', { name: 'Runs' })).getAllByRole('listitem')
const row = (name: string) => rows().find((item) => item.textContent?.includes(name)) as HTMLElement
/** The button that selects the run of a row. */
const pick = (item: HTMLElement) => item.querySelector('button[data-roving]') as HTMLButtonElement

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
    const items = rows()
    expect(items[0].textContent).toContain('script')
    expect(items[0].textContent).toContain('tool.py')
    expect(items[1].textContent).not.toContain('script')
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
            reason: null, started_at: null, finished_at: null, outputs: [], masking: [], compactions: [],
          },
        ],
      },
    ])
    render(<RunsPanel projectId="demo" />)
    fireEvent.click(pick(rows()[1]))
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

  it('the Runs panel shows the stage badge, the source line and Resume for a failed stage run', () => {
    const record = { stage: '20-classify', position: 2, total: 3, source: 'r0', copied: [], copy_done: true, copied_files: 2, copied_bytes: 10, warnings: [] }
    const stageRun: RunView = { ...base, run_id: 't1', kind: 'stage', status: 'failed', stage_run: record }
    const first: RunView = {
      ...base,
      run_id: 't0',
      kind: 'stage',
      created_at: '2026-09-27T09:00:00Z',
      stage_run: { ...record, stage: '10-extract', position: 1, source: null },
    }
    useRunStore.getState().replaceRuns([stageRun, first])
    render(<RunsPanel projectId="demo" />)

    expect(within(rows()[0]).getByText('stage 20-classify').className).toContain('wc-badge')
    expect(rows()[0].textContent).toContain('20-classify · stage run')
    expect(screen.getByText('Source: run r0')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Resume' })).toBeTruthy()

    fireEvent.click(pick(rows()[1]))
    expect(within(rows()[1]).getByText('stage 10-extract')).toBeTruthy()
    expect(screen.getByText('No earlier stage')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Resume' })).toBeNull()
  })

  it('Delete asks, deletes the run and reads the runs again', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const answer: MutationResponse = {
      project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 },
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

  it('is a list of rows with buttons: no listbox, and no button inside an option', () => {
    useRunStore.getState().replaceRuns([base, scriptRun])
    render(<RunsPanel projectId="demo" />)
    expect(screen.queryByRole('listbox')).toBeNull()
    expect(screen.queryAllByRole('option')).toHaveLength(0)
    expect(rows()).toHaveLength(2)
  })

  it('marks the selected run, the newest at first', () => {
    useRunStore.getState().replaceRuns([base, scriptRun])
    render(<RunsPanel projectId="demo" />)
    expect(pick(rows()[0]).getAttribute('aria-current')).toBe('true')
    expect(pick(rows()[1]).getAttribute('aria-current')).toBeNull()
    fireEvent.click(pick(rows()[1]))
    expect(pick(rows()[1]).getAttribute('aria-current')).toBe('true')
  })

  it('announces the Delete key on the select button of each run', () => {
    useRunStore.getState().replaceRuns([base, scriptRun])
    render(<RunsPanel projectId="demo" />)
    for (const row of rows()) expect(pick(row).getAttribute('aria-keyshortcuts')).toBe('Delete')
  })

  describe('keyboard', () => {
    const three = () => {
      const second = { ...base, run_id: 'r2', created_at: '2026-09-27T09:00:00Z' }
      const third = { ...base, run_id: 'r3', created_at: '2026-09-27T08:00:00Z' }
      useRunStore.getState().replaceRuns([base, second, third])
    }
    const tabStops = () =>
      Array.from(screen.getByRole('list', { name: 'Runs' }).querySelectorAll<HTMLElement>('button')).filter((button) => button.tabIndex === 0)

    it('is one Tab stop: the selected run, and no Delete button', () => {
      three()
      render(<RunsPanel projectId="demo" />)
      expect(tabStops()).toEqual([pick(rows()[0])])
      fireEvent.click(pick(rows()[2]))
      expect(tabStops()).toEqual([pick(rows()[2])])
    })

    it('moves the focus with the arrow keys, Home and End, and the Tab stop follows it', () => {
      three()
      render(<RunsPanel projectId="demo" />)
      pick(rows()[0]).focus()
      fireEvent.keyDown(pick(rows()[0]), { key: 'ArrowDown' })
      expect(document.activeElement).toBe(pick(rows()[1]))
      expect(tabStops()).toEqual([pick(rows()[1])])
      fireEvent.keyDown(pick(rows()[1]), { key: 'End' })
      expect(document.activeElement).toBe(pick(rows()[2]))
      fireEvent.keyDown(pick(rows()[2]), { key: 'ArrowDown' })
      expect(document.activeElement).toBe(pick(rows()[2]))
      fireEvent.keyDown(pick(rows()[2]), { key: 'Home' })
      expect(document.activeElement).toBe(pick(rows()[0]))
    })

    it('the Delete key on a run does not reach the document, where React Flow deletes the selected node', () => {
      vi.spyOn(window, 'confirm').mockReturnValue(false)
      const onDocument = vi.fn()
      document.addEventListener('keydown', onDocument)
      three()
      render(<RunsPanel projectId="demo" />)
      fireEvent.keyDown(pick(rows()[1]), { key: 'Delete' })
      document.removeEventListener('keydown', onDocument)
      expect(onDocument).not.toHaveBeenCalled()
      expect(screen.getByRole('list', { name: 'Runs' }).classList.contains('nokey')).toBe(true)
    })

    it('the Delete key on a run asks and deletes that run', () => {
      vi.spyOn(window, 'confirm').mockReturnValue(true)
      const remove = vi.spyOn(api, 'deleteRun').mockResolvedValue({
        project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 },
        edge_id: null,
        node_id: null,
        renamed: {},
      })
      vi.spyOn(api, 'listRuns').mockResolvedValue({ runs: [] })
      three()
      render(<RunsPanel projectId="demo" />)
      fireEvent.keyDown(pick(rows()[1]), { key: 'Delete' })
      expect(remove).toHaveBeenCalledWith('demo', 'a', 'r2')
    })
  })

  it('has Delete on each run: its row asks, deletes that run, and is off while the run is live', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const answer: MutationResponse = {
      project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 },
      edge_id: null,
      node_id: null,
      renamed: {},
    }
    const remove = vi.spyOn(api, 'deleteRun').mockResolvedValue(answer)
    vi.spyOn(api, 'listRuns').mockResolvedValue({ runs: [scriptRun] })
    useRunStore.getState().replaceRuns([{ ...base, run_id: 'r1' }, scriptRun])
    render(<RunsPanel projectId="demo" />)
    const live = screen.getByRole('button', { name: 'Delete run s1' }) as HTMLButtonElement
    expect(live.disabled).toBe(true)
    expect(live.title).toBe('Cancel the run before you delete it.')
    // Resume stays on agent runs: the script run of the row has none.
    const finished = screen.getByRole('button', { name: 'Delete run r1' }) as HTMLButtonElement
    expect(finished.disabled).toBe(false)
    fireEvent.click(finished)
    expect(remove).toHaveBeenCalledWith('demo', 'a', 'r1')
    await waitFor(() => expect(Object.keys(useRunStore.getState().runs)).toEqual(['s1']))
  })
})
