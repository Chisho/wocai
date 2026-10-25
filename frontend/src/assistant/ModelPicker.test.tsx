import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ModelView } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useUserStore } from '../store/userStore'
import { ModelPicker } from './ModelPicker'
import { providerOf } from './provider'

const model = (label: string, base_url: string): ModelView =>
  ({ label, base_url, model: label, key_set: true, key_file: null, temperature: 0, max_tokens: 1, context_window: null, prices: null }) as ModelView

const patch = vi.fn().mockResolvedValue(undefined)

beforeEach(() => {
  patch.mockClear()
  useAppStore.setState({ models: [model('glm', 'https://api.z.ai/api/coding/paas/v4'), model('local', 'http://127.0.0.1:11434/v1')] })
  useUserStore.setState({
    settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model: 'glm', pins: [] },
    patch,
  })
})

afterEach(() => cleanup())

describe('ModelPicker', () => {
  it('names the provider by the host of the base URL (R20)', () => {
    expect(providerOf('https://api.z.ai/api/coding/paas/v4')).toBe('api.z.ai')
    expect(providerOf('not a url')).toBe('not a url')
  })

  it('lists the models with their provider and a check on the current one', () => {
    render(<ModelPicker onManageModels={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'Assistant model: glm' }))
    const current = screen.getByRole('menuitemradio', { name: /glm/ })
    expect(current.getAttribute('aria-checked')).toBe('true')
    expect(current.textContent).toContain('api.z.ai')
    expect(screen.getByRole('menuitemradio', { name: /local/ }).textContent).toContain('127.0.0.1:11434')
  })

  it("sets the user's Assistant model", () => {
    render(<ModelPicker onManageModels={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'Assistant model: glm' }))
    fireEvent.click(screen.getByRole('menuitemradio', { name: /local/ }))
    expect(patch).toHaveBeenCalledWith({ assistant_model: 'local' })
    expect(screen.queryByRole('menu')).toBeNull()
  })

  it('is disabled before the load, and says why', () => {
    useUserStore.setState({ settings: null, loaded: false, loadError: null })
    render(<ModelPicker onManageModels={() => {}} />)
    const button = screen.getByRole('button', { name: 'Assistant model: Loading…' }) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(button.textContent).toBe('Loading…')
    expect(button.title).toBe('Loading your settings…')
    fireEvent.click(button)
    expect(screen.queryByRole('menu')).toBeNull()
  })

  it('stays disabled after a failed load, and the title names the error', () => {
    useUserStore.setState({ settings: null, loaded: true, loadError: 'The server is busy' })
    render(<ModelPicker onManageModels={() => {}} />)
    const button = screen.getByRole('button', { name: 'Assistant model: Not loaded' }) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(button.textContent).toBe('Not loaded')
    expect(button.title).toBe('Your settings could not be loaded: The server is busy.')
  })

  it('a server message that ends in a full stop gets one full stop in the title', () => {
    useUserStore.setState({ settings: null, loaded: true, loadError: 'The settings file is not valid.' })
    render(<ModelPicker onManageModels={() => {}} />)
    expect((screen.getByRole('button', { name: 'Assistant model: Not loaded' }) as HTMLButtonElement).title).toBe(
      'Your settings could not be loaded: The settings file is not valid.',
    )
  })

  it('says "Choose a model" when the settings are there and no model is chosen', () => {
    useUserStore.setState({
      settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model: null, pins: [] },
    })
    render(<ModelPicker onManageModels={() => {}} />)
    expect(screen.getByRole('button', { name: 'Assistant model: none' }).textContent).toBe('Choose a model')
  })

  it('"Manage models…" opens Settings', () => {
    const onManageModels = vi.fn()
    render(<ModelPicker onManageModels={onManageModels} />)
    fireEvent.click(screen.getByRole('button', { name: 'Assistant model: glm' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Manage models…' }))
    expect(onManageModels).toHaveBeenCalled()
  })
})
