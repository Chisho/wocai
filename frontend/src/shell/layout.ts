import type { SerializedDockview } from 'dockview-react'

/**
 * Every panel the View menu lists (SPEC §4). The canvas is not one: it is
 * the fixed centre card of the shell, never closed, so never "opened". The
 * Palette is a panel only while it is expanded; collapsed, it is the capsule
 * on the canvas (`canvas/PaletteCapsule.tsx`).
 */
export type PanelId = 'palette' | 'inspector' | 'assistant' | 'files' | 'console' | 'runs' | 'environment' | 'history'

export const CANVAS_PANEL_ID = 'canvas'

/** The canvas panel's floor (Phase 7): a sash drag, a window resize or a
 *  reopened side panel may not squeeze the canvas under this, while the
 *  shell has room for it (`canvasMinimumWidth`). */
export const CANVAS_MIN_WIDTH = 480

/** Dockview's own floor for any group (`MINIMUM_DOCKVIEW_GROUP_PANEL_WIDTH`
 *  in dockview-core): the canvas's floor on a shell too narrow for
 *  `CANVAS_MIN_WIDTH`. */
export const DOCKVIEW_GROUP_MIN_WIDTH = 100

/** Files takes 3/5 of the width under the Inspector and the canvas; the
 *  Console group the rest (Workspace.md). */
export const FILES_SHARE = 3 / 5

export const PANEL_IDS: readonly PanelId[] = [
  'palette',
  'inspector',
  'assistant',
  'files',
  'console',
  'runs',
  'environment',
  'history',
]

export const PANEL_LABELS: Readonly<Record<PanelId, string>> = {
  palette: 'Palette',
  inspector: 'Inspector',
  assistant: 'Assistant',
  files: 'Files',
  console: 'Console',
  runs: 'Runs',
  environment: 'Environment',
  history: 'History',
}

/** What a placement can dock against: one of the panels, or the canvas. */
export type AnchorId = PanelId | typeof CANVAS_PANEL_ID

export type PlacementDirection = 'left' | 'right' | 'below'

export type DefaultPlacement =
  | {
      id: PanelId
      title: string
      kind: 'split'
      direction: PlacementDirection
      /** Absent: the placement docks at the grid's own edge (the Assistant). */
      referencePanel?: AnchorId
      /** The default size (`dockLayout.ts` applies it after every placement
       *  is in: dockview's own `initialWidth` is only a hint). */
      initialWidth?: number
      initialHeight?: number
      /** The floor a sash drag, a window resize or a later split may not
       *  push it below. */
      minimumWidth?: number
      minimumHeight?: number
    }
  | {
      id: PanelId
      title: string
      /** Joins `referencePanel`'s group as one more tab. */
      kind: 'group'
      referencePanel: AnchorId
    }

/**
 * The default layout (SPEC §4, Workspace.md), in the order it is built:
 * after the canvas, the Assistant at the right edge (full height); Files
 * below the canvas (so it spans the canvas column); the Inspector left of
 * the canvas (so Files spans under the Inspector too); the Console right of
 * Files; Runs, Environment and History in the Console's group. The Palette
 * is collapsed by default, so it is not here (`PALETTE_PLACEMENT`).
 */
export const DEFAULT_PLACEMENTS: readonly DefaultPlacement[] = [
  { id: 'assistant', title: 'Assistant', kind: 'split', direction: 'right', initialWidth: 340, minimumWidth: 280 },
  {
    id: 'files',
    title: 'Files',
    kind: 'split',
    direction: 'below',
    referencePanel: CANVAS_PANEL_ID,
    initialHeight: 280,
    minimumHeight: 160,
    minimumWidth: 320,
  },
  {
    id: 'inspector',
    title: 'Inspector',
    kind: 'split',
    direction: 'left',
    referencePanel: CANVAS_PANEL_ID,
    initialWidth: 248,
    minimumWidth: 200,
  },
  { id: 'console', title: 'Console', kind: 'split', direction: 'right', referencePanel: 'files', minimumWidth: 240 },
  { id: 'runs', title: 'Runs', kind: 'group', referencePanel: 'console' },
  { id: 'environment', title: 'Environment', kind: 'group', referencePanel: 'console' },
  { id: 'history', title: 'History', kind: 'group', referencePanel: 'console' },
]

/** The Palette, expanded (R21): left of the canvas, so right of the Inspector. */
export const PALETTE_PLACEMENT: DefaultPlacement = {
  id: 'palette',
  title: 'Palette',
  kind: 'split',
  direction: 'left',
  referencePanel: CANVAS_PANEL_ID,
  initialWidth: 200,
  minimumWidth: 160,
}

const PLACEMENTS: readonly DefaultPlacement[] = [PALETTE_PLACEMENT, ...DEFAULT_PLACEMENTS]

/** Where a panel goes when it opens: its default placement. */
export function placementOf(id: PanelId): DefaultPlacement {
  const placement = PLACEMENTS.find((candidate) => candidate.id === id)
  if (!placement) throw new Error(`no placement for panel ${id}`)
  return placement
}

function splitWidth(id: PanelId): { width: number; floor: number } {
  const placement = placementOf(id)
  if (placement.kind !== 'split' || placement.initialWidth === undefined) throw new Error(`${id} has no width`)
  return { width: placement.initialWidth, floor: placement.minimumWidth ?? placement.initialWidth }
}

export interface DefaultSizes {
  inspector: number
  canvas: number
  assistant: number
  filesWidth: number
  filesHeight: number
}

/**
 * The default sizes for a shell `totalWidth` wide: the Inspector and the
 * Assistant at their widths, the canvas the rest. When that leaves the
 * canvas under `CANVAS_MIN_WIDTH`, the two side panels give up the
 * difference, each in proportion to what it has above its floor and never
 * below it. Files takes `FILES_SHARE` of the width under the Inspector and
 * the canvas.
 */
export function defaultSizes(totalWidth: number): DefaultSizes {
  const sides = (['inspector', 'assistant'] as const).map((id) => {
    const { width, floor } = splitWidth(id)
    return { width, slack: width - floor }
  })
  const sideTotal = sides.reduce((sum, side) => sum + side.width, 0)
  const slack = sides.reduce((sum, side) => sum + side.slack, 0)
  const shortfall = Math.min(slack, Math.max(0, CANVAS_MIN_WIDTH - (totalWidth - sideTotal)))
  for (const side of sides) side.width -= slack === 0 ? 0 : Math.round((shortfall * side.slack) / slack)
  const [inspector, assistant] = sides.map((side) => side.width)
  const canvas = Math.max(0, totalWidth - inspector - assistant)
  const files = placementOf('files')
  return {
    inspector,
    canvas,
    assistant,
    filesWidth: Math.round((inspector + canvas) * FILES_SHARE),
    filesHeight: files.kind === 'split' ? (files.initialHeight ?? 0) : 0,
  }
}

/**
 * The canvas panel's floor for a shell `shellWidth` wide with the panels
 * `present`: `CANVAS_MIN_WIDTH` when it fits beside the floors of the open
 * panels in the canvas's row (Inspector, Assistant, an expanded Palette),
 * dockview's group floor otherwise — a floor that cannot be met would push
 * the Assistant off the shell.
 */
export function canvasMinimumWidth(shellWidth: number, present: ReadonlySet<string>): number {
  const sides = (['palette', 'inspector', 'assistant'] as const)
    .filter((id) => present.has(id))
    .reduce((sum, id) => sum + splitWidth(id).floor, 0)
  return shellWidth >= sides + CANVAS_MIN_WIDTH ? CANVAS_MIN_WIDTH : DOCKVIEW_GROUP_MIN_WIDTH
}

/** A dockview `AddPanelOptions.position`, as plain data. */
export interface PanelPosition {
  direction: 'left' | 'right' | 'below' | 'within'
  referencePanel?: string
}

/**
 * Where a placement docks, given the panel ids the shell holds now. Never
 * throws: a reference that is not there (closed, or not yet added) falls
 * back to the grid's own edge.
 */
export function resolvePosition(placement: DefaultPlacement, present: ReadonlySet<string>): PanelPosition {
  if (placement.kind === 'group') {
    return present.has(placement.referencePanel)
      ? { direction: 'within', referencePanel: placement.referencePanel }
      : { direction: 'below' }
  }
  if (placement.referencePanel && present.has(placement.referencePanel)) {
    return { direction: placement.direction, referencePanel: placement.referencePanel }
  }
  return { direction: placement.direction }
}

function hasContentComponent(value: unknown): value is { contentComponent?: unknown } {
  return typeof value === 'object' && value !== null
}

/**
 * Whether a saved value is a `SerializedDockview` this build can open: the
 * two fields dockview's `fromJSON` needs, the canvas panel present (a
 * layout with no canvas leaves no way to get one back), and no panel this
 * build does not register. Anything else opens the default layout (RF4).
 */
export function isCompatibleLayout(data: unknown): data is SerializedDockview {
  if (typeof data !== 'object' || data === null) return false
  const layout = data as Partial<SerializedDockview>
  if (!layout.grid || typeof layout.grid !== 'object' || typeof layout.panels !== 'object' || layout.panels === null) {
    return false
  }
  if (!(CANVAS_PANEL_ID in layout.panels)) return false
  const known = new Set<string>([CANVAS_PANEL_ID, ...PANEL_IDS])
  return Object.values(layout.panels).every(
    (panel) => hasContentComponent(panel) && known.has(String(panel.contentComponent ?? '')),
  )
}
