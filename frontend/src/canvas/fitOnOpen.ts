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

/** Room around the fitted nodes, and a zoom ceiling so one small node is not
 *  blown up to fill the pane. */
export const FIT_VIEW_OPTIONS = { padding: 0.2, maxZoom: 1.25 } as const
