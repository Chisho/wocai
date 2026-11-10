import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api/client', () => ({
  api: {
    getAppSettings: vi.fn(),
    getRuntime: vi.fn(),
  },
}))

import { api } from '../api/client'
import { selectScriptRuns, useAppStore } from './appStore'

const RUNTIME = { projects_root: 'D:\\Wocai\\projects', sandbox: true, copilot_version: null }

describe('appStore', () => {
  beforeEach(() => {
    useAppStore.setState({ settings: null, runtime: null })
    vi.mocked(api.getAppSettings).mockResolvedValue({ version: 1, defaults: {} as never })
    vi.mocked(api.getRuntime).mockResolvedValue(RUNTIME)
  })

  it('loads the settings', async () => {
    await useAppStore.getState().load()
    expect(useAppStore.getState().settings?.version).toBe(1)
  })

  it('keeps the last known settings when a reload fails', async () => {
    await useAppStore.getState().load()
    vi.mocked(api.getAppSettings).mockRejectedValue(new Error('down'))
    await useAppStore.getState().load()
    expect(useAppStore.getState().settings).not.toBeNull()
  })

  it('loads the runtime beside the settings', async () => {
    await useAppStore.getState().load()
    await vi.waitFor(() => expect(useAppStore.getState().runtime).toEqual(RUNTIME))
  })

  it('still loads the settings when the runtime call fails', async () => {
    vi.mocked(api.getRuntime).mockRejectedValue(new Error('down'))
    await useAppStore.getState().load()
    expect(useAppStore.getState().settings?.version).toBe(1)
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
    expect(useAppStore.getState().runtime).toEqual(RUNTIME)
  })

  it('reads the runtime again on reloadRuntime, and keeps it when that read fails', async () => {
    await useAppStore.getState().load()
    await vi.waitFor(() => expect(useAppStore.getState().runtime).toEqual(RUNTIME))
    vi.mocked(api.getRuntime).mockResolvedValue({ ...RUNTIME, copilot_version: '1.0.4' })
    useAppStore.getState().reloadRuntime()
    await vi.waitFor(() => expect(useAppStore.getState().runtime?.copilot_version).toBe('1.0.4'))
    vi.mocked(api.getRuntime).mockRejectedValue(new Error('down'))
    useAppStore.getState().reloadRuntime()
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(useAppStore.getState().runtime?.copilot_version).toBe('1.0.4')
  })

  it('has script runs in mode off only, and not while the runtime loads', () => {
    const scriptRuns = (runtime: typeof RUNTIME | null) => selectScriptRuns({ ...useAppStore.getState(), runtime })
    expect(scriptRuns(null)).toBe(false)
    expect(scriptRuns(RUNTIME)).toBe(false)
    expect(scriptRuns({ ...RUNTIME, sandbox: false })).toBe(true)
  })

  it('still loads when the api has no getRuntime at all (a test double elsewhere)', async () => {
    const saved = api.getRuntime
    ;(api as { getRuntime?: unknown }).getRuntime = undefined
    try {
      await useAppStore.getState().load()
      expect(useAppStore.getState().settings?.version).toBe(1)
    } finally {
      ;(api as { getRuntime?: unknown }).getRuntime = saved
    }
  })
})
