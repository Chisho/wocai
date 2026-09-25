/**
 * Where file windows may sit, read from the live layout (Phase 7, workstream
 * D). A window is a portal over the whole page (`WindowLayer`), but it opens
 * over the canvas panel — not over the palette at the page's top-left — and
 * maximizes into the shell under the header, so the header's View menu and
 * undo/redo stay in reach. jsdom has no layout: every rect falls back to the
 * viewport there.
 */
export interface Rect {
  x: number
  y: number
  width: number
  height: number
}

export interface Viewport {
  width: number
  height: number
}

/** jsdom (and a real, but tiny, window) still reports *something* for both —
 *  this only guards the pathological zero case, which would clamp every
 *  window to the same single point. */
export function viewport(): Viewport {
  const width = typeof window !== 'undefined' && window.innerWidth > 0 ? window.innerWidth : 1280
  const height = typeof window !== 'undefined' && window.innerHeight > 0 ? window.innerHeight : 800
  return { width, height }
}

function rectOf(selector: string): Rect | null {
  if (typeof document === 'undefined') return null
  const box = document.querySelector(selector)?.getBoundingClientRect()
  if (!box || box.width <= 0 || box.height <= 0) return null
  return { x: box.left, y: box.top, width: box.width, height: box.height }
}

/** The dockview shell under the header; the whole viewport before it mounts. */
export function shellArea(): Rect {
  return rectOf('.shell') ?? { x: 0, y: 0, ...viewport() }
}

/** The canvas panel, where a new window opens; the shell if the canvas is
 *  not on screen. */
export function canvasArea(): Rect {
  return rectOf('[data-testid="canvas"]') ?? shellArea()
}

/** Where a new window may open, as `windowStore.open` takes it: the store
 *  itself reads no layout (as `toggleMaximize` takes the shell's area). */
export interface OpenArea {
  area: Rect
  viewport: Viewport
}

/** The live `OpenArea`: the canvas panel within the current viewport. */
export function openArea(): OpenArea {
  return { area: canvasArea(), viewport: viewport() }
}
