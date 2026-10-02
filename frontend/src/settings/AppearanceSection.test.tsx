import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { UserSettings } from '../api/userTypes'
import { useUserStore } from '../store/userStore'
import { AppearanceSection } from './AppearanceSection'

const USER: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  assistant_model: 'zai',
  pins: [],
}

const patch = () => vi.mocked(api.patchMySettings)

beforeEach(() => {
  useUserStore.setState({ settings: USER })
  vi.spyOn(api, 'patchMySettings').mockImplementation(async (sent) => ({
    ...USER,
    appearance: sent.appearance ?? USER.appearance,
  }))
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  for (const name of ['data-theme', 'data-accent', 'data-text-size']) document.documentElement.removeAttribute(name)
})

describe('AppearanceSection', () => {
  it('shows the stored choices: Automatic, Blue, Default', () => {
    render(<AppearanceSection />)
    const theme = screen.getByRole('radiogroup', { name: 'Appearance' })
    expect(within(theme).getByRole('radio', { name: 'Automatic' }).getAttribute('aria-checked')).toBe('true')
    const accent = screen.getByRole('radiogroup', { name: 'Accent color' })
    expect(within(accent).getAllByRole('radio').map((r) => r.getAttribute('aria-label'))).toEqual([
      'Blue',
      'Purple',
      'Pink',
      'Orange',
      'Green',
      'Graphite',
    ])
    expect(within(accent).getByRole('radio', { name: 'Blue' }).getAttribute('aria-checked')).toBe('true')
    const size = screen.getByRole('radiogroup', { name: 'Text size' })
    expect(within(size).getAllByRole('radio').map((r) => r.textContent)).toEqual(['Small', 'Default', 'Large', 'Larger'])
  })

  it('a choice is saved at once, with the whole appearance, and applied to <html>', async () => {
    render(<AppearanceSection />)
    fireEvent.click(screen.getByRole('radio', { name: 'Dark' }))
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { theme: 'dark', accent: 'blue', text_size: 'default' } })
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')

    fireEvent.click(screen.getByRole('radio', { name: 'Purple' }))
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { theme: 'dark', accent: 'purple', text_size: 'default' } })

    fireEvent.click(screen.getByRole('radio', { name: 'Larger' }))
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { theme: 'dark', accent: 'purple', text_size: 'larger' } })
    expect(document.documentElement.getAttribute('data-text-size')).toBe('larger')
  })

  it('each group is one Tab stop; the arrow keys move the choice and the focus', () => {
    render(<AppearanceSection />)
    const blue = screen.getByRole('radio', { name: 'Blue' })
    expect(blue.tabIndex).toBe(0)
    expect(screen.getByRole('radio', { name: 'Purple' }).tabIndex).toBe(-1)
    blue.focus()
    fireEvent.keyDown(blue, { key: 'ArrowLeft' })
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { theme: 'auto', accent: 'graphite', text_size: 'default' } })
    expect(document.activeElement).toBe(screen.getByRole('radio', { name: 'Graphite' }))

    const automatic = screen.getByRole('radio', { name: 'Automatic' })
    fireEvent.keyDown(automatic, { key: 'Home' })
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { theme: 'light', accent: 'graphite', text_size: 'default' } })
    expect(document.activeElement).toBe(screen.getByRole('radio', { name: 'Light' }))
  })
})
