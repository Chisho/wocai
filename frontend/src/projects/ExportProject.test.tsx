import { Activity, StrictMode } from 'react'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest'

import { api, ApiError } from '../api/client'
import type { ProjectExportView } from '../api/types'
import { ExportProjectButton } from './ExportProject'

const view: ProjectExportView = {
  token: 'abc123',
  file_name: 'demo.zip',
  expires_at: '2026-10-18T10:10:00Z',
  zip_bytes: 2048,
  content_bytes: 5 * 1024 * 1024,
  files: 12,
  left_out: 2,
  importable: true,
  warnings: ['A file holds a URL with a user name.'],
}

let discard: MockInstance<typeof api.discardExport>

beforeEach(() => {
  discard = vi.spyOn(api, 'discardExport').mockResolvedValue(undefined)
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const open = () => fireEvent.click(screen.getByRole('button', { name: 'Export project' }))

describe('ExportProjectButton', () => {
  it('names the project in a row and the action in the toolbar', () => {
    render(<ExportProjectButton projectId="demo" variant="row" />)
    expect(screen.getByRole('button', { name: 'Export demo' })).toBeTruthy()
    cleanup()
    render(<ExportProjectButton projectId="demo" variant="toolbar" />)
    expect(screen.getByRole('button', { name: 'Export project' })).toBeTruthy()
  })

  it('shows the size, the left-out names and a warning before the download', async () => {
    let answer: (value: ProjectExportView) => void = () => {}
    const post = vi.spyOn(api, 'exportProject').mockImplementation(() => new Promise((resolve) => (answer = resolve)))
    render(<ExportProjectButton projectId="demo" variant="toolbar" />)
    open()
    const dialog = screen.getByRole('dialog', { name: 'Export demo' })
    expect(post).toHaveBeenCalledWith('demo')
    expect(dialog.textContent).toContain('Preparing the export…')
    expect(screen.queryByRole('link', { name: 'Download' })).toBeNull()

    answer(view)
    expect(await screen.findByText('Size: 2.0 KB (12 files, 5.0 MB before compression)')).toBeTruthy()
    expect(screen.getByText(/^2 names are left out: names that start with a dot/)).toBeTruthy()
    expect(screen.getByText('A file holds a URL with a user name.')).toBeTruthy()
    expect(screen.queryByText('Preparing the export…')).toBeNull()
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('link', { name: 'Download' })))
  })

  it('shows a refusal inline and offers no Download', async () => {
    vi.spyOn(api, 'exportProject').mockRejectedValue(
      new ApiError(409, 'export_refused', 'The export is refused: files/notes.md holds a configured API key.', 'line 3'),
    )
    render(<ExportProjectButton projectId="demo" variant="toolbar" />)
    open()
    expect(await screen.findByText('The export is refused: files/notes.md holds a configured API key.')).toBeTruthy()
    expect(screen.getByText('line 3')).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Download' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Cancel' })).toBeNull()
    expect(discard).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(discard).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Export project' }))
  })

  it('shows a size refusal inline with no second line and offers no Download', async () => {
    const message = 'This project is larger than 1 GiB, the limit for an export. Remove files, then export.'
    vi.spyOn(api, 'exportProject').mockRejectedValue(new ApiError(409, 'export_refused', message))
    render(<ExportProjectButton projectId="demo" variant="toolbar" />)
    open()
    const dialog = await screen.findByRole('dialog', { name: 'Export demo' })
    expect(await screen.findByText(message)).toBeTruthy()
    expect(dialog.querySelectorAll('p').length).toBe(1)
    expect(screen.queryByRole('link', { name: 'Download' })).toBeNull()
    expect(discard).not.toHaveBeenCalled()
  })

  it('shows a busy message of the server without a second line', async () => {
    vi.spyOn(api, 'exportProject').mockRejectedValue(new ApiError(409, 'run_in_progress', 'A run is in progress. Wait for it.'))
    render(<ExportProjectButton projectId="demo" variant="toolbar" />)
    open()
    expect(await screen.findByText('A run is in progress. Wait for it.')).toBeTruthy()
  })

  it('downloads from the token URL with the project file name', async () => {
    vi.spyOn(api, 'exportProject').mockResolvedValue(view)
    render(<ExportProjectButton projectId="demo" variant="toolbar" />)
    open()
    const link = await screen.findByRole('link', { name: 'Download' })
    expect(link.getAttribute('href')).toBe('/api/exports/abc123')
    expect(link.getAttribute('download')).toBe('demo.zip')
    // jsdom cannot navigate; the click must not give the slot back.
    link.addEventListener('click', (event) => event.preventDefault())
    fireEvent.click(link)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(discard).not.toHaveBeenCalled()
  })

  it('Cancel and Escape give the slot back', async () => {
    vi.spyOn(api, 'exportProject').mockResolvedValue(view)
    render(<ExportProjectButton projectId="demo" variant="toolbar" />)
    open()
    await screen.findByRole('link', { name: 'Download' })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(discard).toHaveBeenCalledTimes(1)
    expect(discard).toHaveBeenCalledWith('abc123')
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Export project' }))

    open()
    const dialog = await screen.findByRole('dialog')
    await screen.findByRole('link', { name: 'Download' })
    fireEvent.keyDown(dialog, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(discard).toHaveBeenCalledTimes(2)
  })

  it('gives the slot back once when the button unmounts with a held token', async () => {
    vi.spyOn(api, 'exportProject').mockResolvedValue(view)
    const { unmount } = render(<ExportProjectButton projectId="demo" variant="toolbar" />)
    open()
    await screen.findByRole('link', { name: 'Download' })
    unmount()
    expect(discard).toHaveBeenCalledTimes(1)
    expect(discard).toHaveBeenCalledWith('abc123')
  })

  it('does not close a dialog after the button unmounts from a Download click', async () => {
    vi.spyOn(api, 'exportProject').mockResolvedValue(view)
    const onOpenChange = vi.fn()
    const { unmount } = render(<ExportProjectButton projectId="demo" variant="toolbar" onOpenChange={onOpenChange} />)
    open()
    const link = await screen.findByRole('link', { name: 'Download' })
    link.addEventListener('click', (event) => event.preventDefault())
    fireEvent.click(link)
    unmount()
    onOpenChange.mockClear()
    await new Promise((resolve) => setTimeout(resolve, 10))
    expect(onOpenChange).not.toHaveBeenCalled()
    expect(discard).not.toHaveBeenCalled()
  })

  it('tells the parent when the dialog opens and closes', async () => {
    vi.spyOn(api, 'exportProject').mockResolvedValue(view)
    const onOpenChange = vi.fn()
    render(<ExportProjectButton projectId="demo" variant="toolbar" onOpenChange={onOpenChange} />)
    open()
    await screen.findByRole('link', { name: 'Download' })
    expect(onOpenChange).toHaveBeenLastCalledWith(true)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onOpenChange).toHaveBeenLastCalledWith(false)
  })

  it('gives the slot back when the user closes while the export is prepared', async () => {
    let answer: (value: ProjectExportView) => void = () => {}
    vi.spyOn(api, 'exportProject').mockImplementation(() => new Promise((resolve) => (answer = resolve)))
    render(<ExportProjectButton projectId="demo" variant="toolbar" />)
    open()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(discard).not.toHaveBeenCalled()
    answer(view)
    await waitFor(() => expect(discard).toHaveBeenCalledWith('abc123'))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  describe('under StrictMode', () => {
    it('works: one answer, the slot given back once on Cancel, the parent told true and not false while the dialog is open', async () => {
      vi.spyOn(api, 'exportProject').mockResolvedValue(view)
      const onOpenChange = vi.fn()
      render(
        <StrictMode>
          <ExportProjectButton projectId="demo" variant="toolbar" onOpenChange={onOpenChange} />
        </StrictMode>,
      )
      open()
      await screen.findByText(/^Size:/)
      expect(onOpenChange).toHaveBeenCalledWith(true)
      expect(onOpenChange).toHaveBeenLastCalledWith(true)
      fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
      expect(discard).toHaveBeenCalledTimes(1)
      expect(discard).toHaveBeenCalledWith('abc123')
      expect(onOpenChange).toHaveBeenLastCalledWith(false)
    })

    // A late cleanup and setup on the same instance (what StrictMode does to a new button when its
    // passive effects are late) fall here between the click and the answer. An Activity boundary
    // that is hidden and shown again makes the same pair.
    it('lives through a late cleanup between the click and the answer', async () => {
      let answer: (value: ProjectExportView) => void = () => {}
      vi.spyOn(api, 'exportProject').mockImplementation(() => new Promise((resolve) => (answer = resolve)))
      const onOpenChange = vi.fn()
      const tree = (mode: 'visible' | 'hidden') => (
        <Activity mode={mode}>
          <ExportProjectButton projectId="demo" variant="toolbar" onOpenChange={onOpenChange} />
        </Activity>
      )
      const { rerender } = render(tree('visible'))
      open()
      expect(screen.getByRole('dialog', { name: 'Export demo' })).toBeTruthy()
      rerender(tree('hidden'))
      rerender(tree('visible'))
      // The parent was told false by the cleanup and true again by the setup.
      expect(onOpenChange).toHaveBeenLastCalledWith(true)

      await act(async () => answer(view))
      expect(discard).not.toHaveBeenCalled()
      expect(await screen.findByText(/^Size:/)).toBeTruthy()
      expect(onOpenChange).toHaveBeenLastCalledWith(true)
    })

    it('still closes a Download dialog after a late cleanup in the window of the click', async () => {
      vi.spyOn(api, 'exportProject').mockResolvedValue(view)
      const tree = (mode: 'visible' | 'hidden') => (
        <Activity mode={mode}>
          <ExportProjectButton projectId="demo" variant="toolbar" />
        </Activity>
      )
      const { rerender } = render(tree('visible'))
      open()
      const link = await screen.findByRole('link', { name: 'Download' })
      link.addEventListener('click', (event) => event.preventDefault())
      fireEvent.click(link)
      rerender(tree('hidden'))
      rerender(tree('visible'))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      expect(discard).not.toHaveBeenCalled()
    })
  })
})
