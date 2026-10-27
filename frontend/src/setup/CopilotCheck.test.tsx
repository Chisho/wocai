import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { CopilotCheckResult } from '../api/runTypes'
import type { ProjectSummary } from '../api/types'
import { useProjectsStore } from '../store/projectsStore'
import { CopilotCheck } from './CopilotCheck'

const MISSING: CopilotCheckResult = {
  found: false,
  path: null,
  version: null,
  message: 'Copilot CLI is not on the PATH.',
}

const FOUND: CopilotCheckResult = {
  found: true,
  path: 'C:\\Users\\Ana Maria\\AppData\\Roaming\\npm\\copilot.cmd',
  version: '0.0.354',
  message: 'Copilot CLI 0.0.354 is at C:\\Users\\Ana Maria\\AppData\\Roaming\\npm\\copilot.cmd.',
}

const PROJECT = { id: 'demo', status: { kind: 'idle' }, changed_at: null } as unknown as ProjectSummary

/** The projects store with this list; its load changes nothing. */
function setProjects(projects: ProjectSummary[]) {
  useProjectsStore.setState({ projects, loaded: true, load: vi.fn().mockResolvedValue(undefined) })
}

beforeEach(() => setProjects([]))

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function renderCheck() {
  const handlers = { onOpen: vi.fn(), onDone: vi.fn(), onOpenSettings: vi.fn() }
  render(<CopilotCheck initial={MISSING} {...handlers} />)
  return handlers
}

describe('CopilotCheck', () => {
  it('shows what the first check found, both install commands and a "Check again" button, and runs no check of its own', () => {
    const check = vi.spyOn(api, 'checkCopilot')
    renderCheck()
    expect(screen.getByText('Copilot CLI is not on the PATH.')).toBeTruthy()
    expect(screen.getByText('winget install GitHub.Copilot')).toBeTruthy()
    expect(screen.getByText('npm install -g @github/copilot')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Check again' })).toBeTruthy()
    expect(check).not.toHaveBeenCalled()
  })

  it('"Check again" checks, and says that it checks while it waits', async () => {
    const check = vi.spyOn(api, 'checkCopilot').mockResolvedValue(MISSING)
    renderCheck()
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
    expect(screen.getByRole('status').textContent).toBe('Checking Copilot CLI…')
    await waitFor(() => expect(screen.getByRole('alert').textContent).toBe('Copilot CLI is not on the PATH.'))
    expect(check).toHaveBeenCalledTimes(1)
  })

  it('opens Settings at the Copilot section, where the path to Copilot CLI is', () => {
    const { onOpenSettings } = renderCheck()
    fireEvent.click(screen.getByRole('button', { name: 'Set the path in Settings' }))
    expect(onOpenSettings).toHaveBeenCalledWith('copilot')
  })

  it('found after "Check again" with no project: the first project is the next step', async () => {
    vi.spyOn(api, 'checkCopilot').mockResolvedValue(FOUND)
    const create = vi.spyOn(api, 'createProject').mockResolvedValue({ id: 'first-project' })
    const { onDone, onOpen } = renderCheck()
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
    expect(await screen.findByText(FOUND.message)).toBeTruthy()
    expect(onDone).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Create and open' }))
    await waitFor(() => expect(onOpen).toHaveBeenCalledWith('first-project'))
    expect(create).toHaveBeenCalledWith('first-project')
  })

  it('found after "Check again" when projects exist: the page closes', async () => {
    setProjects([PROJECT])
    vi.spyOn(api, 'checkCopilot').mockResolvedValue(FOUND)
    const { onDone } = renderCheck()
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1))
  })

  it('a failed request says why and offers "Check again"', async () => {
    vi.spyOn(api, 'checkCopilot').mockRejectedValue(new Error('Network request failed'))
    renderCheck()
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
    expect(await screen.findByText(/Network request failed/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Check again' })).toBeTruthy()
  })

  it('"Skip setup" closes the page, also while a check runs', () => {
    vi.spyOn(api, 'checkCopilot').mockReturnValue(new Promise(() => {}))
    const { onDone } = renderCheck()
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
    fireEvent.click(screen.getByRole('button', { name: 'Skip setup' }))
    expect(onDone).toHaveBeenCalledTimes(1)
  })
})
