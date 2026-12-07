import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { CopilotLoginState } from '../api/runTypes'
import { CopilotSignIn, KEEP_CODE_PRIVATE, LOGIN_POLL_MS, SIGN_IN_HINT } from './CopilotSignIn'

const IDLE: CopilotLoginState = { status: 'idle', url: null, code: null, message: null, account: null }
const WAITING: CopilotLoginState = {
  status: 'waiting',
  url: 'https://github.com/login/device',
  code: 'AB12-CD34',
  message: null,
  account: null,
}
const SIGNED_IN: CopilotLoginState = {
  status: 'signed_in',
  url: null,
  code: null,
  message: 'Signed in as ana_VNE. Make sure that this is your account.',
  account: 'ana_VNE',
}
const SIGNED_IN_TEXT = 'Signed in as ana_VNE. Make sure that this is your account.'

/** A promise that the test resolves later. */
function deferred<T>() {
  let resolve: (value: T) => void = () => {}
  const promise = new Promise<T>((done) => (resolve = done))
  return { promise, resolve }
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

/** Let the answers of the mocked requests come in. */
const settle = () => act(async () => {})

describe('CopilotSignIn', () => {
  it('reads the state once and shows "Not signed in" and "Sign in to Copilot"; it reads no more while idle', async () => {
    const read = vi.spyOn(api, 'getCopilotLogin').mockResolvedValue(IDLE)
    render(<CopilotSignIn />)
    expect(await screen.findByText('Not signed in')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Sign in to Copilot' })).toBeTruthy()
    await act(() => vi.advanceTimersByTimeAsync(LOGIN_POLL_MS * 3))
    expect(read).toHaveBeenCalledTimes(1)
  })

  it('with a stored account: "Signed in as <login>" and "Sign in again"', async () => {
    vi.spyOn(api, 'getCopilotLogin').mockResolvedValue({ ...IDLE, account: 'ana_VNE' })
    render(<CopilotSignIn />)
    expect(await screen.findByText('Signed in as ana_VNE')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Sign in again' })).toBeTruthy()
  })

  it('the start shows the code, Copy code, the link with the URL, the hints, the wait line and Cancel', async () => {
    vi.spyOn(api, 'getCopilotLogin').mockResolvedValue(IDLE)
    const start = vi.spyOn(api, 'startCopilotLogin').mockResolvedValue(WAITING)
    render(<CopilotSignIn />)
    fireEvent.click(await screen.findByRole('button', { name: 'Sign in to Copilot' }))
    expect(await screen.findByText('AB12-CD34')).toBeTruthy()
    expect(start).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('button', { name: 'Copy code' })).toBeTruthy()
    const link = screen.getByRole('link', { name: 'Open the sign-in page' })
    expect(link.getAttribute('href')).toBe('https://github.com/login/device')
    expect(link.getAttribute('target')).toBe('_blank')
    expect(link.getAttribute('rel')).toContain('noopener')
    expect(screen.getByText('https://github.com/login/device')).toBeTruthy()
    expect(screen.getByText(SIGN_IN_HINT)).toBeTruthy()
    expect(screen.getByText(KEEP_CODE_PRIVATE)).toBeTruthy()
    expect(screen.getByText('Waiting for you to finish in the browser…')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Sign in to Copilot' })).toBeNull()
  })

  it('reads the state every 2 s while it waits; signed_in shows the account line and calls onSignedIn', async () => {
    const read = vi
      .spyOn(api, 'getCopilotLogin')
      .mockResolvedValueOnce(WAITING)
      .mockResolvedValueOnce({ ...WAITING })
      .mockResolvedValue(SIGNED_IN)
    const onSignedIn = vi.fn()
    render(<CopilotSignIn onSignedIn={onSignedIn} />)
    expect(await screen.findByText('AB12-CD34')).toBeTruthy()
    expect(read).toHaveBeenCalledTimes(1)
    await act(() => vi.advanceTimersByTimeAsync(LOGIN_POLL_MS - 100))
    expect(read).toHaveBeenCalledTimes(1)
    await act(() => vi.advanceTimersByTimeAsync(100))
    await settle()
    expect(read).toHaveBeenCalledTimes(2)
    await act(() => vi.advanceTimersByTimeAsync(LOGIN_POLL_MS))
    await settle()
    expect(read).toHaveBeenCalledTimes(3)
    expect(await screen.findByText(SIGNED_IN_TEXT)).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(onSignedIn).toHaveBeenCalledTimes(1)
    expect(screen.queryByText('AB12-CD34')).toBeNull()
    await act(() => vi.advanceTimersByTimeAsync(LOGIN_POLL_MS * 3))
    expect(read).toHaveBeenCalledTimes(3)
  })

  it('signed_in with no stored account shows the message as a problem', async () => {
    const message = 'Copilot CLI ended the sign-in with no error, but Wocai finds no stored account.'
    vi.spyOn(api, 'getCopilotLogin').mockResolvedValue({ ...SIGNED_IN, account: null, message })
    render(<CopilotSignIn />)
    expect((await screen.findByRole('alert')).textContent).toBe(message)
    expect(screen.getByText('Not signed in')).toBeTruthy()
  })

  it('failed shows the message and the button', async () => {
    vi.spyOn(api, 'getCopilotLogin').mockResolvedValue({
      ...IDLE,
      status: 'failed',
      message: 'The code was not used in 15 minutes. Start the sign-in again.',
    })
    render(<CopilotSignIn />)
    expect((await screen.findByRole('alert')).textContent).toBe(
      'The code was not used in 15 minutes. Start the sign-in again.',
    )
    expect(screen.getByRole('button', { name: 'Sign in to Copilot' })).toBeTruthy()
  })

  it('Cancel ends the sign-in: the state is idle again', async () => {
    vi.spyOn(api, 'getCopilotLogin').mockResolvedValue(WAITING)
    const cancel = vi.spyOn(api, 'cancelCopilotLogin').mockResolvedValue(IDLE)
    render(<CopilotSignIn />)
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect(await screen.findByRole('button', { name: 'Sign in to Copilot' })).toBeTruthy()
    expect(cancel).toHaveBeenCalledTimes(1)
    expect(screen.queryByText('AB12-CD34')).toBeNull()
  })

  it('a poll answer that comes after the answer of Cancel changes nothing, and Cancel starts no timer', async () => {
    const late = deferred<CopilotLoginState>()
    const read = vi.spyOn(api, 'getCopilotLogin').mockResolvedValueOnce(WAITING).mockReturnValueOnce(late.promise)
    const cancelled = deferred<CopilotLoginState>()
    vi.spyOn(api, 'cancelCopilotLogin').mockReturnValue(cancelled.promise)
    render(<CopilotSignIn />)
    expect(await screen.findByText('AB12-CD34')).toBeTruthy()
    // The poll starts, and its answer does not come yet.
    await act(() => vi.advanceTimersByTimeAsync(LOGIN_POLL_MS))
    expect(read).toHaveBeenCalledTimes(2)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    // While the Cancel is open, no poll starts.
    await act(() => vi.advanceTimersByTimeAsync(LOGIN_POLL_MS * 3))
    expect(read).toHaveBeenCalledTimes(2)
    cancelled.resolve(IDLE)
    expect(await screen.findByRole('button', { name: 'Sign in to Copilot' })).toBeTruthy()
    // The old poll answers `waiting` now: the panel stays idle.
    late.resolve(WAITING)
    await settle()
    expect(screen.queryByText('AB12-CD34')).toBeNull()
    expect(screen.getByRole('button', { name: 'Sign in to Copilot' })).toBeTruthy()
    await act(() => vi.advanceTimersByTimeAsync(LOGIN_POLL_MS * 3))
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('the timer stops when the panel goes', async () => {
    const read = vi.spyOn(api, 'getCopilotLogin').mockResolvedValue(WAITING)
    const { unmount } = render(<CopilotSignIn />)
    expect(await screen.findByText('AB12-CD34')).toBeTruthy()
    unmount()
    await act(() => vi.advanceTimersByTimeAsync(LOGIN_POLL_MS * 3))
    expect(read).toHaveBeenCalledTimes(1)
  })

  it('Copy code puts the code on the clipboard', async () => {
    vi.spyOn(api, 'getCopilotLogin').mockResolvedValue(WAITING)
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    render(<CopilotSignIn />)
    fireEvent.click(await screen.findByRole('button', { name: 'Copy code' }))
    expect(writeText).toHaveBeenCalledWith('AB12-CD34')
  })

  it('a request that fails says so', async () => {
    vi.spyOn(api, 'getCopilotLogin').mockRejectedValue(new Error('Network request failed'))
    render(<CopilotSignIn />)
    expect((await screen.findByRole('alert')).textContent).toContain('Network request failed')
    expect(screen.getByRole('button', { name: 'Sign in to Copilot' })).toBeTruthy()
  })
})
