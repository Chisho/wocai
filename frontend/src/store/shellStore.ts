import { create } from 'zustand'

import type { PanelId } from '../shell/layout.ts'

/** The script a "Run" button asked to start (Phase 8C). */
export interface ScriptRequest {
  agent: string
  path: string
}

/**
 * Two things a component the shell does not render directly (a canvas
 * node, a file window, a dialog) can ask of it:
 *
 * - Open a shell panel. `Layout.tsx` sets the opener when dockview is
 *   ready and clears it when it unmounts; until then `openPanel` does
 *   nothing.
 * - Open the Run dialog of a script. `App.tsx` shows it once, over the
 *   shell and the file windows: a dialog inside a canvas node would move
 *   with the canvas's zoom, and its events would reach the node.
 */
interface ShellState {
  opener: ((id: PanelId) => void) | null
  setOpener: (opener: ((id: PanelId) => void) | null) => void
  openPanel: (id: PanelId) => void
  runScript: ScriptRequest | null
  openRunScript: (request: ScriptRequest) => void
  closeRunScript: () => void
}

export const useShellStore = create<ShellState>((set, get) => ({
  opener: null,
  setOpener: (opener) => set({ opener }),
  openPanel: (id) => get().opener?.(id),
  runScript: null,
  openRunScript: (request) => set({ runScript: request }),
  closeRunScript: () => set({ runScript: null }),
}))
