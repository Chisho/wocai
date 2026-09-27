import type { SerializedDockview } from 'dockview-react'

/**
 * Every panel the View menu can list and reopen (D7). The canvas is
 * deliberately not one of these: it is locked at the centre of the shell
 * (`Layout.tsx`), never closable, so it is never something to "reopen".
 */
export type PanelId = 'palette' | 'inspector' | 'assistant' | 'runs' | 'environment' | 'unplaced' | 'history'

export const CANVAS_PANEL_ID = 'canvas'

/** The canvas panel's floor (Phase 7): a sash drag, a window resize or a
 *  reopened side panel may not squeeze the canvas — the product — below a
 *  width where an agent card and its wiring still fit side by side. Only
 *  while the shell has room for it (`canvasMinimumWidth`). */
export const CANVAS_MIN_WIDTH = 480

/** Dockview's own floor for any group (`MINIMUM_DOCKVIEW_GROUP_PANEL_WIDTH`
 *  in dockview-core): the canvas's floor on a shell too narrow for
 *  `CANVAS_MIN_WIDTH`. */
export const DOCKVIEW_GROUP_MIN_WIDTH = 100

export const PANEL_IDS: readonly PanelId[] = [
  'palette',
  'inspector',
  'assistant',
  'runs',
  'environment',
  'unplaced',
  'history',
]

export const PANEL_LABELS: Readonly<Record<PanelId, string>> = {
  palette: 'Palette',
  inspector: 'Inspector',
  assistant: 'Assistant',
  runs: 'Runs',
  environment: 'Environment',
  unplaced: 'Unplaced files',
  history: 'History',
}

/** Something a placement can dock relative to: one of our own panels, or
 *  the canvas itself (never reopened on its own, but a valid anchor). */
export type AnchorId = PanelId | typeof CANVAS_PANEL_ID

export type PlacementDirection = 'left' | 'right' | 'below'

export type DefaultPlacement =
  | {
      id: PanelId
      title: string
      kind: 'split'
      direction: PlacementDirection
      /** Omitted only for the one placement that anchors the grid's own
       *  edge (`runs`, the bottom group's first member). */
      referencePanel?: AnchorId
      /** The size the default layout gives it (`Layout.tsx` applies it
       *  once every placement is in: dockview's own `initialWidth` is only
       *  a hint, and a later split next to it can squeeze it). */
      initialWidth?: number
      initialHeight?: number
      /** The floor a sash drag, a window resize or a later split may not
       *  push it below — a usable width, not a sliver. */
      minimumWidth?: number
      minimumHeight?: number
    }
  | {
      id: PanelId
      title: string
      /** Joins `referencePanel`'s group as another tab, rather than
       *  splitting the grid (`environment`, `unplaced` and `history` join
       *  `runs`). */
      kind: 'group'
      referencePanel: AnchorId
    }

/**
 * The shell's default arrangement (SPEC §4, D7): palette left of the
 * canvas, inspector right of it, the Assistant right of the inspector, and
 * a bottom group — Runs, Environment, Unplaced files and History tabbed
 * together —
 * anchored at the grid's own bottom edge.
 *
 * Order matters only in that a later entry may name an earlier one as its
 * `referencePanel`; `resolvePosition` below falls back gracefully when the
 * named reference is not actually present (the View menu reopening one
 * member of the bottom group while its groupmates are still closed, say),
 * so nothing here depends on placements being applied in this exact order.
 */
export const DEFAULT_PLACEMENTS: readonly DefaultPlacement[] = [
  {
    id: 'palette',
    title: 'Palette',
    kind: 'split',
    direction: 'left',
    referencePanel: CANVAS_PANEL_ID,
    initialWidth: 200,
    minimumWidth: 160,
  },
  {
    id: 'inspector',
    title: 'Inspector',
    kind: 'split',
    direction: 'right',
    referencePanel: CANVAS_PANEL_ID,
    initialWidth: 300,
    minimumWidth: 260,
  },
  {
    id: 'assistant',
    title: 'Assistant',
    kind: 'split',
    direction: 'right',
    referencePanel: 'inspector',
    initialWidth: 360,
    minimumWidth: 300,
  },
  { id: 'runs', title: 'Runs', kind: 'split', direction: 'below', initialHeight: 170, minimumHeight: 110 },
  { id: 'environment', title: 'Environment', kind: 'group', referencePanel: 'runs' },
  { id: 'unplaced', title: 'Unplaced files', kind: 'group', referencePanel: 'runs' },
  { id: 'history', title: 'History', kind: 'group', referencePanel: 'runs' },
]

/**
 * The main row's widths, left to right, for a shell `totalWidth` wide: each
 * side panel at its `initialWidth` (left-docked ones before the canvas, the
 * rest after it, in placement order) and the canvas taking what is left.
 * When that leaves the canvas under `CANVAS_MIN_WIDTH`, the side panels
 * give up the difference, each in proportion to what it has above its own
 * `minimumWidth` and never below it; on a shell too narrow even for that,
 * the canvas takes what remains once every side panel is at its floor.
 * Meant for a shell at least as wide as the side floors plus dockview's
 * group floor (820 px); anything narrower overflows in dockview whatever
 * is asked. Left to right on purpose — `Layout.tsx` applies them in this
 * order, and dockview takes a resized group's space from its right-hand
 * neighbour.
 */
export function defaultRowWidths(totalWidth: number): { id: AnchorId; width: number }[] {
  const sides = DEFAULT_PLACEMENTS.flatMap((p) =>
    p.kind === 'split' && p.initialWidth !== undefined
      ? [
          {
            id: p.id,
            width: p.initialWidth,
            slack: p.initialWidth - (p.minimumWidth ?? p.initialWidth),
            left: p.direction === 'left',
          },
        ]
      : [],
  )
  const sideTotal = sides.reduce((sum, side) => sum + side.width, 0)
  const slack = sides.reduce((sum, side) => sum + side.slack, 0)
  const shortfall = Math.min(slack, Math.max(0, CANVAS_MIN_WIDTH - (totalWidth - sideTotal)))
  for (const side of sides) side.width -= slack === 0 ? 0 : Math.round((shortfall * side.slack) / slack)
  const canvas = Math.max(0, totalWidth - sides.reduce((sum, side) => sum + side.width, 0))
  const strip = (side: { id: PanelId; width: number }) => ({ id: side.id, width: side.width })
  return [
    ...sides.filter((side) => side.left).map(strip),
    { id: CANVAS_PANEL_ID, width: canvas },
    ...sides.filter((side) => !side.left).map(strip),
  ]
}

/** The side panels' own floors, summed over the ones open in the shell's
 *  main row (the split placements with a width: palette, inspector,
 *  Assistant). */
function sideMinimums(present: ReadonlySet<string>): number {
  return DEFAULT_PLACEMENTS.reduce(
    (sum, p) =>
      p.kind === 'split' && p.initialWidth !== undefined && present.has(p.id) ? sum + (p.minimumWidth ?? 0) : sum,
    0,
  )
}

/**
 * The canvas panel's floor for a shell `shellWidth` wide with the panels
 * `present`: `CANVAS_MIN_WIDTH` when it fits beside the open side panels'
 * own floors, dockview's group floor otherwise. Dockview does not shrink a
 * group below its floor; when the floors add up to more than the shell, the
 * row overflows and the right-most panel (the Assistant) is cut off — so a
 * floor that cannot be met is not set.
 */
export function canvasMinimumWidth(shellWidth: number, present: ReadonlySet<string>): number {
  return shellWidth >= sideMinimums(present) + CANVAS_MIN_WIDTH ? CANVAS_MIN_WIDTH : DOCKVIEW_GROUP_MIN_WIDTH
}

/** A dockview `AddPanelOptions.position` — kept as our own small shape
 *  (rather than dockview's real union) because it is plain data a caller
 *  can build without a live `DockviewApi`; `Layout.tsx` passes it straight
 *  through. */
export interface PanelPosition {
  direction: 'left' | 'right' | 'below' | 'within'
  referencePanel?: string
}

/**
 * Where a placement docks, given which panel ids currently exist in the
 * shell. Never throws: a reference that is not present (closed, or not yet
 * added) falls back to the grid's own edge rather than asking dockview to
 * dock against something that is not there.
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

// v3 (Phase 7): a v2 layout carries the old default proportions (a 660 px
// canvas beside a 340 px inspector at 1600 px); like v1's squeezed ones
// before it, it is dropped, not migrated.
export const LAYOUT_KEY = 'wocai.layout.v3'

function hasContentComponent(value: unknown): value is { contentComponent?: unknown } {
  return typeof value === 'object' && value !== null
}

/**
 * Whether a parsed value is a `SerializedDockview` this build can load:
 * the two top-level fields dockview's own `fromJSON` needs, the canvas
 * panel itself present (a layout missing it would leave the shell with no
 * canvas and no way to get one back — fix round 1's Critical finding), and
 * no panel naming a component this build does not register (a panel
 * renamed or removed since the layout was saved). D7: "a corrupt, missing
 * or incompatible layout falls back to the default."
 */
export function isCompatibleLayout(data: unknown): data is SerializedDockview {
  if (typeof data !== 'object' || data === null) return false
  const layout = data as Partial<SerializedDockview>
  if (!layout.grid || typeof layout.panels !== 'object' || layout.panels === null) return false
  if (!(CANVAS_PANEL_ID in layout.panels)) return false
  const known = new Set<string>([CANVAS_PANEL_ID, ...PANEL_IDS])
  return Object.values(layout.panels).every(
    (panel) => hasContentComponent(panel) && known.has(String(panel.contentComponent ?? '')),
  )
}

/** Every current panel id a (compatible) restored layout does not mention —
 *  e.g. one this build added after the layout was last saved (D7:
 *  "unknown/missing panels are handled"). */
export function missingPanelIds(data: SerializedDockview): PanelId[] {
  const present = new Set(Object.keys(data.panels))
  return PANEL_IDS.filter((id) => !present.has(id))
}

/** Reads the persisted layout, falling back to `null` (→ the default
 *  layout) on anything from a missing key to a corrupt or incompatible
 *  value — never throws. */
export function loadLayout(): SerializedDockview | null {
  try {
    const raw = window.localStorage.getItem(LAYOUT_KEY)
    if (!raw) return null
    const parsed: unknown = JSON.parse(raw)
    return isCompatibleLayout(parsed) ? parsed : null
  } catch {
    return null
  }
}

/** Best-effort only: a viewer's layout is a convenience, not project state,
 *  so a full or disabled localStorage is silently ignored rather than
 *  surfaced to the user. */
export function saveLayout(layout: SerializedDockview): void {
  try {
    window.localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout))
  } catch {
    // Nothing depends on this succeeding.
  }
}

/**
 * Removes the persisted layout. Used when a restored layout turns out to be
 * unusable only after `fromJSON` has already run on it (fix round 1's
 * defensive fallback in `Layout.tsx`: a canvas-less shell with no way to
 * recover from the UI) — so the same bad value does not keep reproducing
 * itself on every reload. Best-effort, like `saveLayout`.
 */
export function clearLayout(): void {
  try {
    window.localStorage.removeItem(LAYOUT_KEY)
  } catch {
    // Nothing depends on this succeeding.
  }
}
