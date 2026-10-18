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
  prices: { input: 0.3, cached_input: 0.03, output: 1.2 },
  send_reasoning: false,
  reasoning_effort: null,
}

afterEach(cleanup)

function renderEdit(initial: ModelView = STORED) {
  const onSubmit = vi.fn<(payload: ModelPayload) => Promise<void>>(async () => {})
  render(<ModelForm mode="edit" initial={initial} onSubmit={onSubmit} onCancel={() => {}} />)
  const submit = () => fireEvent.submit(screen.getByRole('button', { name: 'Save changes' }).closest('form') as HTMLFormElement)
  return { onSubmit, submit }
}

const field = (label: RegExp) => screen.getByLabelText(label) as HTMLInputElement

describe('ModelForm, the context window field', () => {
  it('names a value that is not a number and does not save it (not a silent null)', () => {
    const { onSubmit, submit } = renderEdit()
    fireEvent.change(field(/^Context window/), { target: { value: '32k' } })
    expect(field(/^Context window/).value).toBe('32k')
    expect(screen.getByText(/Context window must be a whole number/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Save changes' })).toHaveProperty('disabled', true)
    submit()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('sends a whole number that is typed', async () => {
    const { onSubmit, submit } = renderEdit()
    fireEvent.change(field(/^Context window/), { target: { value: '32768' } })
    submit()
    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ context_window: 32768 })
  })
})

describe('ModelForm, the reasoning fields (CR-014)', () => {
  it.each(['High', 'a b', 'abcdefghijklmnopq'])('names the field for the effort %j and blocks Save', (value) => {
    const { onSubmit, submit } = renderEdit()
    fireEvent.change(field(/^Reasoning effort/), { target: { value } })
    expect(screen.getByText(/Reasoning effort must be one word/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Save changes' })).toHaveProperty('disabled', true)
    submit()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('sends the checkbox and the effort that are set', async () => {
    const { onSubmit, submit } = renderEdit()
    const box = field(/^Send the model's reasoning back/)
    expect(box.checked).toBe(false)
    fireEvent.click(box)
    expect(box.checked).toBe(true)
    fireEvent.change(field(/^Reasoning effort/), { target: { value: 'high' } })
    submit()
    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ send_reasoning: true, reasoning_effort: 'high' })
  })

  it('describes the checkbox and the effort field with their hints', () => {
    renderEdit()
    const described = (input: HTMLElement) =>
      (input.getAttribute('aria-describedby') ?? '').split(' ').map((id) => document.getElementById(id)?.textContent)
    expect(described(field(/^Send the model's reasoning back/)).join('')).toMatch(/Turn this on if the provider asks for it/)
    expect(described(field(/^Reasoning effort/)).join('')).toMatch(/If you leave this empty, Wocai sends nothing/)
    expect(field(/^Reasoning effort/).placeholder).toBe('')
  })

  it('sends send_reasoning false when the stored box is unchecked', async () => {
    const { onSubmit, submit } = renderEdit({ ...STORED, send_reasoning: true })
    fireEvent.click(field(/^Send the model's reasoning back/))
    submit()
    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0].send_reasoning).toBe(false)
  })

  it('shows the stored values and clears the effort with a null when blank', async () => {
    const { onSubmit, submit } = renderEdit({ ...STORED, send_reasoning: true, reasoning_effort: 'max' })
    expect(field(/^Send the model's reasoning back/).checked).toBe(true)
    expect(field(/^Reasoning effort/).value).toBe('max')
    fireEvent.change(field(/^Reasoning effort/), { target: { value: '' } })
    submit()
    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ send_reasoning: true, reasoning_effort: null })
  })
})

describe('ModelForm, the prices (R3)', () => {
  it('shows the stored prices', () => {
    renderEdit()
    expect(field(/^Input price/).value).toBe('0.3')
    expect(field(/^Cached input price/).value).toBe('0.03')
    expect(field(/^Output price/).value).toBe('1.2')
  })

  it('sends the prices as numbers; a blank cached price is null', async () => {
    const { onSubmit, submit } = renderEdit()
    fireEvent.change(field(/^Input price/), { target: { value: '0.5' } })
    fireEvent.change(field(/^Cached input price/), { target: { value: '' } })
    submit()
    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0].prices).toEqual({ input: 0.5, cached_input: null, output: 1.2 })
  })

  it('clears the stored prices when all three fields are blank', async () => {
    const { onSubmit, submit } = renderEdit()
    for (const label of [/^Input price/, /^Cached input price/, /^Output price/]) {
      fireEvent.change(field(label), { target: { value: '' } })
    }
    submit()
    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0].prices).toBeNull()
  })

  it('names a half-filled set of prices and does not save it', () => {
    const { onSubmit, submit } = renderEdit()
    fireEvent.change(field(/^Output price/), { target: { value: '' } })
    expect(screen.getByText(/Give the input and the output price/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Save changes' })).toHaveProperty('disabled', true)
    submit()
    expect(onSubmit).not.toHaveBeenCalled()
  })
})

describe('ModelForm, the context window hint', () => {
  it('the context-window hint names masking and compaction', () => {
    renderEdit()
    expect(
      screen.getByText(/Set this for a model with a small window, or masking and compaction start too late\./),
    ).toBeTruthy()
  })
})
