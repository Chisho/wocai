import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { MutationResponse, ProjectSummary } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { FileImport } from './FileImport'
import { INDEX_TRUNCATED_NOTE } from './useScopeIndex'

const summary = (id: string): ProjectSummary => ({
  id,
  changed_at: null,
  status: {
    kind: 'idle',
    run_kind: null,
    agent: null,
    stage: null,
    stage_index: null,
    stage_count: null,
    started_at: null,
    ended_at: null,
    assistant_working: false,
  },
})

const mutation: MutationResponse = {
  project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_declared: [] },
  edge_id: null,
  node_id: null,
  renamed: {},
}

beforeEach(() => {
  useCanvasStore.getState().reset()
  useToastStore.getState().reset()
  vi.spyOn(api, 'listProjects').mockResolvedValue({ projects: [summary('demo'), summary('other')] })
  vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => ({
    root,
    truncated: false,
    paths:
      root === 'files'
        ? ['files/a.csv']
        : ['agents/x/soul.md', 'agents/x/runs/r1/run.json', 'agents/x/runs/r1/out.md', 'agents/x/workspace/t.py'],
  }))
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FileImport', () => {
  it('lists only the other projects, and only the files that can be imported', async () => {
    render(<FileImport projectId="demo" folder="files" onClose={() => {}} />)
    fireEvent.click(await screen.findByRole('button', { name: 'other' }))
    expect(screen.queryByRole('button', { name: 'demo' })).toBeNull()
    expect(await screen.findByRole('checkbox', { name: /a\.csv/ })).toBeTruthy()
    expect(screen.getByRole('checkbox', { name: /out\.md/ })).toBeTruthy()
    expect(screen.getByRole('checkbox', { name: /t\.py/ })).toBeTruthy()
    expect(screen.queryByRole('checkbox', { name: /soul\.md/ })).toBeNull()
    expect(screen.queryByRole('checkbox', { name: /run\.json/ })).toBeNull()
  })

  it('imports the checked files into the chosen folder, in one call', async () => {
    const spy = vi.spyOn(api, 'importFromProject').mockResolvedValue(mutation)
    const onClose = vi.fn()
    render(<FileImport projectId="demo" folder="files" onClose={onClose} />)
    fireEvent.click(await screen.findByRole('button', { name: 'other' }))
    fireEvent.click(await screen.findByRole('checkbox', { name: /a\.csv/ }))
    fireEvent.click(screen.getByRole('checkbox', { name: /out\.md/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Import 2 files' }))
    expect(spy).toHaveBeenCalledWith('demo', {
      source: 'other',
      paths: ['files/a.csv', 'agents/x/runs/r1/out.md'],
      into: 'files',
    })
    await waitFor(() => expect(onClose).toHaveBeenCalled())
  })

  it('takes the current folder as the target when it can take an import', async () => {
    render(<FileImport projectId="demo" folder="agents/a/workspace" onClose={() => {}} />)
    expect((screen.getByLabelText('Into') as HTMLSelectElement).value).toBe('agents/a/workspace')
    render(<FileImport projectId="demo" folder="agents/a/runs/r1" onClose={() => {}} />)
    expect((screen.getAllByLabelText('Into')[1] as HTMLSelectElement).value).toBe('files')
  })

  it('says so when the index is cut at 5,000 paths', async () => {
    vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => ({
      root,
      truncated: root === 'agents',
      paths: root === 'files' ? ['files/a.csv'] : ['agents/x/workspace/t.py'],
    }))
    render(<FileImport projectId="demo" folder="files" onClose={() => {}} />)
    fireEvent.click(await screen.findByRole('button', { name: 'other' }))
    expect(await screen.findByText(INDEX_TRUNCATED_NOTE)).toBeTruthy()
  })

  it('shows the error, not an empty list, when an index read fails', async () => {
    vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => {
      if (root === 'agents') throw new ApiError(500, 'internal', 'The server failed.')
      return { root, truncated: false, paths: ['files/a.csv'] }
    })
    render(<FileImport projectId="demo" folder="files" onClose={() => {}} />)
    fireEvent.click(await screen.findByRole('button', { name: 'other' }))
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.queryByText('No file to import.')).toBeNull()
    expect(screen.queryByRole('checkbox', { name: /a\.csv/ })).toBeNull()
    expect(useToastStore.getState().toasts[0]?.message).toBe('The server failed.')
  })

  it('takes a root that does not exist (404) as a root with no file', async () => {
    vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => {
      if (root === 'agents') throw new ApiError(404, 'not_found', 'agents/ is not a folder in this project')
      return { root, truncated: false, paths: ['files/a.csv'] }
    })
    render(<FileImport projectId="demo" folder="files" onClose={() => {}} />)
    fireEvent.click(await screen.findByRole('button', { name: 'other' }))
    expect(await screen.findByRole('checkbox', { name: /a\.csv/ })).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })
})
