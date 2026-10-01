import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ModelPayload, ModelView } from '../api/runTypes'
import { ModelForm } from './ModelForm.tsx'

const STORED: ModelView = {
  label: 'glm',
  base_url: 'https://api.z.ai/api/paas/v4',
  model: 'GLM-5.3-Flash',
  key_set: true,
  key_file: null,
  temperature: 0.2,
  max_tokens: 4096,
  context_window: 128000,
  prices: null,
}

afterEach(cleanup)

describe('ModelForm, the context window field', () => {
  it('names a value that is not a number and does not save it (not a silent null)', () => {
    const onSubmit = vi.fn<(payload: ModelPayload) => Promise<void>>(async () => {})
    render(<ModelForm mode="edit" initial={STORED} onSubmit={onSubmit} onCancel={() => {}} />)
    const field = screen.getByLabelText(/^Context window/) as HTMLInputElement

    fireEvent.change(field, { target: { value: '32k' } })

    expect(field.value).toBe('32k')
    expect(screen.getByText(/Context window must be a whole number/)).toBeTruthy()
    const save = screen.getByRole('button', { name: 'Save changes' })
    expect(save).toHaveProperty('disabled', true)
    fireEvent.submit(save.closest('form') as HTMLFormElement)
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('sends a whole number that is typed', async () => {
    const onSubmit = vi.fn<(payload: ModelPayload) => Promise<void>>(async () => {})
    render(<ModelForm mode="edit" initial={STORED} onSubmit={onSubmit} onCancel={() => {}} />)

    fireEvent.change(screen.getByLabelText(/^Context window/), { target: { value: '32768' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Save changes' }).closest('form') as HTMLFormElement)

    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ context_window: 32768 })
  })
})
