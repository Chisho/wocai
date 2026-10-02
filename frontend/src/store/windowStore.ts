import { create } from 'zustand'

import type { XY } from '../api/types'
import { viewport, type OpenArea, type Rect, type Viewport } from '../windows/placement'

export interface WindowSize {
  width: number
  height: number
}

export interface Geometry {
  position: XY
  size: WindowSize
}

export interface FileWindowState {
  path: string
  position: XY
  size: WindowSize
  /** The geometry to go back to while the window is maximized; null when it
   *  is not. Kept here rather than as a flag so restore never has to guess. */
  restoreTo: Geometry | null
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

/** How a Markdown file's window shows it (MarkdownViewer.md). */
export type MarkdownMode = 'rendered' | 'raw'

/** The size a window asks for (D8: "large"); less when the area it opens
 *  in is smaller, but never under `MIN_OPEN_SIZE`. */
const DEFAULT_SIZE: WindowSize = { width: 760, height: 620 }
/** An editor narrower than this is hard to use: past this floor a window may
 *  overhang the canvas panel rather than shrink further (the viewport still
 *  bounds it). */
const MIN_OPEN_SIZE: WindowSize = { width: 560, height: 400 }
/** How far each newly opened window is offset from the last (D8: "large,
 *  cascaded"). */
const CASCADE_STEP = 28
/** The cascade's length before it wraps back to the area's corner. */
const CASCADE_SLOTS = 6
/** The size leaves room for this many cascade steps inside the area. */
const CASCADE_ROOM = 3
/** Space between the area's edge and the first window. */
const AREA_MARGIN = 16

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
export function clampGeometry(geometry: Geometry, viewport: Viewport): Geometry {
  const width = Math.min(geometry.size.width, viewport.width)
  const height = Math.min(geometry.size.height, viewport.height)
  const x = Math.min(Math.max(geometry.position.x, 0), Math.max(0, viewport.width - width))
  const y = Math.min(Math.max(geometry.position.y, 0), Math.max(0, viewport.height - height))
  return { position: { x, y }, size: { width, height } }
}

/**
 * Where a freshly opened window lands (D8: "a sensible default size/position
 * — large, cascaded, clamped into the viewport"): inside `area` (the canvas
 * panel, not the palette at the page's corner), sized to leave room for a few
 * cascade steps, on the first cascade slot no open window occupies — so a new
 * window is offset from the ones before it even after some were closed. Each
 * slot is judged where it would really land, after `clampGeometry`: two
 * slots that clamp to the same spot are one spot. `taken` is every open
 * window's position, and a maximized one's `restoreTo` position too (where
 * it goes back to). Exported for its own test coverage; `open` below is its
 * only caller.
 */
export function nextGeometry(taken: readonly XY[], area: Rect, viewport: Viewport): Geometry {
  const fit = (room: number, preferred: number, floor: number) =>
    Math.max(floor, Math.min(preferred, room - 2 * AREA_MARGIN - CASCADE_ROOM * CASCADE_STEP))
  const size = {
    width: fit(area.width, DEFAULT_SIZE.width, MIN_OPEN_SIZE.width),
    height: fit(area.height, DEFAULT_SIZE.height, MIN_OPEN_SIZE.height),
  }
  const slotGeometry = (slot: number): Geometry =>
    clampGeometry(
      {
        position: {
          x: Math.round(area.x + AREA_MARGIN + slot * CASCADE_STEP),
          y: Math.round(area.y + AREA_MARGIN + slot * CASCADE_STEP),
        },
        size,
      },
      viewport,
    )
  const occupied = (at: XY) => taken.some((xy) => xy.x === at.x && xy.y === at.y)
  let slot = 0
  while (slot < CASCADE_SLOTS && occupied(slotGeometry(slot).position)) slot += 1
  if (slot === CASCADE_SLOTS) slot = taken.length % CASCADE_SLOTS
  return slotGeometry(slot)
}

/** A maximized window's box: the whole of `area`, within the viewport. */
function fillArea(area: Rect, viewport: Viewport): Geometry {
  return clampGeometry(
    { position: { x: area.x, y: area.y }, size: { width: area.width, height: area.height } },
    viewport,
  )
}

function sameGeometry(a: Geometry, b: Geometry): boolean {
  return (
    a.position.x === b.position.x &&
    a.position.y === b.position.y &&
    a.size.width === b.size.width &&
    a.size.height === b.size.height
  )
}

interface WindowStoreState {
  /** Keyed by project-relative path — D8's "one window per path": opening an
   *  already-open path can never create a second entry. */
  windows: Record<string, FileWindowState>
  nextZ: number
  /** The last view of each Markdown file this session (R22); a path that is
   *  not here opens rendered. Kept when its window closes. */
  markdownView: Record<string, MarkdownMode>
  setMarkdownView: (path: string, view: MarkdownMode) => void
  /** Opens `path` inside `at` (the canvas panel, `placement.openArea`), or
   *  brings its existing window to the front and un-minimizes it if one is
   *  already open. */
  open: (path: string, at: OpenArea) => void
  focus: (path: string) => void
  move: (path: string, position: XY) => void
  resize: (path: string, size: WindowSize, position?: XY) => void
  minimize: (path: string) => void
  restore: (path: string) => void
  /** Maximizes the window into `area` (the shell under the header), or puts
   *  a maximized one back where it was, clamped into the viewport. */
  toggleMaximize: (path: string, area: Rect) => void
  close: (path: string) => void
  setDirty: (path: string, dirty: boolean) => void
  /** Re-clamps every window into a (possibly shrunk) viewport (fix round 1,
   *  Important 3) — `WindowLayer` calls this from a throttled `resize`
   *  listener so a title bar can never end up permanently unreachable — and
   *  re-fits a maximized one to `maximizedArea`. A no-op `set` (same object
   *  reference) when nothing actually needed to move, so a resize that
   *  doesn't affect any window triggers no re-render. */
  clampAll: (viewport: Viewport, maximizedArea: Rect) => void
  /** Session state only (D8): dropped wholesale on a project switch, never
   *  persisted — a reload or a different project starts with no windows. The
   *  Markdown views go too: a path names a file of one project only. */
  reset: () => void
}

export const useWindowStore = create<WindowStoreState>((set) => ({
  windows: {},
  nextZ: 1,
  markdownView: {},

  setMarkdownView: (path, view) =>
    set((state) =>
      state.markdownView[path] === view ? state : { markdownView: { ...state.markdownView, [path]: view } },
    ),

  open: (path, at) =>
    set((state) => {
      const existing = state.windows[path]
      const z = state.nextZ
      if (existing) {
        return { nextZ: z + 1, windows: { ...state.windows, [path]: { ...existing, minimized: false, z } } }
      }
      const taken = Object.values(state.windows).flatMap((win) =>
        win.restoreTo ? [win.position, win.restoreTo.position] : [win.position],
      )
      const { position, size } = nextGeometry(taken, at.area, at.viewport)
      return {
        nextZ: z + 1,
        windows: {
          ...state.windows,
          [path]: { path, position, size, restoreTo: null, z, minimized: false, dirty: false },
        },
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

  toggleMaximize: (path, area) =>
    set((state) => {
      const existing = state.windows[path]
      if (!existing) return state
      const next = existing.restoreTo
        ? { ...clampGeometry(existing.restoreTo, viewport()), restoreTo: null }
        : { ...fillArea(area, viewport()), restoreTo: { position: existing.position, size: existing.size } }
      return { windows: { ...state.windows, [path]: { ...existing, ...next } } }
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

  clampAll: (viewport, maximizedArea) =>
    set((state) => {
      let changed = false
      const windows: Record<string, FileWindowState> = {}
      for (const [path, win] of Object.entries(state.windows)) {
        const next = win.restoreTo ? fillArea(maximizedArea, viewport) : clampGeometry(win, viewport)
        if (sameGeometry(next, win)) {
          windows[path] = win
        } else {
          changed = true
          windows[path] = { ...win, ...next }
        }
      }
      return changed ? { windows } : state
    }),

  reset: () => set({ windows: {}, nextZ: 1, markdownView: {} }),
}))

/** The window that has focus: the highest `z` among those not minimized, or
 *  null when none is showing. */
export const topWindowPath = (state: { windows: Record<string, FileWindowState> }): string | null => {
  let top: FileWindowState | null = null
  for (const win of Object.values(state.windows)) {
    if (!win.minimized && (top === null || win.z > top.z)) top = win
  }
  return top?.path ?? null
}

/** True when any open window holds unsaved text — what the project switch
 *  and the browser's `beforeunload` ask about before every window unmounts. */
export const hasDirtyWindow = (state: { windows: Record<string, FileWindowState> }): boolean =>
  Object.values(state.windows).some((win) => win.dirty)
