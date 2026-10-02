import { create } from 'zustand'

import type { XY } from '../api/types'
import type { PanelId } from '../shell/layout.ts'

/** The script a "Run" button asked to start (Phase 8C). */
export interface ScriptRequest {
  agent: string
  path: string
}

/** The Palette: a capsule on the canvas, or a panel of the shell (Palette.md). */
export type PaletteMode = 'collapsed' | 'expanded'

/**
 * What a component the shell does not render directly (a canvas node, a
 * file window, a dialog, the Palette) can ask of it:
 *
 * - Open a shell panel. `Layout.tsx` sets the opener when dockview is ready
 *   and clears it when it unmounts; until then `openPanel` does nothing.
 * - Open the Run dialog of a script. `App.tsx` shows it once, over the shell
 *   and the file windows.
 * - The Palette mode, kept with the layout (`useLayoutPersistence`).
 * - The canvas center in flow coordinates, where Enter in the Palette adds
 *   an object (R21). `Canvas.tsx` sets it while it is mounted.
 */
interface ShellState {
  opener: ((id: PanelId) => void) | null
  setOpener: (opener: ((id: PanelId) => void) | null) => void
  openPanel: (id: PanelId) => void
  runScript: ScriptRequest | null
  openRunScript: (request: ScriptRequest) => void
  closeRunScript: () => void
  paletteMode: PaletteMode
  setPaletteMode: (mode: PaletteMode) => void
  canvasCenter: (() => XY) | null
  setCanvasCenter: (center: (() => XY) | null) => void
}

export const useShellStore = create<ShellState>((set, get) => ({
  opener: null,
  setOpener: (opener) => set({ opener }),
  openPanel: (id) => get().opener?.(id),
  runScript: null,
  openRunScript: (request) => set({ runScript: request }),
  closeRunScript: () => set({ runScript: null }),
  paletteMode: 'collapsed',
  setPaletteMode: (paletteMode) => set({ paletteMode }),
  canvasCenter: null,
  setCanvasCenter: (canvasCenter) => set({ canvasCenter }),
}))
