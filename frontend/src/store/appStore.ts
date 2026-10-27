import { create } from 'zustand'

import { api } from '../api/client'
import type { AppSettings, RuntimeView } from '../api/runTypes'

/**
 * The app settings and the runtime, loaded once and shared: the Settings
 * screen, the agent pane, the history panel's footer (BUG-016) and every
 * "Open in VS Code" button read here instead of each fetching for itself.
 * The server is authoritative: this holds the last response, never a draft
 * — Settings keeps its own draft and writes the saved response back through
 * `setSettings`.
 */
interface AppState {
  settings: AppSettings | null
  /** Where the projects are on this computer. Null until the first load
   *  succeeds: until then only the "Open in VS Code" buttons are disabled. */
  runtime: RuntimeView | null
  load: () => Promise<void>
  setSettings: (settings: AppSettings) => void
}

export const useAppStore = create<AppState>((set) => ({
  settings: null,
  runtime: null,

  load: async () => {
    // The runtime is loaded on its own: a failure there — including a call
    // that throws before it returns a promise — must not keep the settings
    // from loading. A failed reload keeps the last known runtime, as the
    // settings keep theirs.
    void Promise.resolve()
      .then(() => api.getRuntime())
      .then((runtime) => set({ runtime }))
      .catch(() => undefined)
    try {
      set({ settings: await api.getAppSettings() })
    } catch {
      // The picker already reports an outage; the store keeps what the
      // server last said.
    }
  },

  setSettings: (settings) => set({ settings }),
}))
