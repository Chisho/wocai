import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { AppSettings } from '../api/runTypes'
import { CopilotSection } from './CopilotSection'
import { useSharedSettings } from './sharedSettings'

const APP: AppSettings = {
  version: 1,
  defaults: {
    copilot_path: null,
    agent_model: 'claude-sonnet-4.5',
    assistant_model: null,
    stage_time_limit_minutes: 20,
    turn_time_limit_minutes: 15,
    script_timeout_s: 120,
    script_output_cap_bytes: 65536,
    history_max_entries: 2000,
    history_max_bytes: 268435456,
    history_blob_cap_bytes: 8388608,
    history_mirror_cap_bytes: 1048576,
  },
}

const FOUND = {
  found: true,
  path: 'C:\\Users\\Ana Maria\\AppData\\Roaming\\npm\\copilot.cmd',
  version: '0.0.354',
  message: 'Copilot CLI 0.0.354 is at C:\\Users\\Ana Maria\\AppData\\Roaming\\npm\\copilot.cmd. This check does not examine the sign-in.',
  account: null,
}

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })

let fetchMock: ReturnType<typeof vi.fn>

const NOT_SIGNED_IN = { status: 'idle', url: null, code: null, message: null, account: null }

/** The routes this section reads, by path: the app settings, the check and
 *  the sign-in. */
function answer(check: unknown, login: unknown = NOT_SIGNED_IN) {
  fetchMock = vi.fn(async (path: string) => {
    if (path === '/api/config/app') return json(APP)
    if (path === '/api/copilot/check') return json(check)
    if (path === '/api/copilot/login') return json(login)
    return new Response('{}', { status: 404 })
  })
  vi.stubGlobal('fetch', fetchMock)
}

function Harness() {
  return <CopilotSection shared={useSharedSettings()} />
}

beforeEach(() => answer(FOUND))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const checkCalls = () => fetchMock.mock.calls.filter(([path]) => path === '/api/copilot/check')

describe('CopilotSection', () => {
  it('shows the stored Copilot settings, and runs no check before the user asks', async () => {
    render(<Harness />)
    expect(((await screen.findByLabelText(/Model for agents/)) as HTMLInputElement).value).toBe('claude-sonnet-4.5')
    expect((screen.getByLabelText(/Model for the Assistant/) as HTMLInputElement).value).toBe('')
    expect((screen.getByLabelText(/Stage time limit/) as HTMLInputElement).value).toBe('20')
    expect((screen.getByLabelText(/Turn time limit/) as HTMLInputElement).value).toBe('15')
    expect(checkCalls()).toHaveLength(0)
  })

  it('"Check Copilot" calls POST /copilot/check and shows the version that it found', async () => {
    render(<Harness />)
    fireEvent.click(await screen.findByRole('button', { name: 'Check Copilot' }))
    expect(await screen.findByText('Found Copilot CLI 0.0.354')).toBeTruthy()
    expect(screen.getByText(FOUND.message)).toBeTruthy()
    expect(checkCalls()).toHaveLength(1)
    expect(checkCalls()[0][1]?.method).toBe('POST')
  })

  it('shows the stored account and the sign-in button, and starts no sign-in before the user asks', async () => {
    answer(FOUND, { ...NOT_SIGNED_IN, account: 'ana_VNE' })
    render(<Harness />)
    expect(await screen.findByText('Signed in as ana_VNE')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Sign in again' })).toBeTruthy()
    const logins = fetchMock.mock.calls.filter(([path]) => path === '/api/copilot/login')
    expect(logins.every(([, init]) => !init?.method)).toBe(true)
  })

  it('says what is wrong when the check finds no Copilot', async () => {
    answer({ found: false, path: null, version: null, message: 'Copilot CLI is not on the PATH.', account: null })
    render(<Harness />)
    fireEvent.click(await screen.findByRole('button', { name: 'Check Copilot' }))
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('Copilot CLI is not on the PATH.'))
  })
})
