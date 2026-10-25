import { create } from 'zustand'
import { useShallow } from 'zustand/react/shallow'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { UserSettings, UserSettingsPatch } from '../api/userTypes'
import { applyAppearance } from '../design/appearance'
import { useToastStore } from './toastStore'

/**
 * The user's settings (Phase 9, R1): appearance, the Assistant's
 * model, pins. The server is authoritative; this holds its last answer. One
 * exception, for the eyes: a new appearance applies at once, before the
 * server answers, and goes back with a toast when the server refuses it.
 */
interface UserState {
  settings: UserSettings | null
  /** The last answer of the server. `settings` can be ahead of it by one
   *  appearance that is on its way; a failure goes back to this copy. */
  confirmed: UserSettings | null
  /** True once the first `load` has ended, with the settings or without them.
   *  The canvas waits for it, so that its first fit reads the saved text size. */
  loaded: boolean
  /** True while a `load` runs, the first one or a retry. */
  loading: boolean
  /** The words of the last failed `load`; null after a load that worked. */
  loadError: string | null
  load: () => Promise<void>
  patch: (p: UserSettingsPatch) => Promise<void>
  pin: (project: string) => Promise<void>
  unpin: (project: string) => Promise<void>
}

/** The number of the newest action (`patch`, `pin`, `unpin`). Answers can
 *  arrive in another order than the requests left: only the answer, or the
 *  failure, of the newest action changes what the screen shows. */
let latestAction = 0

const fail = (failure: unknown) => useToastStore.getState().push({ kind: 'error', message: errorMessage(failure) })

export const useUserStore = create<UserState>((set, get) => {
  /** An answer of the server is always the new `confirmed` copy; the screen
   *  follows it only when no newer action has started. */
  const answered = (mine: number, settings: UserSettings) => {
    set({ confirmed: settings })
    if (mine !== latestAction) return
    set({ settings })
    applyAppearance(settings.appearance)
  }
  /** A failure of the newest patch puts the screen back on the last answer
   *  of the server; the failure of an older one only says why. */
  const failed = (mine: number, failure: unknown) => {
    const { confirmed } = get()
    if (mine === latestAction && confirmed) {
      set({ settings: confirmed })
      applyAppearance(confirmed.appearance)
    }
    fail(failure)
  }

  return {
    settings: null,
    confirmed: null,
    loaded: false,
    loading: false,
    loadError: null,

    load: async () => {
      set({ loading: true })
      try {
        const settings = await api.getMySettings()
        set({ settings, confirmed: settings, loadError: null })
        applyAppearance(settings.appearance)
      } catch (failure) {
        set({ loadError: errorMessage(failure) })
        fail(failure)
      } finally {
        set({ loaded: true, loading: false })
      }
    },

    patch: async (p) => {
      // Before the load, the screen shows defaults. A patch built on them
      // would replace the saved appearance on the server (BUG-045).
      const before = get().settings
      if (before === null) {
        useToastStore.getState().push({ kind: 'error', message: 'Your settings have not loaded yet.' })
        return
      }
      const mine = ++latestAction
      if (p.appearance) {
        applyAppearance(p.appearance)
        set({ settings: { ...before, appearance: p.appearance } })
      }
      try {
        answered(mine, await api.patchMySettings(p))
      } catch (failure) {
        failed(mine, failure)
      }
    },

    pin: async (project) => {
      const mine = ++latestAction
      try {
        answered(mine, await api.pinProject(project))
      } catch (failure) {
        fail(failure)
      }
    },

    unpin: async (project) => {
      const mine = ++latestAction
      try {
        answered(mine, await api.unpinProject(project))
      } catch (failure) {
        fail(failure)
      }
    },
  }
})

/** What a control that changes the user's settings needs to know: it works
 *  only when the settings are there (`ready`); `error` is why they are not,
 *  after a failed load. */
export function useUserSettingsReady(): { ready: boolean; loading: boolean; error: string | null } {
  return useUserStore(
    useShallow((s) => ({ ready: s.settings !== null, loading: s.loading, error: s.loadError })),
  )
}
