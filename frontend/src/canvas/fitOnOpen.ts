import type { TextSize } from '../design/appearance'

/**
 * When the canvas should fit its nodes into view (TASK-059 fix round 1): once
 * per opened project, and only when the fit can mean something — the canvas
 * panel has a real size (dockview lays the panel out after React Flow mounts,
 * so a fit at mount time measured a zero-size or not-yet-final pane and left
 * nodes under the inspector's edge), there is at least one node, and React
 * Flow has measured every node (a fit over unmeasured nodes frames nothing).
 */
export interface FitState {
  fitted: boolean
  width: number
  height: number
  nodeCount: number
  nodesMeasured: boolean
}

export function shouldFitView(state: FitState): boolean {
  return !state.fitted && state.width > 0 && state.height > 0 && state.nodeCount > 0 && state.nodesMeasured
}

/** The fit-view button's own options: room around the nodes, and never
 *  past 100 %, so one small node is not blown up to fill the pane. Below
 *  that the button fits everything — the user asked to see it all. */
export const FIT_VIEW_OPTIONS = { padding: 0.2, maxZoom: 1 } as const

/** The body text size of each Appearance step, in px (`text-<step>-body` in
 *  tokens.json; `fitOnOpen.test.ts` checks that the two agree). */
export const BODY_PX: Readonly<Record<TextSize, number>> = { small: 12, default: 13, large: 14, larger: 16 }

/** The smallest body text, in screen px, the canvas opens at: 13 px drawn at
 *  Phase 7's floor of 0.8. A larger text size can open further out (R5). */
export const READABLE_BODY_PX = 10.4
export const OPEN_MAX_ZOOM = 1
/** Screen pixels between the pane's edge and the nodes. */
const OPEN_MARGIN = 32

/** The lowest zoom the canvas opens at for a text size. */
export function openMinZoom(size: TextSize): number {
  return Math.min(OPEN_MAX_ZOOM, READABLE_BODY_PX / BODY_PX[size])
}

export interface Bounds {
  x: number
  y: number
  width: number
  height: number
}

/**
 * The viewport the canvas opens at: the whole graph fitted and centred when
 * it fits at a readable zoom (`minZoom`, from `openMinZoom`); otherwise that
 * zoom, with the graph's top-left corner in view (on each axis that does not
 * fit) — where its flow starts, inputs on the left — so the user pans or
 * zooms out on purpose rather than landing on text too small to read.
 */
export function openingViewport(bounds: Bounds, pane: { width: number; height: number }, minZoom: number) {
  const fitZoom = Math.min(
    (pane.width - 2 * OPEN_MARGIN) / Math.max(bounds.width, 1),
    (pane.height - 2 * OPEN_MARGIN) / Math.max(bounds.height, 1),
  )
  const zoom = Math.min(OPEN_MAX_ZOOM, Math.max(minZoom, fitZoom))
  const place = (start: number, length: number, room: number) =>
    length * zoom <= room - 2 * OPEN_MARGIN ? room / 2 - (start + length / 2) * zoom : OPEN_MARGIN - start * zoom
  return {
    x: place(bounds.x, bounds.width, pane.width),
    y: place(bounds.y, bounds.height, pane.height),
    zoom,
  }
}
