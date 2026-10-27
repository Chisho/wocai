import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { CopilotCheckResult } from '../api/runTypes'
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

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function renderCheck() {
  const handlers = { onFound: vi.fn(), onOpen: vi.fn(), onSkip: vi.fn() }
  render(<CopilotCheck {...handlers} />)
  return handlers
}

describe('CopilotCheck', () => {
  it('says that it checks, then leaves at once when the first check finds Copilot', async () => {
    vi.spyOn(api, 'checkCopilot').mockResolvedValue(FOUND)
    const { onFound } = renderCheck()
    expect(screen.getByRole('status').textContent).toBe('Checking Copilot CLI…')
    await waitFor(() => expect(onFound).toHaveBeenCalledTimes(1))
  })

  it('not found: shows what is wrong, both install commands and a "Check again" button', async () => {
    const check = vi.spyOn(api, 'checkCopilot').mockResolvedValue(MISSING)
    const { onFound } = renderCheck()
    expect(await screen.findByText('Copilot CLI is not on the PATH.')).toBeTruthy()
    expect(screen.getByText('winget install GitHub.Copilot')).toBeTruthy()
    expect(screen.getByText('npm install -g @github/copilot')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
    await waitFor(() => expect(check).toHaveBeenCalledTimes(2))
    expect(onFound).not.toHaveBeenCalled()
  })

  it('found after "Check again": the first project is the next step', async () => {
    vi.spyOn(api, 'checkCopilot').mockResolvedValueOnce(MISSING).mockResolvedValueOnce(FOUND)
    const create = vi.spyOn(api, 'createProject').mockResolvedValue({ id: 'first-project' })
    const { onFound, onOpen } = renderCheck()
    fireEvent.click(await screen.findByRole('button', { name: 'Check again' }))
    expect(await screen.findByText(FOUND.message)).toBeTruthy()
    expect(onFound).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Create and open' }))
    await waitFor(() => expect(onOpen).toHaveBeenCalledWith('first-project'))
    expect(create).toHaveBeenCalledWith('first-project')
  })

  it('a failed request says why and offers "Check again"', async () => {
    vi.spyOn(api, 'checkCopilot').mockRejectedValue(new Error('Network request failed'))
    renderCheck()
    expect(await screen.findByText(/Network request failed/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Check again' })).toBeTruthy()
  })

  it('"Skip setup" goes to the projects at once, also while the check runs', () => {
    vi.spyOn(api, 'checkCopilot').mockReturnValue(new Promise(() => {}))
    const { onSkip } = renderCheck()
    fireEvent.click(screen.getByRole('button', { name: 'Skip setup' }))
    expect(onSkip).toHaveBeenCalledTimes(1)
  })
})
