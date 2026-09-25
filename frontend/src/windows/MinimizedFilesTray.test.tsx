import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useWindowStore } from '../store/windowStore'
import { MinimizedFilesTray } from './MinimizedFilesTray'
import { openArea } from './placement'

function openAndMinimize(path: string, dirty = false) {
  useWindowStore.getState().open(path, openArea())
  useWindowStore.getState().minimize(path)
  if (dirty) useWindowStore.getState().setDirty(path, true)
}

beforeEach(() => {
  useWindowStore.getState().reset()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('MinimizedFilesTray', () => {
  it('renders nothing when no window is minimized', () => {
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    const { container } = render(<MinimizedFilesTray />)
    expect(container.firstChild).toBeNull()
  })

  it('renders one box per minimized window, named for the file, with the group labelled', () => {
    openAndMinimize('agents/a/soul.md')
    openAndMinimize('agents/a/stages/10-extract/rules.md')
    useWindowStore.getState().open('scripts/keep-open.py', openArea()) // not minimized — no box

    render(<MinimizedFilesTray />)

    expect(screen.getByRole('list', { name: 'Minimized files' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Restore soul.md' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Restore rules.md' })).toBeTruthy()
    expect(screen.queryByText('keep-open.py')).toBeNull()
  })

  it('shows the full path as the title tooltip and the extension as a hint', () => {
    openAndMinimize('agents/a/soul.md')
    render(<MinimizedFilesTray />)

    const box = screen.getByRole('button', { name: 'Restore soul.md' })
    expect(box.title).toBe('agents/a/soul.md')
    expect(box.textContent).toContain('MD')
  })

  it('clicking a box restores its window', () => {
    openAndMinimize('agents/a/soul.md')
    render(<MinimizedFilesTray />)

    fireEvent.click(screen.getByRole('button', { name: 'Restore soul.md' }))

    expect(useWindowStore.getState().windows['agents/a/soul.md'].minimized).toBe(false)
  })

  it('shows a dirty dot only for a window with unsaved edits', () => {
    openAndMinimize('agents/a/soul.md', true)
    openAndMinimize('agents/a/stages/10-extract/rules.md', false)
    render(<MinimizedFilesTray />)

    const dirtyBox = screen.getByRole('button', { name: 'Restore soul.md' })
    const cleanBox = screen.getByRole('button', { name: 'Restore rules.md' })
    expect(dirtyBox.querySelector('.minimized-file-dirty')).toBeTruthy()
    expect(cleanBox.querySelector('.minimized-file-dirty')).toBeNull()
  })

  it('closes a clean window with no confirmation', () => {
    openAndMinimize('agents/a/soul.md', false)
    render(<MinimizedFilesTray />)

    fireEvent.click(screen.getByRole('button', { name: 'Close soul.md' }))

    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeUndefined()
  })

  it('asks before closing a dirty window, and keeps it open on Cancel', () => {
    openAndMinimize('agents/a/soul.md', true)
    render(<MinimizedFilesTray />)
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false)

    fireEvent.click(screen.getByRole('button', { name: 'Close soul.md' }))

    expect(confirmSpy).toHaveBeenCalledWith('Discard unsaved changes?')
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeDefined()
  })

  it('closes a dirty window once the confirmation is accepted', () => {
    openAndMinimize('agents/a/soul.md', true)
    render(<MinimizedFilesTray />)
    vi.spyOn(window, 'confirm').mockReturnValue(true)

    fireEvent.click(screen.getByRole('button', { name: 'Close soul.md' }))

    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeUndefined()
  })

  it('collapses past six boxes behind a "+N" box that expands and collapses again', () => {
    for (let i = 0; i < 8; i++) openAndMinimize(`files/f${i}.md`)
    render(<MinimizedFilesTray />)

    expect(screen.getAllByRole('button', { name: /^Restore f\d\.md$/ })).toHaveLength(6)
    const more = screen.getByRole('button', { name: 'Show 2 more minimized files' })

    fireEvent.click(more)
    expect(screen.getAllByRole('button', { name: /^Restore f\d\.md$/ })).toHaveLength(8)

    fireEvent.click(screen.getByRole('button', { name: 'Show fewer minimized files' }))
    expect(screen.getAllByRole('button', { name: /^Restore f\d\.md$/ })).toHaveLength(6)
  })
})
