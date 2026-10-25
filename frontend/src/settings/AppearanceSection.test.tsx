import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { UserSettings } from '../api/userTypes'
import { useToastStore } from '../store/toastStore'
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
  useUserStore.setState({ settings: USER, loaded: true, loadError: null })
  useToastStore.getState().reset()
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

  it('the appearance controls are disabled before the load and a click sends nothing', () => {
    useUserStore.setState({ settings: null, loaded: false })
    render(<AppearanceSection />)
    expect(screen.getByText('Loading your settings…')).toBeTruthy()
    const radios = screen.getAllByRole('radio') as HTMLButtonElement[]
    expect(radios).toHaveLength(13)
    expect(radios.every((radio) => radio.disabled)).toBe(true)
    fireEvent.click(screen.getByRole('radio', { name: 'Dark' }))
    fireEvent.click(screen.getByRole('radio', { name: 'Purple' }))
    fireEvent.keyDown(screen.getByRole('radio', { name: 'Blue' }), { key: 'ArrowRight' })
    fireEvent.keyDown(screen.getByRole('radio', { name: 'Default' }), { key: 'ArrowRight' })
    expect(patch()).not.toHaveBeenCalled()
    // The components stop it themselves: the store guard would push a toast.
    expect(useToastStore.getState().toasts).toEqual([])
  })

  it('after the load a choice sends the saved values plus the change', async () => {
    const saved = { theme: 'dark', accent: 'green', text_size: 'large' } as const
    vi.spyOn(api, 'getMySettings').mockResolvedValue({ ...USER, appearance: saved })
    useUserStore.setState({ settings: null, loaded: false })
    render(<AppearanceSection />)
    await act(() => useUserStore.getState().load())
    expect(screen.queryByText('Loading your settings…')).toBeNull()
    expect(screen.getByRole('status').textContent).toBe('')
    fireEvent.click(screen.getByRole('radio', { name: 'Pink' }))
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { ...saved, accent: 'pink' } })
  })

  it('a failed load shows the error and Try again loads again', async () => {
    const load = vi
      .spyOn(api, 'getMySettings')
      .mockRejectedValueOnce(new ApiError(500, 'internal', 'The server is busy'))
      .mockResolvedValueOnce(USER)
    useUserStore.setState({ settings: null, loaded: false })
    render(<AppearanceSection />)
    await act(() => useUserStore.getState().load())
    expect(screen.getByText('Your settings could not be loaded: The server is busy.')).toBeTruthy()
    expect((screen.getByRole('radio', { name: 'Dark' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await vi.waitFor(() => expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull())
    expect(load).toHaveBeenCalledTimes(2)
    expect((screen.getByRole('radio', { name: 'Dark' }) as HTMLButtonElement).disabled).toBe(false)
  })

  it('keeps the live region mounted, so that the change of its text is announced', async () => {
    useUserStore.setState({ settings: null, loaded: false })
    render(<AppearanceSection />)
    const region = screen.getByRole('status')
    expect(region.textContent).toBe('Loading your settings…')
    vi.spyOn(api, 'getMySettings').mockResolvedValue(USER)
    await act(() => useUserStore.getState().load())
    expect(screen.getByRole('status')).toBe(region)
    expect(region.textContent).toBe('')
  })

  it('shows a server message that ends in a full stop with one full stop', async () => {
    vi.spyOn(api, 'getMySettings').mockRejectedValue(new ApiError(500, 'invalid_settings', 'The settings file is not valid.'))
    useUserStore.setState({ settings: null, loaded: false })
    render(<AppearanceSection />)
    await act(() => useUserStore.getState().load())
    expect(screen.getByRole('status').textContent).toBe('Your settings could not be loaded: The settings file is not valid.')
  })

  it('Try again is off while the retry runs, and the old error stays', async () => {
    let answer: (value: UserSettings) => void = () => {}
    vi.spyOn(api, 'getMySettings')
      .mockRejectedValueOnce(new ApiError(500, 'internal', 'The server is busy'))
      .mockImplementationOnce(() => new Promise<UserSettings>((resolve) => (answer = resolve)))
    useUserStore.setState({ settings: null, loaded: false })
    render(<AppearanceSection />)
    await act(() => useUserStore.getState().load())
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    const retry = screen.getByRole('button', { name: 'Try again' }) as HTMLButtonElement
    expect(retry.disabled).toBe(true)
    expect(screen.getByText('Your settings could not be loaded: The server is busy.')).toBeTruthy()
    await act(async () => answer(USER))
    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
  })
})
