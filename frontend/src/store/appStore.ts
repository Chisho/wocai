import { create } from 'zustand'

import { api } from '../api/client'
import type { AppSettings, ModelView, RuntimeView } from '../api/runTypes'

/**
 * The app settings, the model list and the runtime, loaded once and shared:
 * the setup flow, the Settings screen, the agent pane, the history panel's
 * footer (BUG-016) and every "Open in VS Code" button read here instead of
 * each fetching for itself. The server is authoritative: this holds the last
 * response, never a draft — Settings keeps its own draft and writes the
 * saved response back through `setSettings`.
 */
interface AppState {
  settings: AppSettings | null
  models: ModelView[]
  /** Where the app runs (Phase 8A). Null until the first load succeeds:
   *  until then only the "Open in VS Code" buttons are disabled. */
  runtime: RuntimeView | null
  /** True once a load has completed at least once, even when a later one fails. */
  loaded: boolean
  load: () => Promise<void>
  setSettings: (settings: AppSettings) => void
  reloadModels: () => Promise<void>
}

export const useAppStore = create<AppState>((set) => ({
  settings: null,
  models: [],
  runtime: null,
  loaded: false,

  load: async () => {
    // The runtime is loaded on its own: a failure there — including a call
    // that throws before it returns a promise — must not keep the settings
    // and the models from loading. A failed reload keeps the last known
    // runtime, as the settings and the models keep theirs.
    void Promise.resolve()
      .then(() => api.getRuntime())
      .then((runtime) => set({ runtime }))
      .catch(() => undefined)
    try {
      const [settings, models] = await Promise.all([api.getAppSettings(), api.listModels()])
      set({ settings, models: models.models, loaded: true })
    } catch {
      // The picker and the first-run bar already report an outage; the
      // store keeps what the server last said.
      set((state) => ({ loaded: state.loaded || state.settings !== null }))
    }
  },

  setSettings: (settings) => set({ settings }),

  reloadModels: async () => {
    const models = await api.listModels()
    set({ models: models.models })
  },
}))
