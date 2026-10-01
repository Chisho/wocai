import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { UserSettings } from '../api/userTypes'
import { applyAppearance } from '../design/appearance'
import { useToastStore } from './toastStore'
import { useUserStore } from './userStore'

const USER: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  assistant_model: 'zai',
  pins: [],
}
const root = document.documentElement

beforeEach(() => {
  useUserStore.setState({ settings: null, loaded: false })
  useToastStore.getState().reset()
})

afterEach(() => {
  vi.restoreAllMocks()
  for (const name of ['data-theme', 'data-accent', 'data-text-size']) root.removeAttribute(name)
})

describe('userStore', () => {
  it('loads the settings and applies the appearance to <html>', async () => {
    vi.spyOn(api, 'getMySettings').mockResolvedValue({
      ...USER,
      appearance: { theme: 'dark', accent: 'purple', text_size: 'large' },
    })
    await useUserStore.getState().load()
    expect(useUserStore.getState().settings?.assistant_model).toBe('zai')
    expect(useUserStore.getState().loaded).toBe(true)
    expect(root.getAttribute('data-theme')).toBe('dark')
    expect(root.getAttribute('data-accent')).toBe('purple')
    expect(root.getAttribute('data-text-size')).toBe('large')
  })

  it('a failed load keeps no settings, says why in a toast, and still counts as loaded', async () => {
    vi.spyOn(api, 'getMySettings').mockRejectedValue(new ApiError(500, 'invalid_settings', 'The settings file is not valid.'))
    await useUserStore.getState().load()
    expect(useUserStore.getState().settings).toBeNull()
    expect(useUserStore.getState().loaded).toBe(true)
    expect(useToastStore.getState().toasts.map((t) => t.message)).toEqual(['The settings file is not valid.'])
  })

  it('applies a new appearance at once, before the server answers', async () => {
    useUserStore.setState({ settings: USER })
    const next = { theme: 'light', accent: 'green', text_size: 'small' } as const
    let answer: (value: UserSettings) => void = () => {}
    const patch = vi
      .spyOn(api, 'patchMySettings')
      .mockImplementation(() => new Promise<UserSettings>((resolve) => (answer = resolve)))
    const done = useUserStore.getState().patch({ appearance: next })
    expect(root.getAttribute('data-accent')).toBe('green')
    expect(root.getAttribute('data-theme')).toBe('light')
    expect(useUserStore.getState().settings?.appearance).toEqual(next)
    answer({ ...USER, appearance: next })
    await done
    expect(patch).toHaveBeenCalledWith({ appearance: next })
    expect(useUserStore.getState().settings).toEqual({ ...USER, appearance: next })
  })

  it('puts the old appearance back, and says why, when the server refuses', async () => {
    useUserStore.setState({ settings: USER })
    applyAppearance(USER.appearance)
    vi.spyOn(api, 'patchMySettings').mockRejectedValue(new ApiError(500, 'internal', 'The settings were not saved.'))
    await useUserStore.getState().patch({ appearance: { theme: 'dark', accent: 'pink', text_size: 'larger' } })
    expect(useUserStore.getState().settings).toEqual(USER)
    expect(root.hasAttribute('data-theme')).toBe(false)
    expect(root.getAttribute('data-accent')).toBe('blue')
    expect(root.getAttribute('data-text-size')).toBe('default')
    expect(useToastStore.getState().toasts.map((t) => t.message)).toEqual(['The settings were not saved.'])
  })

  it('sends only the Assistant model when that is what changes, and keeps the answer', async () => {
    useUserStore.setState({ settings: USER })
    const patch = vi.spyOn(api, 'patchMySettings').mockResolvedValue({ ...USER, assistant_model: null })
    await useUserStore.getState().patch({ assistant_model: null })
    expect(patch).toHaveBeenCalledWith({ assistant_model: null })
    expect(useUserStore.getState().settings?.assistant_model).toBeNull()
  })

  it('pins and unpins through the server, and keeps its answer', async () => {
    useUserStore.setState({ settings: USER })
    vi.spyOn(api, 'pinProject').mockResolvedValue({ ...USER, pins: ['demo'] })
    vi.spyOn(api, 'unpinProject').mockResolvedValue(USER)
    await useUserStore.getState().pin('demo')
    expect(api.pinProject).toHaveBeenCalledWith('demo')
    expect(useUserStore.getState().settings?.pins).toEqual(['demo'])
    await useUserStore.getState().unpin('demo')
    expect(api.unpinProject).toHaveBeenCalledWith('demo')
    expect(useUserStore.getState().settings?.pins).toEqual([])
  })
})
