import { create } from 'zustand'

import type { XY } from '../api/types'

export interface WindowSize {
  width: number
  height: number
}

export interface FileWindowState {
  path: string
  position: XY
  size: WindowSize
  /** Stacking order: the highest `z` paints on top. A plain counter, not an
   *  ordered array — `focus`/`open`/`restore` all just hand out the next
   *  value, so bringing one window to the front never has to touch the
   *  others. */
  z: number
  minimized: boolean
  /** The editor holds text it has not saved (D8: "unsaved edits ask before
   *  close"). The window reports it on every change of state, so anything
   *  that would unmount every window at once — leaving the project, closing
   *  the tab — can ask first without reaching into a window's own refs. */
  dirty: boolean
}

const DEFAULT_SIZE: WindowSize = { width: 720, height: 540 }
/** How far each newly opened window is offset from the last (D8: "large,
 *  cascaded"). */
const CASCADE_STEP = 28
/** Wraps the cascade back to the corner so the 11th window does not walk
 *  itself off the visible viewport on a long session. */
const CASCADE_SLOTS = 10
const CASCADE_ORIGIN = 40

export interface Viewport {
  width: number
  height: number
}

/** jsdom (and a real, but tiny, window) still reports *something* for both —
 *  this only guards the pathological zero case, which would clamp every
 *  window to the same single point. */
function viewport(): Viewport {
  const width = typeof window !== 'undefined' && window.innerWidth > 0 ? window.innerWidth : 1280
  const height = typeof window !== 'undefined' && window.innerHeight > 0 ? window.innerHeight : 800
  return { width, height }
}

/**
 * Clamps one window's position/size so the whole box — not just its top-left
 * corner — stays inside `viewport`: the size only ever shrinks to fit (never
 * grows past whatever it already was), then the position is confined to the
 * range that keeps that (possibly shrunk) box fully on screen. Shared by
 * `nextGeometry` below (a freshly opened window) and `clampAll` (every
 * already-open one, reacting to the browser window itself shrinking — fix
 * round 1, Important 3: `bounds="window"` on the `Rnd` only constrains a
 * drag/resize gesture in progress, never a window already sitting somewhere
 * a shrunk viewport no longer covers).
 */
export function clampGeometry(
  geometry: { position: XY; size: WindowSize },
  viewport: Viewport,
): { position: XY; size: WindowSize } {
  const width = Math.min(geometry.size.width, viewport.width)
  const height = Math.min(geometry.size.height, viewport.height)
  const x = Math.min(Math.max(geometry.position.x, 0), Math.max(0, viewport.width - width))
  const y = Math.min(Math.max(geometry.position.y, 0), Math.max(0, viewport.height - height))
  return { position: { x, y }, size: { width, height } }
}

/**
 * Where a freshly opened window lands (D8: "a sensible default size/position
 * — large, cascaded, clamped into the viewport"): cascaded off however many
 * windows are already open, then run through `clampGeometry` so it lands
 * fully on screen even on a small viewport. Exported for its own test
 * coverage; `open` below is its only caller.
 */
export function nextGeometry(openCount: number): { position: XY; size: WindowSize } {
  const step = openCount % CASCADE_SLOTS
  const position = { x: CASCADE_ORIGIN + step * CASCADE_STEP, y: CASCADE_ORIGIN + step * CASCADE_STEP }
  return clampGeometry({ position, size: DEFAULT_SIZE }, viewport())
}

interface WindowStoreState {
  /** Keyed by project-relative path — D8's "one window per path": opening an
   *  already-open path can never create a second entry. */
  windows: Record<string, FileWindowState>
  nextZ: number
  /** Opens `path`, or brings its existing window to the front and un-minimizes
   *  it if one is already open. */
  open: (path: string) => void
  focus: (path: string) => void
  move: (path: string, position: XY) => void
  resize: (path: string, size: WindowSize, position?: XY) => void
  minimize: (path: string) => void
  restore: (path: string) => void
  close: (path: string) => void
  setDirty: (path: string, dirty: boolean) => void
  /** Re-clamps every window into a (possibly shrunk) viewport (fix round 1,
   *  Important 3) — `WindowLayer` calls this from a throttled `resize`
   *  listener so a title bar can never end up permanently unreachable. A
   *  no-op `set` (same object reference) when nothing actually needed to
   *  move, so a resize that doesn't affect any window triggers no re-render. */
  clampAll: (viewport: Viewport) => void
  /** Session state only (D8): dropped wholesale on a project switch, never
   *  persisted — a reload or a different project starts with no windows. */
  reset: () => void
}

export const useWindowStore = create<WindowStoreState>((set) => ({
  windows: {},
  nextZ: 1,

  open: (path) =>
    set((state) => {
      const existing = state.windows[path]
      const z = state.nextZ
      if (existing) {
        return { nextZ: z + 1, windows: { ...state.windows, [path]: { ...existing, minimized: false, z } } }
      }
      const { position, size } = nextGeometry(Object.keys(state.windows).length)
      return {
        nextZ: z + 1,
        windows: { ...state.windows, [path]: { path, position, size, z, minimized: false, dirty: false } },
      }
    }),

  focus: (path) =>
    set((state) => {
      const existing = state.windows[path]
      if (!existing) return state
      const z = state.nextZ
      return { nextZ: z + 1, windows: { ...state.windows, [path]: { ...existing, z } } }
    }),

  move: (path, position) =>
    set((state) => {
      const existing = state.windows[path]
      if (!existing) return state
      return { windows: { ...state.windows, [path]: { ...existing, position } } }
    }),

  resize: (path, size, position) =>
    set((state) => {
      const existing = state.windows[path]
      if (!existing) return state
      return {
        windows: { ...state.windows, [path]: { ...existing, size, position: position ?? existing.position } },
      }
    }),

  minimize: (path) =>
    set((state) => {
      const existing = state.windows[path]
      if (!existing) return state
      return { windows: { ...state.windows, [path]: { ...existing, minimized: true } } }
    }),

  restore: (path) =>
    set((state) => {
      const existing = state.windows[path]
      if (!existing) return state
      const z = state.nextZ
      return { nextZ: z + 1, windows: { ...state.windows, [path]: { ...existing, minimized: false, z } } }
    }),

  close: (path) =>
    set((state) => {
      if (!(path in state.windows)) return state
      const { [path]: _dropped, ...rest } = state.windows
      return { windows: rest }
    }),

  // A no-op `set` (same state) when the flag already holds: the editor
  // reports on every keystroke, and only a change of state should render.
  setDirty: (path, dirty) =>
    set((state) => {
      const existing = state.windows[path]
      if (!existing || existing.dirty === dirty) return state
      return { windows: { ...state.windows, [path]: { ...existing, dirty } } }
    }),

  clampAll: (viewport) =>
    set((state) => {
      let changed = false
      const windows: Record<string, FileWindowState> = {}
      for (const [path, win] of Object.entries(state.windows)) {
        const { position, size } = clampGeometry(win, viewport)
        if (position.x !== win.position.x || position.y !== win.position.y || size.width !== win.size.width || size.height !== win.size.height) {
          changed = true
          windows[path] = { ...win, position, size }
        } else {
          windows[path] = win
        }
      }
      return changed ? { windows } : state
    }),

  reset: () => set({ windows: {}, nextZ: 1 }),
}))

/** True when any open window holds unsaved text — what the project switch
 *  and the browser's `beforeunload` ask about before every window unmounts. */
export const hasDirtyWindow = (state: { windows: Record<string, FileWindowState> }): boolean =>
  Object.values(state.windows).some((win) => win.dirty)
