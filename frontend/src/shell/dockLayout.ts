import type { DockviewApi } from 'dockview-react'

import type { ProjectLayout } from '../api/userTypes'
import { useShellStore } from '../store/shellStore'
import {
  CANVAS_PANEL_ID,
  DEFAULT_PLACEMENTS,
  PALETTE_PLACEMENT,
  canvasMinimumWidth,
  defaultSizes,
  isCompatibleLayout,
  resolvePosition,
  type DefaultPlacement,
} from './layout.ts'

/** The ids of the panels the shell holds now. */
export function presentIds(dock: DockviewApi): Set<string> {
  return new Set(dock.panels.map((panel) => panel.id))
}

/**
 * Adds one placement, docked where `resolvePosition` says. `inactive` matters
 * for a group placement: dockview makes a new panel its group's visible tab,
 * so the Console stays the tab that shows when Runs, Environment and History
 * join it.
 */
export function addPlacement(
  dock: DockviewApi,
  placement: DefaultPlacement,
  present: ReadonlySet<string>,
  inactive = false,
): void {
  dock.addPanel({
    id: placement.id,
    component: placement.id,
    title: placement.title,
    position: resolvePosition(placement, present),
    inactive,
    ...(placement.kind === 'split'
      ? {
          initialWidth: placement.initialWidth,
          initialHeight: placement.initialHeight,
          minimumWidth: placement.minimumWidth,
          minimumHeight: placement.minimumHeight,
        }
      : {}),
  })
}

/**
 * The floors of each group (TASK-059), the canvas's own included, which
 * depends on the shell's width: run again on every resize of the shell and
 * after a panel opens. True when the canvas's floor changed (dockview
 * applies a new floor only at its next layout). A group's constraints are
 * not in `toJSON`, so they are set after a restored layout too.
 */
export function applyConstraints(dock: DockviewApi, shellWidth = dock.width): boolean {
  const canvasGroup = dock.getPanel(CANVAS_PANEL_ID)?.group
  const floor = canvasMinimumWidth(shellWidth, presentIds(dock))
  const floorChanged = canvasGroup !== undefined && canvasGroup.minimumWidth !== floor
  canvasGroup?.api.setConstraints({ minimumWidth: floor })
  for (const placement of [PALETTE_PLACEMENT, ...DEFAULT_PLACEMENTS]) {
    if (placement.kind !== 'split') continue
    dock.getPanel(placement.id)?.group.api.setConstraints({
      minimumWidth: placement.minimumWidth,
      minimumHeight: placement.minimumHeight,
    })
  }
  return floorChanged
}

/** The default sizes, set once every default panel is in. Dockview resizes
 *  a group against a neighbour, so the order matters: the Assistant (the
 *  root split) first, then the Inspector (the canvas row), then Files. */
function applyDefaultSizes(dock: DockviewApi): void {
  const sizes = defaultSizes(dock.width)
  dock.getPanel('assistant')?.group.api.setSize({ width: sizes.assistant })
  dock.getPanel('inspector')?.group.api.setSize({ width: sizes.inspector })
  dock.getPanel('files')?.group.api.setSize({ width: sizes.filesWidth, height: sizes.filesHeight })
}

/** The default layout, built fresh: the canvas, then `DEFAULT_PLACEMENTS`. */
export function buildDefaultLayout(dock: DockviewApi): void {
  dock.addPanel({ id: CANVAS_PANEL_ID, component: CANVAS_PANEL_ID, title: 'Canvas' })
  const present = new Set<string>([CANVAS_PANEL_ID])
  for (const placement of DEFAULT_PLACEMENTS) {
    addPlacement(dock, placement, present, placement.kind === 'group')
    present.add(placement.id)
  }
  applyDefaultSizes(dock)
}

/** What every layout gets after it is built or restored: the floors, and
 *  the canvas as a card with no tab that nothing else docks into (SPEC §4). */
export function finishLayout(dock: DockviewApi): void {
  applyConstraints(dock)
  const canvas = dock.getPanel(CANVAS_PANEL_ID)
  if (!canvas) return
  canvas.group.locked = 'no-drop-target'
  canvas.group.header.hidden = true
}

/**
 * Opens `layout` (a user's saved layout of this project), or the default
 * layout when there is none or dockview cannot use it (RF4: a hand-edited
 * or corrupt file never crashes the shell). The Palette mode comes from the
 * saved layout only when its dockview part opened.
 */
export function restoreLayout(dock: DockviewApi, layout: ProjectLayout | null): void {
  dock.clear()
  if (layout && isCompatibleLayout(layout.dockview)) {
    try {
      dock.fromJSON(layout.dockview)
    } catch {
      dock.clear()
    }
  }
  const restored = dock.getPanel(CANVAS_PANEL_ID) !== undefined
  if (!restored) {
    dock.clear()
    buildDefaultLayout(dock)
  }
  useShellStore.getState().setPaletteMode(restored && layout ? layout.palette : 'collapsed')
  finishLayout(dock)
}

/** The groups whose width a closed Palette may not change: the other side
 *  panels of the canvas row. */
const ROW_NEIGHBOURS = ['inspector', 'assistant'] as const

/**
 * Closes the expanded Palette so the canvas takes back its width (BUG-039).
 * Dockview gives the freed width to the neighbour group on one side (the
 * Inspector), so the width of each side panel is set again after the close;
 * the canvas, which fills the row, keeps the rest. Closing a panel does not
 * run `applyConstraints`, so it runs here too.
 */
export function closePalette(dock: DockviewApi): void {
  const palette = dock.getPanel('palette')
  if (!palette) return
  const widths = ROW_NEIGHBOURS.flatMap((id) => {
    const group = dock.getPanel(id)?.group
    return group ? [{ group, width: group.width }] : []
  })
  palette.api.close()
  for (const { group, width } of widths) group.api.setSize({ width })
  applyConstraints(dock)
}
