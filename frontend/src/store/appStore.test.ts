import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api/client', () => ({
  api: {
    getAppSettings: vi.fn(),
    listModels: vi.fn(),
    getRuntime: vi.fn(),
  },
}))

import { api } from '../api/client'
import { useAppStore } from './appStore'

describe('appStore', () => {
  beforeEach(() => {
    useAppStore.setState({ settings: null, models: [], runtime: null, loaded: false })
    vi.mocked(api.getAppSettings).mockResolvedValue({ version: 1, assistant_model: null, defaults: {} as never })
    vi.mocked(api.listModels).mockResolvedValue({ models: [] })
    vi.mocked(api.getRuntime).mockResolvedValue({ container_name: 'wocai', projects_root: '/data/projects' })
  })

  it('loads settings and models together and marks itself loaded', async () => {
    await useAppStore.getState().load()
    expect(useAppStore.getState().loaded).toBe(true)
    expect(useAppStore.getState().settings?.assistant_model).toBeNull()
  })

  it('stays loaded with the last known state when a reload fails', async () => {
    await useAppStore.getState().load()
    vi.mocked(api.getAppSettings).mockRejectedValue(new Error('down'))
    await useAppStore.getState().load()
    expect(useAppStore.getState().loaded).toBe(true)
    expect(useAppStore.getState().settings).not.toBeNull()
  })

  it('loads the runtime beside the settings', async () => {
    await useAppStore.getState().load()
    await vi.waitFor(() =>
      expect(useAppStore.getState().runtime).toEqual({ container_name: 'wocai', projects_root: '/data/projects' }),
    )
  })

  it('still loads settings and models when the runtime call fails', async () => {
    vi.mocked(api.getAppSettings).mockResolvedValue({ version: 1, assistant_model: 'm', defaults: {} as never })
    vi.mocked(api.getRuntime).mockRejectedValue(new Error('down'))
    await useAppStore.getState().load()
    expect(useAppStore.getState().settings?.assistant_model).toBe('m')
    expect(useAppStore.getState().loaded).toBe(true)
    await vi.waitFor(() => expect(vi.mocked(api.getRuntime)).toHaveBeenCalled())
    expect(useAppStore.getState().runtime).toBeNull()
  })

  it('keeps the last known runtime when a later reload of it fails', async () => {
    vi.mocked(api.getRuntime).mockClear()
    await useAppStore.getState().load()
    await vi.waitFor(() => expect(useAppStore.getState().runtime).not.toBeNull())
    vi.mocked(api.getRuntime).mockRejectedValue(new Error('down'))
    await useAppStore.getState().load()
    await vi.waitFor(() => expect(vi.mocked(api.getRuntime)).toHaveBeenCalledTimes(2))
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(useAppStore.getState().runtime).toEqual({ container_name: 'wocai', projects_root: '/data/projects' })
  })

  it('still loads when the api has no getRuntime at all (a test double elsewhere)', async () => {
    const saved = api.getRuntime
    ;(api as { getRuntime?: unknown }).getRuntime = undefined
    try {
      await useAppStore.getState().load()
      expect(useAppStore.getState().loaded).toBe(true)
    } finally {
      ;(api as { getRuntime?: unknown }).getRuntime = saved
    }
  })
})
