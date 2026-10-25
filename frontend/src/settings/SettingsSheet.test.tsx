import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { AppSettings, ModelView } from '../api/runTypes'
import type { UserSettings } from '../api/userTypes'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { useUserStore } from '../store/userStore'
import { SettingsSheet, type SectionId } from './SettingsSheet'

const SHARED: AppSettings = {
  version: 1,
  defaults: {
    stage_token_budget: null,
    max_iterations: 40,
    script_timeout_s: 60,
    script_memory_cap_mb: 1024,
    script_output_cap_bytes: 65536,
    history_max_entries: 2000,
    history_max_bytes: 268435456,
    history_blob_cap_bytes: 10485760,
    history_mirror_cap_bytes: 1048576,
    masking: { enabled: true, trigger_ratio: 0.6, keep_recent: 5, min_clear_tokens: 20000 },
    compaction: { enabled: true, trigger_ratio: 0.8, keep_recent: 4, max_per_attempt: 3 },
  },
}

const MODEL: ModelView = {
  label: 'zai',
  base_url: 'https://api.z.ai/api/coding/paas/v4',
  model: 'glm-5.3-flash',
  key_set: true,
  key_file: null,
  temperature: 0.2,
  max_tokens: 4096,
  context_window: 128000,
  prices: null,
  send_reasoning: false,
  reasoning_effort: null,
}

const OTHER: ModelView = { ...MODEL, label: 'other', model: 'glm-other' }

const USER: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  assistant_model: 'zai',
  pins: [],
}

beforeEach(() => {
  useUserStore.setState({ settings: USER })
  useAppStore.setState({ models: [MODEL, OTHER] })
  vi.spyOn(api, 'listModels').mockResolvedValue({ models: [MODEL, OTHER] })
  vi.spyOn(api, 'getAppSettings').mockResolvedValue(SHARED)
  vi.spyOn(api, 'getMyMemory').mockResolvedValue({ text: '' })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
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
  it('opens on Appearance, with six sections in the sidebar and an empty account slot', () => {
    renderSheet()
    const nav = screen.getByRole('navigation', { name: 'Settings sections' })
    expect(Array.from(nav.querySelectorAll('button')).map((b) => b.textContent)).toEqual([
      'Appearance',
      'Models',
      'Assistant',
      'Run defaults',
      'Masking',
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
    open('Models')
    expect(screen.getByRole('heading', { level: 1, name: 'Models' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Models' }).getAttribute('aria-current')).toBe('true')
    expect(await screen.findByText('glm-5.3-flash · api.z.ai · key stored')).toBeTruthy()
  })

  it('opens on the section it is given', () => {
    renderSheet('models')
    expect(screen.getByRole('heading', { level: 1, name: 'Models' })).toBeTruthy()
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

  it('Assistant: choosing a model writes the user setting, not the shared settings', async () => {
    const patch = vi.spyOn(api, 'patchMySettings').mockResolvedValue({ ...USER, assistant_model: 'other' })
    const { save } = renderSheet('assistant')
    fireEvent.change(screen.getByLabelText(/^Assistant model/), { target: { value: 'other' } })
    await vi.waitFor(() => expect(patch).toHaveBeenCalledWith({ assistant_model: 'other' }))
    expect(save).not.toHaveBeenCalled()
  })

  it('Assistant: the model select is disabled before the user settings load, with the note', () => {
    useUserStore.setState({ settings: null, loaded: false, loadError: null })
    renderSheet('assistant')
    expect((screen.getByLabelText(/^Assistant model/) as HTMLSelectElement).disabled).toBe(true)
    expect(screen.getByText('Loading your settings…')).toBeTruthy()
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
    const { save } = renderSheet('run-defaults')
    fireEvent.change(await screen.findByLabelText(/^Max loop iterations/), { target: { value: '12' } })
    open('Masking')
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.max_iterations).toBe(12)
  })
})

describe('SettingsSheet, an unsaved memory draft', () => {
  async function renderWithDraft() {
    const view = renderSheet('assistant')
    const memory = (await screen.findByPlaceholderText('(nothing yet)')) as HTMLTextAreaElement
    fireEvent.change(memory, { target: { value: '- a new fact' } })
    return { ...view, memory }
  }

  it('Escape asks before it closes; Cancel keeps the sheet and the draft', async () => {
    const { onClose } = await renderWithDraft()
    fireEvent.keyDown(screen.getByRole('heading', { level: 1 }), { key: 'Escape' })
    expect(screen.getByRole('alertdialog')).toBeTruthy()
    expect(screen.getByText('Discard the changes to the memory?')).toBeTruthy()
    expect(onClose).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('alertdialog')).toBeNull()
    expect(onClose).not.toHaveBeenCalled()
    expect((screen.getByPlaceholderText('(nothing yet)') as HTMLTextAreaElement).value).toBe('- a new fact')
  })

  it('Cancel puts the focus back on the control that opened the question', async () => {
    await renderWithDraft()
    const closeButton = screen.getByRole('button', { name: 'Close settings' })
    closeButton.focus()
    fireEvent.click(closeButton)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(document.activeElement).toBe(closeButton)

    const models = screen.getByRole('button', { name: 'Models' })
    models.focus()
    fireEvent.click(models)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(document.activeElement).toBe(models)
  })

  it('Escape in the question puts the focus back on the control that was active', async () => {
    const { memory } = await renderWithDraft()
    memory.focus()
    fireEvent.keyDown(memory, { key: 'Escape' })
    expect(screen.getByRole('alertdialog')).toBeTruthy()
    fireEvent.keyDown(document.activeElement as Element, { key: 'Escape' })
    expect(document.activeElement).toBe(memory)
  })

  it('Discard closes the sheet', async () => {
    const { onClose } = await renderWithDraft()
    fireEvent.keyDown(screen.getByRole('heading', { level: 1 }), { key: 'Escape' })
    fireEvent.click(screen.getByRole('button', { name: 'Discard' }))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('the close button asks too, and Escape in the question is Cancel', async () => {
    const { onClose } = await renderWithDraft()
    fireEvent.click(screen.getByRole('button', { name: 'Close settings' }))
    expect(screen.getByRole('alertdialog')).toBeTruthy()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Cancel' }))
    fireEvent.keyDown(document.activeElement as Element, { key: 'Escape' })
    expect(screen.queryByRole('alertdialog')).toBeNull()
    expect(onClose).not.toHaveBeenCalled()
  })

  it('another section asks too; Discard shows that section', async () => {
    await renderWithDraft()
    open('Models')
    expect(screen.getByRole('alertdialog')).toBeTruthy()
    expect(screen.getByRole('heading', { level: 1, name: 'Assistant' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Discard' }))
    expect(screen.getByRole('heading', { level: 1, name: 'Models' })).toBeTruthy()
  })

  it('a saved or untouched draft closes at once', async () => {
    const { onClose } = renderSheet('assistant')
    await screen.findByPlaceholderText('(nothing yet)')
    fireEvent.keyDown(screen.getByRole('heading', { level: 1 }), { key: 'Escape' })
    expect(screen.queryByRole('alertdialog')).toBeNull()
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})

describe('SettingsSheet, the Masking section', () => {
  it('shows the stored values and saves the whole document with the changed one', async () => {
    const { save } = renderSheet('masking')
    const ratio = (await screen.findByLabelText(/^Clear when the context is this full/)) as HTMLInputElement
    expect(ratio.value).toBe('0.6')
    expect((screen.getByLabelText('Clear old tool results') as HTMLInputElement).checked).toBe(true)
    expect(saveButton()).toHaveProperty('disabled', true)

    fireEvent.change(ratio, { target: { value: '0.75' } })
    fireEvent.click(screen.getByLabelText('Clear old tool results'))
    expect(saveButton()).toHaveProperty('disabled', false)
    fireEvent.click(saveButton())

    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0]).toEqual({
      ...SHARED,
      defaults: {
        ...SHARED.defaults,
        masking: { enabled: false, trigger_ratio: 0.75, keep_recent: 5, min_clear_tokens: 20000 },
      },
    })
  })

  it('saves a small ratio the server accepts (no floor above 0)', async () => {
    const { save } = renderSheet('masking')
    fireEvent.change(await screen.findByLabelText(/^Clear when the context is this full/), { target: { value: '0.01' } })
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.masking.trigger_ratio).toBe(0.01)
  })

  it('refuses an out-of-range value: it names it and the save stays off', async () => {
    const { save } = renderSheet('masking')
    fireEvent.change(await screen.findByLabelText(/^Keep the last N results/), { target: { value: '0' } })
    expect(screen.getByText(/must be a whole number, at least 1/)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    fireEvent.click(saveButton())
    expect(save).not.toHaveBeenCalled()
  })
})

describe('SettingsSheet, a blank number field (BUG-038)', () => {
  it('Run defaults: a blank script memory cap names the field, and the save stays off', async () => {
    const { save } = renderSheet('run-defaults')
    fireEvent.change(await screen.findByLabelText(/^Script memory cap/), { target: { value: '' } })
    expect(screen.getByText(/"Script memory cap \(MB\)" needs a whole number, 0 or more\./)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    fireEvent.click(saveButton())
    expect(save).not.toHaveBeenCalled()
  })

  it('Run defaults: a blank script timeout is refused too, and a number turns the save on again', async () => {
    const { save } = renderSheet('run-defaults')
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

  it('Run defaults: 0 is refused for a rail that needs 1, and accepted for the memory cap', async () => {
    const { save } = renderSheet('run-defaults')
    fireEvent.change(await screen.findByLabelText(/^Script output cap/), { target: { value: '0' } })
    expect(screen.getByText(/"Script output cap \(bytes\)" needs a whole number, 1 or more\./)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    fireEvent.change(screen.getByLabelText(/^Script output cap/), { target: { value: '65536' } })
    fireEvent.change(screen.getByLabelText(/^Script memory cap/), { target: { value: '0' } })
    expect(saveButton()).toHaveProperty('disabled', false)
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.script_memory_cap_mb).toBe(0)
  })

  it('Run defaults: a blank stage budget and a blank iteration limit mean no limit, and are saved as null', async () => {
    const { save } = renderSheet('run-defaults')
    fireEvent.change(await screen.findByLabelText(/^Max loop iterations/), { target: { value: '' } })
    expect(screen.queryByText(/needs a whole number/)).toBeNull()
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.max_iterations).toBeNull()
    expect(save.mock.calls[0][0].defaults.stage_token_budget).toBeNull()
  })

  it('Run defaults: text a number field cannot hold ("1e") is a problem, not "no limit"', async () => {
    const { save } = renderSheet('run-defaults')
    const iterations = (await screen.findByLabelText(/^Max loop iterations/)) as HTMLInputElement
    // A number field reports text it cannot take as '' with `badInput` set.
    Object.defineProperty(iterations, 'validity', { value: { badInput: true }, configurable: true })
    fireEvent.change(iterations, { target: { value: '' } })
    expect(screen.getByText(/"Max loop iterations" needs a whole number, 1 or more, or no value for no limit\./)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    expect(iterations.value).toBe('')
    fireEvent.click(saveButton())
    expect(save).not.toHaveBeenCalled()
    Object.defineProperty(iterations, 'validity', { value: { badInput: false }, configurable: true })
    fireEvent.change(iterations, { target: { value: '7' } })
    expect(screen.queryByText(/needs a whole number/)).toBeNull()
  })

  it('Run defaults: a set optional rail must still be 1 or more', async () => {
    renderSheet('run-defaults')
    fireEvent.change(await screen.findByLabelText(/^Stage token budget/), { target: { value: '0' } })
    expect(screen.getByText(/"Stage token budget" needs a whole number, 1 or more, or no value for no limit\./)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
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
    open('Masking')
    expect(saveButton()).toHaveProperty('disabled', true)
    expect(screen.getByText(/"Max entries" needs a whole number/)).toBeTruthy()
  })
})

describe('SettingsSheet, the Models section', () => {
  it('after a delete with a replacement, loads the user settings again (one path)', async () => {
    const refused = new ApiError(409, 'model_in_use', 'The model is in use.', 'extractor')
    const del = vi.spyOn(api, 'deleteModel').mockRejectedValueOnce(refused).mockResolvedValueOnce(undefined)
    const load = vi.spyOn(api, 'getMySettings').mockResolvedValue({ ...USER, assistant_model: 'other' })
    renderSheet('models')
    fireEvent.click((await screen.findAllByRole('button', { name: 'Delete' }))[0])
    fireEvent.change(await screen.findByLabelText('Use this model instead'), { target: { value: 'other' } })
    fireEvent.click(screen.getByRole('button', { name: 'Replace and delete' }))
    await vi.waitFor(() => expect(del).toHaveBeenLastCalledWith('zai', 'other'))
    await vi.waitFor(() => expect(load).toHaveBeenCalledTimes(1))
    expect(useUserStore.getState().settings?.assistant_model).toBe('other')
  })

  it('Test connection shows the message of a cut reply and not "OK:"', async () => {
    const message = 'The reply was cut at the output limit (max_tokens 4096). Raise max_tokens for this model in Settings → Models.'
    vi.spyOn(api, 'testModel').mockResolvedValue({
      ok: false,
      latency_ms: 12,
      model: 'glm-5.3-flash',
      sample: 'ok, but',
      message,
    })
    renderSheet('models')
    fireEvent.click((await screen.findAllByRole('button', { name: 'Test connection' }))[0])
    expect(await screen.findByText(message)).toBeTruthy()
    expect(screen.queryByText(/OK:/)).toBeNull()
  })

  it('Test connection still shows "OK:" for a reply that was not cut', async () => {
    vi.spyOn(api, 'testModel').mockResolvedValue({
      ok: true,
      latency_ms: 12,
      model: 'glm-5.3-flash',
      sample: 'ok',
      message: null,
    })
    renderSheet('models')
    fireEvent.click((await screen.findAllByRole('button', { name: 'Test connection' }))[0])
    expect(await screen.findByText(/^OK: 12 ms/)).toBeTruthy()
  })
})

describe('SettingsSheet, the Compaction block', () => {
  it('saves the Compaction block with the Masking block in one document', async () => {
    const { save } = renderSheet('masking')
    expect(await screen.findByRole('heading', { name: 'Compaction' })).toBeTruthy()
    const summarize = screen.getByLabelText('Summarize older messages when masking is not enough') as HTMLInputElement
    expect(summarize.checked).toBe(true)
    expect((screen.getByLabelText(/^Summarize when the context is this full/) as HTMLInputElement).value).toBe('0.8')
    expect((screen.getByLabelText(/^Keep the last N steps/) as HTMLInputElement).value).toBe('4')
    expect((screen.getByLabelText(/^At most N summaries per stage attempt or turn/) as HTMLInputElement).value).toBe('3')

    fireEvent.change(screen.getByLabelText(/^Clear when the context is this full/), { target: { value: '0.7' } })
    fireEvent.change(screen.getByLabelText(/^Summarize when the context is this full/), { target: { value: '0.9' } })
    fireEvent.change(screen.getByLabelText(/^Keep the last N steps/), { target: { value: '6' } })
    fireEvent.change(screen.getByLabelText(/^At most N summaries per stage attempt or turn/), { target: { value: '5' } })
    fireEvent.click(summarize)
    fireEvent.click(saveButton())

    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0]).toEqual({
      ...SHARED,
      defaults: {
        ...SHARED.defaults,
        masking: { enabled: true, trigger_ratio: 0.7, keep_recent: 5, min_clear_tokens: 20000 },
        compaction: { enabled: false, trigger_ratio: 0.9, keep_recent: 6, max_per_attempt: 5 },
      },
    })
  })

  it('blocks the save while the compaction trigger is below the masking trigger', async () => {
    const { save } = renderSheet('masking')
    fireEvent.change(await screen.findByLabelText(/^Clear when the context is this full/), { target: { value: '0.85' } })
    expect(
      screen.getByText(
        '"Summarize when the context is this full" must be at least "Clear when the context is this full" (0.85).',
      ),
    ).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    fireEvent.click(saveButton())
    expect(save).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText(/^Summarize when the context is this full/), { target: { value: '0.85' } })
    expect(saveButton()).toHaveProperty('disabled', false)
  })

  it('opens on a document that breaks the rule, and shows the problem', async () => {
    const broken: AppSettings = {
      ...SHARED,
      defaults: { ...SHARED.defaults, compaction: { enabled: true, trigger_ratio: 0.5, keep_recent: 4, max_per_attempt: 3 } },
    }
    vi.spyOn(api, 'getAppSettings').mockResolvedValue(broken)
    renderSheet('masking')
    expect(await screen.findByText(/must be at least "Clear when the context is this full" \(0\.6\)/)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
  })

  it('shows the 422 of the server for the rule', async () => {
    const message = 'compaction.trigger_ratio must be at least masking.trigger_ratio'
    const { save } = renderSheet('masking')
    save.mockRejectedValueOnce(new ApiError(422, 'http_422', message))
    fireEvent.change(await screen.findByLabelText(/^Keep the last N steps/), { target: { value: '6' } })
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    await vi.waitFor(() => expect(useToastStore.getState().toasts.map((t) => t.message)).toContain(message))
  })
})
