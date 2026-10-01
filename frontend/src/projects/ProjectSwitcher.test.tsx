import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ProjectStatus, ProjectSummary } from '../api/types'
import { useProjectsStore } from '../store/projectsStore'
import { useUserStore } from '../store/userStore'
import { ProjectSwitcher } from './ProjectSwitcher'

const idle: ProjectStatus = {
  kind: 'idle', run_kind: null, agent: null, stage: null, stage_index: null, stage_count: null,
  started_at: null, ended_at: null, assistant_working: false,
}
const summary = (id: string, status: ProjectStatus = idle): ProjectSummary => ({ id, changed_at: null, status })

function setPins(pins: string[]) {
  useUserStore.setState({
    settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model: null, pins },
  })
}

function renderSwitcher(shortcut = true) {
  const onOpen = vi.fn()
  const onAllProjects = vi.fn()
  render(<ProjectSwitcher projectId="alpha" shortcut={shortcut} onOpen={onOpen} onAllProjects={onAllProjects} />)
  return { onOpen, onAllProjects, button: screen.getByTestId('project-switcher-button') }
}

beforeEach(() => {
  const running: ProjectStatus = {
    ...idle,
    kind: 'running',
    run_kind: 'agent',
    stage: '20-extract',
    stage_index: 2,
    stage_count: 3,
    started_at: new Date(Date.now() - 61_000).toISOString(),
  }
  useProjectsStore.setState({ projects: [summary('alpha', running), summary('beta')], loaded: true })
  setPins(['alpha', 'beta'])
})

afterEach(() => cleanup())

describe('ProjectSwitcher', () => {
  it('shows the time of the moment it opens, not of the moment it mounted', () => {
    vi.useFakeTimers()
    try {
      vi.setSystemTime(new Date(2026, 9, 1, 12, 0, 0))
      const running: ProjectStatus = { ...idle, kind: 'running', run_kind: 'agent', stage: '20-extract', stage_index: 2, stage_count: 3, started_at: new Date(2026, 9, 1, 12, 0, 0).toISOString() }
      useProjectsStore.setState({ projects: [summary('alpha', running), summary('beta')], loaded: true })
      const { button } = renderSwitcher()
      act(() => {
        vi.advanceTimersByTime(10 * 60_000)
      })
      fireEvent.click(button)
      expect(screen.getByRole('menuitem', { name: /alpha/ }).textContent).toContain('Running · stage 20 (2 of 3) · 10 min')
    } finally {
      vi.useRealTimers()
    }
  })

  it('lists the pinned projects with their status, and a check on the open one', () => {
    const { button } = renderSwitcher()
    expect(button.textContent).toContain('alpha')
    fireEvent.click(button)
    const alpha = screen.getByRole('menuitem', { name: /alpha/ })
    expect(alpha.getAttribute('aria-current')).toBe('true')
    expect(alpha.textContent).toContain('Running · stage 20 (2 of 3) · 1 min')
    expect(screen.getByRole('menuitem', { name: /beta/ }).textContent).toContain('No runs yet')
  })

  it('opens another project; the open project does nothing', () => {
    const { button, onOpen } = renderSwitcher()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitem', { name: /alpha/ }))
    expect(onOpen).not.toHaveBeenCalled()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitem', { name: /beta/ }))
    expect(onOpen).toHaveBeenCalledWith('beta')
  })

  it('"All projects…" and its shortcut go to the project picker', () => {
    const { button, onAllProjects } = renderSwitcher()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitem', { name: /All projects…/ }))
    expect(onAllProjects).toHaveBeenCalledTimes(1)
    fireEvent.keyDown(document, { key: 'O', code: 'KeyO', shiftKey: true, ctrlKey: true })
    expect(onAllProjects).toHaveBeenCalledTimes(2)
  })

  it('the shortcut does nothing while Settings or a dialog covers the shell', () => {
    const { onAllProjects } = renderSwitcher(false)
    fireEvent.keyDown(document, { key: 'O', code: 'KeyO', shiftKey: true, ctrlKey: true })
    expect(onAllProjects).not.toHaveBeenCalled()
  })

  it('says how to pin when nothing is pinned', () => {
    setPins([])
    const { button } = renderSwitcher()
    fireEvent.click(button)
    expect(screen.getByText('Pin projects in the project list to see them here.')).toBeTruthy()
    expect(screen.getByRole('menuitem', { name: /All projects…/ })).toBeTruthy()
  })

  it('the arrow keys move; Escape closes and gives focus back to the button', () => {
    const { button } = renderSwitcher()
    fireEvent.click(button)
    const menu = screen.getByRole('menu')
    expect(document.activeElement?.textContent).toContain('alpha')
    fireEvent.keyDown(menu, { key: 'ArrowDown' })
    expect(document.activeElement?.textContent).toContain('beta')
    fireEvent.keyDown(menu, { key: 'Escape' })
    expect(screen.queryByRole('menu')).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('the status changes while the menu is open', () => {
    const { button } = renderSwitcher()
    fireEvent.click(button)
    act(() =>
      useProjectsStore.getState().apply({
        type: 'project.status',
        seq: 1,
        payload: { project: 'beta', status: { ...idle, kind: 'failed', run_kind: 'agent', stage: '30-check' }, changed_at: null },
        author: { kind: 'agent_run', id: 'r1' },
      }),
    )
    expect(within(screen.getByRole('menuitem', { name: /beta/ })).getByText('Failed at stage 30')).toBeTruthy()
  })
})
