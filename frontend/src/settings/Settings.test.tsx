import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { AppSettings } from '../api/runTypes'
import { Settings } from './Settings'

const settings: AppSettings = {
  version: 1,
  assistant_model: 'm',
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
  },
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

async function renderSettings() {
  vi.spyOn(api, 'listModels').mockResolvedValue({ models: [] })
  vi.spyOn(api, 'getAppSettings').mockResolvedValue(settings)
  vi.spyOn(api, 'getMemory').mockResolvedValue({ text: '' })
  const save = vi.spyOn(api, 'saveAppSettings').mockImplementation(async (sent) => sent)
  render(<Settings onClose={() => {}} />)
  await screen.findByText('Masking')
  return save
}

const saveButton = () => screen.getByRole('button', { name: 'Save application settings' })

describe('Settings, the Masking block', () => {
  it('shows the stored values and saves the whole document with the changed one', async () => {
    const save = await renderSettings()
    const ratio = screen.getByLabelText(/^Clear when the context is this full/) as HTMLInputElement
    expect(ratio.value).toBe('0.6')
    expect((screen.getByLabelText('Clear old tool results') as HTMLInputElement).checked).toBe(true)
    expect(saveButton()).toHaveProperty('disabled', true)

    fireEvent.change(ratio, { target: { value: '0.75' } })
    fireEvent.click(screen.getByLabelText('Clear old tool results'))
    expect(saveButton()).toHaveProperty('disabled', false)
    fireEvent.click(saveButton())

    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0]).toEqual({
      ...settings,
      defaults: {
        ...settings.defaults,
        masking: { enabled: false, trigger_ratio: 0.75, keep_recent: 5, min_clear_tokens: 20000 },
      },
    })
  })

  it('saves a small ratio the server accepts (no floor above 0)', async () => {
    const save = await renderSettings()
    fireEvent.change(screen.getByLabelText(/^Clear when the context is this full/), { target: { value: '0.01' } })
    expect(saveButton()).toHaveProperty('disabled', false)
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.masking.trigger_ratio).toBe(0.01)
  })

  it('refuses an out-of-range value: it names it and the save stays off', async () => {
    const save = await renderSettings()
    fireEvent.change(screen.getByLabelText(/^Keep the last N results/), { target: { value: '0' } })
    expect(screen.getByText(/must be a whole number, at least 1/)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    fireEvent.click(saveButton())
    expect(save).not.toHaveBeenCalled()
  })
})
