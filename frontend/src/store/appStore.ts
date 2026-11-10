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
  /** Where the projects are on this computer, the sandbox mode and the
   *  observed Copilot version. Null until the first load succeeds: until
   *  then the "Open in VS Code" buttons are disabled, the toolbar shows no
   *  sandbox mode, and the UI acts as in sandbox mode (`selectScriptRuns`). */
  runtime: RuntimeView | null
  load: () => Promise<void>
  /** Reads the runtime view again. `copilot_version` is null until the
   *  first sandboxed start of a stage or a turn, so the project socket calls
   *  this when a run or a turn ends (`api/ws.ts`). A failed read keeps the
   *  last known runtime. */
  reloadRuntime: () => void
  setSettings: (settings: AppSettings) => void
}

/** True only in mode off, the one mode with script runs (SPEC §4, §8): the
 *  Run buttons of a script, the Run dialog and the Scripts section of
 *  Settings show only then. While the runtime loads, this is false, so that
 *  the UI shows no Run button that the server would refuse (`sandbox_mode`). */
export const selectScriptRuns = (state: AppState): boolean => state.runtime?.sandbox === false

export const useAppStore = create<AppState>((set, get) => ({
  settings: null,
  runtime: null,

  load: async () => {
    // The runtime is loaded on its own: a failure there must not keep the
    // settings from loading.
    get().reloadRuntime()
    try {
      set({ settings: await api.getAppSettings() })
    } catch {
      // The picker already reports an outage; the store keeps what the
      // server last said.
    }
  },

  reloadRuntime: () => {
    // A call that throws before it returns a promise is caught too. A failed
    // read keeps the last known runtime, as the settings keep theirs.
    void Promise.resolve()
      .then(() => api.getRuntime())
      .then((runtime) => set({ runtime }))
      .catch(() => undefined)
  },

  setSettings: (settings) => set({ settings }),
}))
