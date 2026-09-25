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

/** The zoom the canvas opens at never goes under this (Phase 7, workstream
 *  D): React Flow's own fit took a wide graph down to its 0.5 floor, where a
 *  node's 13 px text drew at 6 px. At 0.8 a stage name still reads. */
export const OPEN_MIN_ZOOM = 0.8
export const OPEN_MAX_ZOOM = 1
/** Screen pixels between the pane's edge and the nodes. */
const OPEN_MARGIN = 32

export interface Bounds {
  x: number
  y: number
  width: number
  height: number
}

/**
 * The viewport the canvas opens at: the whole graph fitted and centred when
 * it fits at a readable zoom; otherwise the readable zoom, with the graph's
 * top-left corner in view (on each axis that does not fit) — where its flow
 * starts, inputs on the left — so the user pans or zooms out on purpose
 * rather than landing on text too small to read. React Flow's fit centres,
 * which on a too-wide graph cuts off both ends.
 */
export function openingViewport(bounds: Bounds, pane: { width: number; height: number }) {
  const fitZoom = Math.min(
    (pane.width - 2 * OPEN_MARGIN) / Math.max(bounds.width, 1),
    (pane.height - 2 * OPEN_MARGIN) / Math.max(bounds.height, 1),
  )
  const zoom = Math.min(OPEN_MAX_ZOOM, Math.max(OPEN_MIN_ZOOM, fitZoom))
  const place = (start: number, length: number, room: number) =>
    length * zoom <= room - 2 * OPEN_MARGIN ? room / 2 - (start + length / 2) * zoom : OPEN_MARGIN - start * zoom
  return {
    x: place(bounds.x, bounds.width, pane.width),
    y: place(bounds.y, bounds.height, pane.height),
    zoom,
  }
}
