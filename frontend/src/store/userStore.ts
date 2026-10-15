import { create } from 'zustand'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { UserSettings, UserSettingsPatch } from '../api/userTypes'
import { applyAppearance } from '../design/appearance'
import { useToastStore } from './toastStore'

/**
 * The signed-in user's settings (Phase 9, R1): appearance, the Assistant's
 * model, pins. The server is authoritative; this holds its last answer. One
 * exception, for the eyes: a new appearance applies at once, before the
 * server answers, and goes back with a toast when the server refuses it.
 */
interface UserState {
  settings: UserSettings | null
  /** True once the first `load` has ended, with the settings or without them.
   *  The canvas waits for it, so that its first fit reads the saved text size. */
  loaded: boolean
  load: () => Promise<void>
  patch: (p: UserSettingsPatch) => Promise<void>
  pin: (project: string) => Promise<void>
  unpin: (project: string) => Promise<void>
}

/** The number of the newest `patch`; only its answer changes the settings. */
let latestPatch = 0

const fail = (failure: unknown) => useToastStore.getState().push({ kind: 'error', message: errorMessage(failure) })

export const useUserStore = create<UserState>((set, get) => ({
  settings: null,
  loaded: false,

  load: async () => {
    try {
      const settings = await api.getMySettings()
      set({ settings })
      applyAppearance(settings.appearance)
    } catch (failure) {
      fail(failure)
    } finally {
      set({ loaded: true })
    }
  },

  patch: async (p) => {
    const mine = ++latestPatch
    const before = get().settings
    if (p.appearance && before) {
      applyAppearance(p.appearance)
      set({ settings: { ...before, appearance: p.appearance } })
    }
    try {
      const settings = await api.patchMySettings(p)
      // Answers can arrive in another order than the patches left. An older
      // answer must not put its settings over the newer ones.
      if (mine !== latestPatch) return
      set({ settings })
      applyAppearance(settings.appearance)
    } catch (failure) {
      if (before && mine === latestPatch) {
        set({ settings: before })
        applyAppearance(before.appearance)
      }
      fail(failure)
    }
  },

  pin: async (project) => {
    try {
      set({ settings: await api.pinProject(project) })
    } catch (failure) {
      fail(failure)
    }
  },

  unpin: async (project) => {
    try {
      set({ settings: await api.unpinProject(project) })
    } catch (failure) {
      fail(failure)
    }
  },
}))
