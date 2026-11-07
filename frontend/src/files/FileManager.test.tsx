import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { ListingEntry, MutationResponse } from '../api/types'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { FileManager } from './FileManager'
import { useFilesStore } from './filesStore'
import { FILE_DRAG_TYPE } from './transfer'
import { LISTING_TRUNCATED_NOTE } from './useFolderListing'
import { INDEX_TRUNCATED_NOTE } from './useScopeIndex'

const entry = (path: string, kind: 'file' | 'dir' = 'file'): ListingEntry => ({
  name: path.slice(path.lastIndexOf('/') + 1),
  path,
  kind,
  size: kind === 'file' ? 2048 : null,
  modified_at: '2026-10-01T10:00:00Z',
  items: kind === 'dir' ? 1 : null,
})

const listings: Record<string, ListingEntry[]> = {
  files: [entry('files/data.csv'), entry('files/placed.txt'), entry('files/notes', 'dir')],
  'files/notes': [entry('files/notes/deep.md')],
  agents: [entry('agents/a', 'dir')],
  'agents/a': [entry('agents/a/runs', 'dir')],
  'agents/a/runs': [entry('agents/a/runs/r1', 'dir')],
  'agents/a/runs/r1': [entry('agents/a/runs/r1/report.md'), entry('agents/a/runs/r1/scratch.py')],
}

const mutation = (renamed: Record<string, string> = {}): MutationResponse => ({
  project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, agents_not_on_canvas: [], agents_not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 },
  edge_id: null,
  node_id: null,
  renamed,
})

const tile = (name: string) => screen.getByText(name, { selector: '.wc-asset-name, .wc-name' }).closest('[role="option"]') as HTMLElement

beforeEach(() => {
  vi.spyOn(api, 'listFolder').mockImplementation(async (_p, path) => {
    const entries = listings[path]
    if (!entries) throw new ApiError(404, 'not_found', `${path} does not exist`)
    return { path, entries, hidden: 0, truncated: false }
  })
  vi.spyOn(api, 'readRange').mockResolvedValue({ path: 'x', offset: 0, end: 4, size: 4, text: 'a,b\n' })
  useCanvasStore.getState().reset()
  useCanvasStore.setState({
    projectId: 'demo',
    notOnCanvas: ['files/data.csv', 'files/notes/deep.md'],
    notDeclared: ['agents/a/runs/r1/scratch.py'],
  })
  useFilesStore.getState().reset()
  useToastStore.getState().reset()
  useAppStore.setState({ runtime: null })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FileManager', () => {
  it('shows the two scopes and opens on files/', async () => {
    render(<FileManager projectId="demo" />)
    expect(await screen.findByText('data.csv')).toBeTruthy()
    expect(screen.getByText('Inputs')).toBeTruthy()
    expect(screen.getByText('Workflow')).toBeTruthy()
    expect(api.listFolder).toHaveBeenCalledWith('demo', 'files')
  })

  it('gives each tile a test id from its path (F20)', async () => {
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    expect(screen.getByTestId('file-tile-files/data.csv')).toBe(tile('data.csv'))
  })

  it('marks a file under files/ that no node shows: Not on canvas', async () => {
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    expect(within(tile('data.csv')).getByTitle('Not on canvas')).toBeTruthy()
    expect(within(tile('placed.txt')).queryByTitle('Not on canvas')).toBeNull()
  })

  it('marks an agent folder with no node in the listing of agents: Not on canvas', async () => {
    listings.agents = [entry('agents/a', 'dir'), entry('agents/stray', 'dir')]
    useFilesStore.setState({ folder: 'agents' })
    useCanvasStore.setState({ agentsNotOnCanvas: ['stray'] })
    render(<FileManager projectId="demo" />)

    const stray = await screen.findByTestId('file-tile-agents/stray')
    expect(within(stray).getByRole('img', { name: 'Not on canvas' })).toBeTruthy()
    expect(within(screen.getByTestId('file-tile-agents/a')).queryByTitle('Not on canvas')).toBeNull()
    // It is a mark on the folder, not a file of the "marked" list.
    fireEvent.click(screen.getByRole('radio', { name: 'Not declared' }))
    expect(screen.queryByTestId('file-tile-agents/stray')).toBeNull()
    listings.agents = [entry('agents/a', 'dir')]
  })

  it('the filter "Not on canvas" lists only those files, from every folder of the scope', async () => {
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    fireEvent.click(screen.getByRole('radio', { name: 'Not on canvas' }))
    expect(screen.getByText('data.csv')).toBeTruthy()
    expect(screen.getByText('deep.md')).toBeTruthy()
    expect(screen.queryByText('placed.txt')).toBeNull()
  })

  it('sets the filter back to "All" when the scope changes', async () => {
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    fireEvent.click(screen.getByRole('radio', { name: 'Not on canvas' }))
    expect(screen.getByRole('radio', { name: 'Not on canvas' }).getAttribute('aria-checked')).toBe('true')
    act(() => useFilesStore.getState().openFolder('agents'))
    expect(await screen.findByTestId('file-tile-agents/a')).toBeTruthy()
    expect(screen.getByRole('radio', { name: 'All' }).getAttribute('aria-checked')).toBe('true')
    expect(screen.getByRole('radio', { name: 'Not declared' }).getAttribute('aria-checked')).toBe('false')
  })

  it('search stays inside the scope', async () => {
    const indexSpy = vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => ({
      root,
      truncated: false,
      paths: root === 'files' ? ['files/data.csv', 'files/notes/report.md'] : ['agents/a/report.md'],
    }))
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search Inputs' }), { target: { value: 'report' } })
    expect(await screen.findByText('report.md')).toBeTruthy()
    expect(screen.getAllByText('report.md')).toHaveLength(1)
    expect(indexSpy).toHaveBeenCalledWith('demo', 'files')
    expect(indexSpy).not.toHaveBeenCalledWith('demo', 'agents')
  })

  it('shows the error, not "No file matches.", when the index read fails', async () => {
    vi.spyOn(api, 'fileIndex').mockRejectedValue(new ApiError(500, 'internal', 'The server failed.'))
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search Inputs' }), { target: { value: 'report' } })
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.queryByText('No file matches.')).toBeNull()
    expect(useToastStore.getState().toasts[0]?.message).toBe('The server failed.')
  })

  it('says so when the search index is cut at 5,000 paths', async () => {
    vi.spyOn(api, 'fileIndex').mockResolvedValue({ root: 'files', truncated: true, paths: ['files/notes/report.md'] })
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search Inputs' }), { target: { value: 'report' } })
    expect(await screen.findByText(INDEX_TRUNCATED_NOTE)).toBeTruthy()
  })

  it('says so when the folder listing is cut at 5,000 entries', async () => {
    vi.spyOn(api, 'listFolder').mockResolvedValue({ path: 'files', entries: listings.files, hidden: 0, truncated: true })
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    expect(await screen.findByText(LISTING_TRUNCATED_NOTE)).toBeTruthy()
  })

  it('shows no cut note when the folder listing is whole', async () => {
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    expect(screen.queryByText(LISTING_TRUNCATED_NOTE)).toBeNull()
  })

  describe('names the app cannot use (SPEC §12)', () => {
    const ONE = '1 name hidden: the app cannot use it; rename it in VS Code'
    const TWO = '2 names hidden: the app cannot use them; rename them in VS Code'
    const listWith = (hidden: number) =>
      vi.spyOn(api, 'listFolder').mockResolvedValue({ path: 'files', entries: listings.files, hidden, truncated: false })

    it('shows no note when the folder hides no name', async () => {
      render(<FileManager projectId="demo" />)
      await screen.findByText('data.csv')
      expect(screen.queryByTestId('files-hidden-note')).toBeNull()
    })

    it('says one name of the folder is hidden', async () => {
      listWith(1)
      render(<FileManager projectId="demo" />)
      await screen.findByText('data.csv')
      expect((await screen.findByTestId('files-hidden-note')).textContent).toBe(ONE)
    })

    it('says two names of the folder are hidden', async () => {
      listWith(2)
      render(<FileManager projectId="demo" />)
      await screen.findByText('data.csv')
      expect((await screen.findByTestId('files-hidden-note')).textContent).toBe(TWO)
    })

    it('the "Not on canvas" list gives its own count, not the count of the folder', async () => {
      listWith(2)
      render(<FileManager projectId="demo" />)
      await screen.findByText('data.csv')
      await screen.findByTestId('files-hidden-note')
      fireEvent.click(screen.getByRole('radio', { name: 'Not on canvas' }))
      expect(screen.queryByTestId('files-hidden-note')).toBeNull()
      act(() => useCanvasStore.setState({ notOnCanvasHidden: 1 }))
      expect(screen.getByTestId('files-hidden-note').textContent).toBe(ONE)
      act(() => useCanvasStore.setState({ notOnCanvasHidden: 2 }))
      expect(screen.getByTestId('files-hidden-note').textContent).toBe(TWO)
    })

    it('the "Not declared" list adds the agent folders with a name the app cannot use', async () => {
      useFilesStore.setState({ folder: 'agents' })
      useCanvasStore.setState({ agentsNotOnCanvasHidden: 1 })
      render(<FileManager projectId="demo" />)
      await screen.findByTestId('file-tile-agents/a')
      fireEvent.click(screen.getByRole('radio', { name: 'Not declared' }))
      expect(screen.getByTestId('files-hidden-note').textContent).toBe(ONE)
      act(() => useCanvasStore.setState({ notDeclaredHidden: 1 }))
      expect(screen.getByTestId('files-hidden-note').textContent).toBe(TWO)
    })

    it('the "Not on canvas" list of the Inputs scope does not count them', async () => {
      useCanvasStore.setState({ agentsNotOnCanvasHidden: 1 })
      render(<FileManager projectId="demo" />)
      await screen.findByText('data.csv')
      fireEvent.click(screen.getByRole('radio', { name: 'Not on canvas' }))
      expect(screen.queryByTestId('files-hidden-note')).toBeNull()
    })

    it('the "Not declared" list gives its own count', async () => {
      useFilesStore.setState({ folder: 'agents' })
      useCanvasStore.setState({ notOnCanvasHidden: 2 })
      render(<FileManager projectId="demo" />)
      await screen.findByTestId('file-tile-agents/a')
      fireEvent.click(screen.getByRole('radio', { name: 'Not declared' }))
      expect(screen.queryByTestId('files-hidden-note')).toBeNull()
      act(() => useCanvasStore.setState({ notDeclaredHidden: 1 }))
      expect(screen.getByTestId('files-hidden-note').textContent).toBe(ONE)
      act(() => useCanvasStore.setState({ notDeclaredHidden: 2 }))
      expect(screen.getByTestId('files-hidden-note').textContent).toBe(TWO)
    })
  })

  it('a run folder is a record: Import, Rename and Delete are disabled; a file nothing declared is marked', async () => {
    useFilesStore.setState({ folder: 'agents/a/runs/r1' })
    render(<FileManager projectId="demo" />)
    await screen.findByText('report.md')
    expect(screen.getByRole('button', { name: 'Import' }).getAttribute('aria-disabled')).toBe('true')
    expect(within(tile('scratch.py')).getByTitle('Not declared')).toBeTruthy()
    fireEvent.contextMenu(tile('report.md'))
    const menu = screen.getByRole('menu')
    expect(within(menu).getByRole('menuitem', { name: 'Rename…' }).getAttribute('aria-disabled')).toBe('true')
    expect(within(menu).getByRole('menuitem', { name: 'Delete' }).getAttribute('aria-disabled')).toBe('true')
  })

  it('a tile drags its project-relative path', async () => {
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    const setData = vi.fn()
    fireEvent.dragStart(tile('data.csv'), { dataTransfer: { setData, effectAllowed: '' } })
    expect(setData).toHaveBeenCalledWith(FILE_DRAG_TYPE, 'files/data.csv')
  })

  it('files from this computer go into the current folder, and the toast names a renamed file', async () => {
    const importSpy = vi.spyOn(api, 'importFiles').mockResolvedValue(mutation({ 'files/data (2).csv': 'files/data.csv' }))
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    const file = new File(['x'], 'data.csv')
    fireEvent.change(screen.getByLabelText('Import files from this computer'), { target: { files: [file] } })
    await waitFor(() => expect(importSpy).toHaveBeenCalledWith('demo', [{ file, path: 'data.csv' }], { into: 'files' }))
    await waitFor(() =>
      expect(useToastStore.getState().toasts[0]?.message).toBe(
        'Imported 1 file into files/. Renamed: files/data.csv → files/data (2).csv.',
      ),
    )
  })

  it('goes up to the nearest folder when its folder is deleted', async () => {
    useFilesStore.setState({ folder: 'agents/a/runs/gone' })
    render(<FileManager projectId="demo" />)
    await waitFor(() => expect(useFilesStore.getState().folder).toBe('agents/a/runs'))
    expect(await screen.findByRole('option', { name: /r1/ })).toBeTruthy()
  })

  it('puts the focus back on the Import button when the import sheet closes', async () => {
    vi.spyOn(api, 'listProjects').mockResolvedValue({ projects: [] })
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    const importButton = screen.getByRole('button', { name: 'Import' })
    fireEvent.click(importButton)
    fireEvent.click(screen.getByRole('menuitem', { name: 'From another project…' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.activeElement).toBe(importButton)
  })

  describe('after a delete', () => {
    const remove = async (name: string) => {
      vi.spyOn(window, 'confirm').mockReturnValue(true)
      vi.spyOn(api, 'deleteFile').mockImplementation(async (_p, path) => {
        listings.files = listings.files.filter((candidate) => candidate.path !== path)
        useCanvasStore.getState().applyEvent({ type: 'file.changed', seq: 1, payload: { path }, author: { kind: 'user', id: 'local' } })
        return mutation()
      })
      fireEvent.contextMenu(tile(name))
      fireEvent.click(within(screen.getByRole('menu')).getByRole('menuitem', { name: 'Delete' }))
    }

    afterEach(() => {
      listings.files = [entry('files/data.csv'), entry('files/placed.txt'), entry('files/notes', 'dir')]
    })

    it('the focus goes to the next tile', async () => {
      render(<FileManager projectId="demo" />)
      await screen.findByText('placed.txt')
      await remove('placed.txt')
      await waitFor(() => expect(screen.queryByTestId('file-tile-files/placed.txt')).toBeNull())
      await waitFor(() => expect(document.activeElement).toBe(tile('notes')))
    })

    it('the focus goes to the previous tile when the last one is gone', async () => {
      listings.files = [entry('files/data.csv'), entry('files/placed.txt'), entry('files/last.txt')]
      render(<FileManager projectId="demo" />)
      await screen.findByText('last.txt')
      await remove('last.txt')
      await waitFor(() => expect(screen.queryByText('last.txt')).toBeNull())
      await waitFor(() => expect(document.activeElement).toBe(tile('placed.txt')))
    })

    it('the focus stays where the user moved it after the delete began', async () => {
      const outside = document.body.appendChild(document.createElement('button'))
      render(<FileManager projectId="demo" />)
      await screen.findByText('placed.txt')
      await remove('placed.txt')
      outside.focus()
      await waitFor(() => expect(screen.queryByTestId('file-tile-files/placed.txt')).toBeNull())
      expect(document.activeElement).toBe(outside)
      outside.remove()
    })

    it('the focus goes to the empty folder note when no tile is left', async () => {
      listings.files = [entry('files/data.csv')]
      render(<FileManager projectId="demo" />)
      await screen.findByText('data.csv')
      await remove('data.csv')
      const note = await screen.findByText('This folder is empty.')
      await waitFor(() => expect(document.activeElement).toBe(note))
    })
  })

  describe('the folder tree', () => {
    const readsOf = (path: string) => vi.mocked(api.listFolder).mock.calls.filter((call) => call[1] === path).length
    afterEach(() => {
      listings.agents = [entry('agents/a', 'dir')]
    })

    const treeButton = (title: string) => within(screen.getByRole('navigation', { name: 'Folders' })).queryByTitle(title)

    it('reads the current folder once for the tiles and the tree', async () => {
      render(<FileManager projectId="demo" />)
      await screen.findByText('data.csv')
      await waitFor(() => expect(treeButton('files/notes')).not.toBeNull())
      expect(readsOf('files')).toBe(1)
    })

    it('lists a new agent in an open node after a file event for its file, not a folder event', async () => {
      render(<FileManager projectId="demo" />)
      await screen.findByText('data.csv')
      await waitFor(() => expect(treeButton('agents/a')).not.toBeNull())
      expect(treeButton('agents/new')).toBeNull()
      listings.agents = [entry('agents/a', 'dir'), entry('agents/new', 'dir')]
      act(() =>
        useCanvasStore.getState().applyEvent({ type: 'file.changed', seq: 1, payload: { path: 'agents/new/soul.md' }, author: { kind: 'user', id: 'local' } }),
      )
      await waitFor(() => expect(treeButton('agents/new')).not.toBeNull())
    })

    it('Close on an ancestor of the current folder closes it, until the folder changes', async () => {
      useFilesStore.setState({ folder: 'files/notes' })
      render(<FileManager projectId="demo" />)
      await waitFor(() => expect(treeButton('files/notes')).not.toBeNull())
      fireEvent.click(screen.getByRole('button', { name: 'Close the folder files' }))
      expect(treeButton('files/notes')).toBeNull()
      // A change of the folder opens the way to it again.
      act(() => useFilesStore.getState().openFolder('files'))
      act(() => useFilesStore.getState().openFolder('files/notes'))
      await waitFor(() => expect(treeButton('files/notes')).not.toBeNull())
    })
  })

  it('names the view buttons for a screen reader', async () => {
    render(<FileManager projectId="demo" />)
    await screen.findByText('data.csv')
    expect(screen.getByRole('radio', { name: 'Grid' }).getAttribute('aria-label')).toBe('Grid')
    fireEvent.click(screen.getByRole('radio', { name: 'List' }))
    expect(useFilesStore.getState().view).toBe('list')
  })
})
