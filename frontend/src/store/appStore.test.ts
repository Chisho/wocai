import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api/client', () => ({
  api: {
    getAppSettings: vi.fn(),
    listModels: vi.fn(),
  },
}))

import { api } from '../api/client'
import { useAppStore } from './appStore'

describe('appStore', () => {
  beforeEach(() => {
    useAppStore.setState({ settings: null, models: [], loaded: false })
    vi.mocked(api.getAppSettings).mockResolvedValue({ version: 1, assistant_model: null, host_projects_path: null, defaults: {} as never })
    vi.mocked(api.listModels).mockResolvedValue({ models: [] })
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
})
