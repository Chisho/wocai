import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { ProjectStatus, ProjectSummary } from '../api/types'
import { useProjectsStore } from '../store/projectsStore'
import { useUserStore } from '../store/userStore'
import { ProjectPicker } from './ProjectPicker'

const idle: ProjectStatus = {
  kind: 'idle', run_kind: null, agent: null, stage: null, stage_index: null, stage_count: null,
  started_at: null, ended_at: null, assistant_working: false,
}
const summary = (id: string, changed_at: string | null): ProjectSummary => ({ id, changed_at, status: idle })

const pin = vi.fn().mockResolvedValue(undefined)
const unpin = vi.fn().mockResolvedValue(undefined)
const loadUser = vi.fn().mockResolvedValue(undefined)

function setUser(pins: string[], assistant_model: string | null = 'glm') {
  useUserStore.setState({
    settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model, pins },
    pin,
    unpin,
    load: loadUser,
  })
}

beforeEach(() => {
  // `vi.restoreAllMocks()` in afterEach also drops the resolved value of a `vi.fn`.
  pin.mockReset().mockResolvedValue(undefined)
  unpin.mockReset().mockResolvedValue(undefined)
  useProjectsStore.setState({ projects: [], loaded: false })
  vi.spyOn(api, 'listProjects').mockResolvedValue({
    projects: [summary('alpha', '2026-10-01T09:00:00Z'), summary('beta', '2026-10-01T11:00:00Z'), summary('gamma', null)],
  })
  setUser(['alpha'])
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('ProjectPicker', () => {
  it('has Import project…', () => {
    render(<ProjectPicker onOpen={() => {}} onOpenSettings={() => {}} />)
    expect(screen.getByRole('button', { name: 'Import project…' })).toBeTruthy()
    expect(screen.getByTestId('project-import-input')).toBeTruthy()
  })

  it('opens the project that an import made', async () => {
    vi.spyOn(api, 'importProject').mockResolvedValue({ id: 'demo-2', agents: [] })
    const onOpen = vi.fn()
    render(<ProjectPicker onOpen={onOpen} onOpenSettings={() => {}} />)
    fireEvent.change(screen.getByTestId('project-import-input'), { target: { files: [new File(['not a zip'], 'demo.zip')] } })
    fireEvent.click(await screen.findByRole('button', { name: 'Import' }))
    await waitFor(() => expect(onOpen).toHaveBeenCalledWith('demo-2'))
  })

  it('each project row has Export project', async () => {
    render(<ProjectPicker onOpen={() => {}} onOpenSettings={() => {}} />)
    for (const id of ['alpha', 'beta', 'gamma']) expect(await screen.findByRole('button', { name: `Export ${id}` })).toBeTruthy()
  })

  it('Pinned lists the pinned projects with their status and an unpin button', async () => {
    render(<ProjectPicker onOpen={() => {}} onOpenSettings={() => {}} />)
    const pinned = await screen.findByRole('region', { name: 'Pinned' })
    expect(within(pinned).getByRole('button', { name: 'alpha' })).toBeTruthy()
    expect(within(pinned).getByText('No runs yet')).toBeTruthy()
    fireEvent.click(within(pinned).getByRole('button', { name: 'Unpin alpha' }))
    expect(unpin).toHaveBeenCalledWith('alpha')
  })

  it('All projects lists the others, newest change first, each with a pin button', async () => {
    render(<ProjectPicker onOpen={() => {}} onOpenSettings={() => {}} />)
    const all = screen.getByRole('region', { name: 'All projects' })
    await waitFor(() => expect(within(all).getAllByRole('button', { name: /^(beta|gamma)$/ })).toHaveLength(2))
    expect(within(all).getAllByRole('button', { name: /^(beta|gamma)$/ }).map((b) => b.textContent)).toEqual(['beta', 'gamma'])
    expect(within(all).queryByRole('button', { name: 'alpha' })).toBeNull()
    fireEvent.click(within(all).getByRole('button', { name: 'Pin beta' }))
    expect(pin).toHaveBeenCalledWith('beta')
  })

  it('shows no Pinned card when nothing is pinned', async () => {
    setUser([])
    render(<ProjectPicker onOpen={() => {}} onOpenSettings={() => {}} />)
    await screen.findByRole('button', { name: 'alpha' })
    expect(screen.queryByRole('region', { name: 'Pinned' })).toBeNull()
  })

  it('creates a project and opens it', async () => {
    vi.spyOn(api, 'createProject').mockResolvedValue({ id: 'new' })
    const onOpen = vi.fn()
    render(<ProjectPicker onOpen={onOpen} onOpenSettings={() => {}} />)
    fireEvent.change(screen.getByPlaceholderText('New project name'), { target: { value: 'new' } })
    fireEvent.click(screen.getByTestId('project-create'))
    await waitFor(() => expect(onOpen).toHaveBeenCalledWith('new'))
  })

  it('has Settings and the empty account slot in the top right', () => {
    const onOpenSettings = vi.fn()
    const { container } = render(<ProjectPicker onOpen={() => {}} onOpenSettings={onOpenSettings} />)
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }))
    expect(onOpenSettings).toHaveBeenCalled()
    expect(container.querySelector('[data-slot="account"]')).toBeTruthy()
  })

  it('says when no Assistant model is chosen', () => {
    setUser([], null)
    render(<ProjectPicker onOpen={() => {}} onOpenSettings={() => {}} />)
    expect(screen.getByText(/No Assistant model is chosen yet/)).toBeTruthy()
  })
})
