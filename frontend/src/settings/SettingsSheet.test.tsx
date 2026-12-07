import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { AppSettings } from '../api/runTypes'
import type { UserSettings } from '../api/userTypes'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { useUserStore } from '../store/userStore'
import { SettingsSheet, type SectionId } from './SettingsSheet'

const SHARED: AppSettings = {
  version: 1,
  defaults: {
    copilot_path: null,
    agent_model: 'claude-sonnet-4.5',
    assistant_model: null,
    stage_time_limit_minutes: 20,
    turn_time_limit_minutes: 15,
    script_timeout_s: 60,
    script_output_cap_bytes: 65536,
    history_max_entries: 2000,
    history_max_bytes: 268435456,
    history_blob_cap_bytes: 10485760,
    history_mirror_cap_bytes: 1048576,
  },
}

const USER: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  pins: [],
}

const runtime = (sandbox: boolean) => ({ projects_root: 'C:\\Wocai\\projects', sandbox, copilot_version: null })

beforeEach(() => {
  useUserStore.setState({ settings: USER })
  vi.spyOn(api, 'getAppSettings').mockResolvedValue(SHARED)
  // The sign-in panel of the Copilot section reads its state.
  vi.spyOn(api, 'getCopilotLogin').mockResolvedValue({
    status: 'idle',
    url: null,
    code: null,
    message: null,
    account: null,
  })
  // Mode off, so that the sidebar has all four sections.
  useAppStore.setState({ runtime: runtime(false) })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  useAppStore.setState({ runtime: null })
})

function renderSheet(initialSection?: SectionId) {
  const onClose = vi.fn()
  const save = vi.spyOn(api, 'saveAppSettings').mockImplementation(async (sent) => sent)
  render(<SettingsSheet initialSection={initialSection} onClose={onClose} />)
  return { onClose, save }
}

const open = (section: string) => fireEvent.click(screen.getByRole('button', { name: section }))
const saveButton = () => screen.getByRole('button', { name: 'Save shared settings' })

describe('SettingsSheet', () => {
  it('opens on Appearance, with four sections in the sidebar and an empty account slot', () => {
    renderSheet()
    const nav = screen.getByRole('navigation', { name: 'Settings sections' })
    expect(Array.from(nav.querySelectorAll('button')).map((b) => b.textContent)).toEqual([
      'Appearance',
      'Copilot',
      'Scripts',
      'History',
    ])
    expect(screen.getByRole('button', { name: 'Appearance' }).getAttribute('aria-current')).toBe('true')
    expect(screen.getByRole('heading', { level: 1, name: 'Appearance' })).toBeTruthy()
    const slot = nav.querySelector('[data-slot="account"]')
    expect(slot).not.toBeNull()
    expect(slot?.childElementCount).toBe(0)
  })

  it('shows the section chosen in the sidebar', async () => {
    renderSheet()
    open('Copilot')
    expect(screen.getByRole('heading', { level: 1, name: 'Copilot' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Copilot' }).getAttribute('aria-current')).toBe('true')
    expect(((await screen.findByLabelText(/^Model for agents/)) as HTMLInputElement).value).toBe('claude-sonnet-4.5')
  })

  it('opens on the section it is given', () => {
    renderSheet('scripts')
    expect(screen.getByRole('heading', { level: 1, name: 'Scripts' })).toBeTruthy()
  })

  it('mode off: Scripts shows the script time limit and the output cap', async () => {
    renderSheet()
    open('Scripts')
    expect(((await screen.findByLabelText(/^Script timeout/)) as HTMLInputElement).value).toBe('60')
    expect(((await screen.findByLabelText(/^Script output cap/)) as HTMLInputElement).value).toBe('65536')
  })

  it('sandbox mode, and while the runtime loads: no Scripts section, and a request for it opens Appearance', () => {
    for (const sandbox of [true, null]) {
      useAppStore.setState({ runtime: sandbox === null ? null : runtime(sandbox) })
      renderSheet('scripts')
      const nav = screen.getByRole('navigation', { name: 'Settings sections' })
      expect(Array.from(nav.querySelectorAll('button')).map((b) => b.textContent)).toEqual([
        'Appearance',
        'Copilot',
        'History',
      ])
      expect(screen.getByRole('heading', { level: 1, name: 'Appearance' })).toBeTruthy()
      expect(screen.getByRole('button', { name: 'Appearance' }).getAttribute('aria-current')).toBe('true')
      expect(screen.queryByLabelText(/^Script timeout/)).toBeNull()
      cleanup()
    }
  })

  it('closes with its close button and with Escape', () => {
    const { onClose } = renderSheet()
    fireEvent.click(screen.getByRole('button', { name: 'Close settings' }))
    expect(onClose).toHaveBeenCalledTimes(1)
    fireEvent.keyDown(screen.getByRole('heading', { level: 1 }), { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(2)
  })

  it('closes with Escape when the focus is outside the sheet, as App puts it on the scrim', () => {
    const { onClose } = renderSheet()
    fireEvent.keyDown(document.body, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('History: the caps are editable and saved with the shared settings (R18)', async () => {
    const { save } = renderSheet('history')
    const entries = (await screen.findByLabelText(/^Max entries/)) as HTMLInputElement
    expect(entries.value).toBe('2000')
    fireEvent.change(entries, { target: { value: '500' } })
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.history_max_entries).toBe(500)
  })

  it('keeps an unsaved shared draft while the user moves between sections', async () => {
    const { save } = renderSheet('copilot')
    fireEvent.change(await screen.findByLabelText(/^Stage time limit/), { target: { value: '45' } })
    open('History')
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.stage_time_limit_minutes).toBe(45)
  })
})

describe('SettingsSheet, a save that the server refuses', () => {
  it('shows the 422 of the server in a toast, with the field that it names', async () => {
    useToastStore.getState().reset()
    const msg = 'String should have at most 100 characters'
    const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
      expect(path).toBe('/api/config/app')
      expect(init?.method).toBe('PUT')
      const body = { detail: [{ loc: ['body', 'defaults', 'agent_model'], msg, type: 'string_too_long' }] }
      return new Response(JSON.stringify(body), { status: 422, headers: { 'Content-Type': 'application/json' } })
    })
    vi.stubGlobal('fetch', fetchMock)
    try {
      render(<SettingsSheet initialSection="copilot" onClose={() => {}} />)
      fireEvent.change(await screen.findByLabelText(/^Model for agents/), { target: { value: 'gpt-5' } })
      fireEvent.click(saveButton())
      await vi.waitFor(() =>
        expect(useToastStore.getState().toasts.map((toast) => toast.message)).toEqual([`agent_model: ${msg}`]),
      )
      expect(fetchMock).toHaveBeenCalledTimes(1)
      // The draft stays, so the user can correct it.
      expect(saveButton()).toHaveProperty('disabled', false)
    } finally {
      vi.unstubAllGlobals()
    }
  })
})

describe('SettingsSheet, the Copilot section', () => {
  it('saves the whole document with the changed fields; a blank text field is null, the rest is trimmed', async () => {
    const { save } = renderSheet('copilot')
    const agentModel = await screen.findByLabelText(/^Model for agents/)
    expect(saveButton()).toHaveProperty('disabled', true)
    fireEvent.change(agentModel, { target: { value: '' } })
    fireEvent.change(screen.getByLabelText(/^Model for the Assistant/), { target: { value: ' gpt-5 ' } })
    fireEvent.change(screen.getByLabelText(/^Path to Copilot CLI/), { target: { value: 'D:\\Tools\\copilot.cmd' } })
    fireEvent.change(screen.getByLabelText(/^Turn time limit/), { target: { value: '30' } })
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0]).toEqual({
      ...SHARED,
      defaults: {
        ...SHARED.defaults,
        copilot_path: 'D:\\Tools\\copilot.cmd',
        agent_model: null,
        assistant_model: 'gpt-5',
        turn_time_limit_minutes: 30,
      },
    })
  })

  it('refuses a time limit above the highest value, and names it', async () => {
    const { save } = renderSheet('copilot')
    fireEvent.change(await screen.findByLabelText(/^Stage time limit/), { target: { value: '601' } })
    expect(screen.getByText('"Stage time limit (minutes)" needs a whole number from 1 to 600.')).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    fireEvent.change(screen.getByLabelText(/^Stage time limit/), { target: { value: '600' } })
    fireEvent.change(screen.getByLabelText(/^Turn time limit/), { target: { value: '121' } })
    expect(screen.getByText('"Turn time limit (minutes)" needs a whole number from 1 to 120.')).toBeTruthy()
    fireEvent.click(saveButton())
    expect(save).not.toHaveBeenCalled()
  })

  it('a model field takes at most 100 characters', async () => {
    renderSheet('copilot')
    const field = (await screen.findByLabelText(/^Model for agents/)) as HTMLInputElement
    expect(field.maxLength).toBe(100)
    expect((screen.getByLabelText(/^Path to Copilot CLI/) as HTMLInputElement).maxLength).toBe(-1)
  })
})

describe('SettingsSheet, a blank number field (BUG-038)', () => {
  it('Scripts: a blank script timeout names the field, and a number turns the save on again', async () => {
    const { save } = renderSheet('scripts')
    const timeout = await screen.findByLabelText(/^Script timeout/)
    fireEvent.change(timeout, { target: { value: '' } })
    expect(screen.getByText(/"Script timeout \(s\)" needs a whole number, 1 or more\./)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    fireEvent.change(timeout, { target: { value: '90' } })
    expect(screen.queryByText(/needs a whole number/)).toBeNull()
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.script_timeout_s).toBe(90)
  })

  it('Scripts: 0 is refused', async () => {
    renderSheet('scripts')
    fireEvent.change(await screen.findByLabelText(/^Script output cap/), { target: { value: '0' } })
    expect(screen.getByText(/"Script output cap \(bytes\)" needs a whole number, 1 or more\./)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
  })

  it('Copilot: text a number field cannot hold ("1e") is a problem', async () => {
    const { save } = renderSheet('copilot')
    const limit = (await screen.findByLabelText(/^Stage time limit/)) as HTMLInputElement
    // A number field reports text it cannot take as '' with `badInput` set.
    Object.defineProperty(limit, 'validity', { value: { badInput: true }, configurable: true })
    fireEvent.change(limit, { target: { value: '' } })
    expect(screen.getByText('"Stage time limit (minutes)" needs a whole number from 1 to 600.')).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    expect(limit.value).toBe('')
    fireEvent.click(saveButton())
    expect(save).not.toHaveBeenCalled()
    Object.defineProperty(limit, 'validity', { value: { badInput: false }, configurable: true })
    fireEvent.change(limit, { target: { value: '7' } })
    expect(screen.queryByText(/needs a whole number/)).toBeNull()
  })

  it('History: a blank cap names the field, and the save stays off', async () => {
    const { save } = renderSheet('history')
    fireEvent.change(await screen.findByLabelText(/^Max entries/), { target: { value: '' } })
    expect(screen.getByText(/"Max entries" needs a whole number, 1 or more\./)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    fireEvent.click(saveButton())
    expect(save).not.toHaveBeenCalled()
  })

  it('a problem in one section keeps the save off in another, and says why', async () => {
    renderSheet('history')
    fireEvent.change(await screen.findByLabelText(/^Max entries/), { target: { value: '' } })
    open('Scripts')
    expect(saveButton()).toHaveProperty('disabled', true)
    expect(screen.getByText(/"Max entries" needs a whole number/)).toBeTruthy()
  })
})
