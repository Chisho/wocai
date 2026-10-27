import { describe, expect, it } from 'vitest'
import type { SerializedDockview } from 'dockview-react'

import {
  CANVAS_MIN_WIDTH,
  CANVAS_PANEL_ID,
  DEFAULT_PLACEMENTS,
  DOCKVIEW_GROUP_MIN_WIDTH,
  PALETTE_PLACEMENT,
  PANEL_IDS,
  PANEL_LABELS,
  canvasMinimumWidth,
  defaultSizes,
  isCompatibleLayout,
  placementOf,
  resolvePosition,
} from './layout.ts'

function layout(ids: string[]): SerializedDockview {
  return {
    grid: { root: { type: 'branch', data: [] } as never, height: 0, width: 0, orientation: 'HORIZONTAL' as never },
    panels: Object.fromEntries(ids.map((id) => [id, { contentComponent: id }])) as never,
  }
}

describe('the default layout (SPEC §4, Workspace.md)', () => {
  it('is built in this order, and the Palette is not in it (collapsed: the capsule)', () => {
    expect(DEFAULT_PLACEMENTS.map((p) => p.id)).toEqual([
      'assistant',
      'files',
      'inspector',
      'console',
      'runs',
      'history',
    ])
  })

  it('puts the Assistant at the right edge, Files under the canvas, the Inspector left of the canvas', () => {
    expect(resolvePosition(placementOf('assistant'), new Set([CANVAS_PANEL_ID]))).toEqual({ direction: 'right' })
    expect(placementOf('assistant')).toMatchObject({ kind: 'split', initialWidth: 340 })
    expect(placementOf('files')).toMatchObject({ direction: 'below', referencePanel: CANVAS_PANEL_ID, initialHeight: 280 })
    expect(placementOf('inspector')).toMatchObject({ direction: 'left', referencePanel: CANVAS_PANEL_ID, initialWidth: 248 })
  })

  it('puts the Console right of Files, and Runs and History in its group', () => {
    expect(placementOf('console')).toMatchObject({ kind: 'split', direction: 'right', referencePanel: 'files' })
    for (const id of ['runs', 'history'] as const) {
      expect(placementOf(id)).toMatchObject({ kind: 'group', referencePanel: 'console' })
    }
  })

  it('docks the expanded Palette left of the canvas, so it sits right of the Inspector (R21)', () => {
    expect(PALETTE_PLACEMENT).toMatchObject({ id: 'palette', kind: 'split', direction: 'left', referencePanel: CANVAS_PANEL_ID })
    expect(placementOf('palette')).toBe(PALETTE_PLACEMENT)
  })

  it('names every panel for the View menu, and knows a placement for each', () => {
    expect(PANEL_IDS).toEqual(['palette', 'inspector', 'assistant', 'files', 'console', 'runs', 'history'])
    for (const id of PANEL_IDS) {
      expect(PANEL_LABELS[id]).toBeTruthy()
      expect(placementOf(id).id).toBe(id)
    }
  })
})

describe('resolvePosition', () => {
  it('docks against the reference when it is present, else at the grid edge', () => {
    expect(resolvePosition(placementOf('files'), new Set([CANVAS_PANEL_ID]))).toEqual({
      direction: 'below',
      referencePanel: CANVAS_PANEL_ID,
    })
    expect(resolvePosition(placementOf('files'), new Set())).toEqual({ direction: 'below' })
  })

  it('joins the group when its reference is present, else docks at the bottom edge', () => {
    expect(resolvePosition(placementOf('runs'), new Set(['console']))).toEqual({ direction: 'within', referencePanel: 'console' })
    expect(resolvePosition(placementOf('runs'), new Set())).toEqual({ direction: 'below' })
  })

  it('resolves every default placement against a fresh shell', () => {
    const present = new Set<string>([CANVAS_PANEL_ID])
    for (const placement of DEFAULT_PLACEMENTS) {
      expect(resolvePosition(placement, present).direction).toBeTruthy()
      present.add(placement.id)
    }
  })
})

describe('defaultSizes', () => {
  it('gives the Inspector 248, the Assistant 340 and the canvas the rest; Files 3/5 of the width under them, 280 high', () => {
    expect(defaultSizes(1600)).toEqual({ inspector: 248, canvas: 1012, assistant: 340, filesWidth: 756, filesHeight: 280 })
  })

  it('narrows the side panels toward their floors before the canvas goes under its own', () => {
    expect(defaultSizes(1024)).toEqual({ inspector: 228, canvas: CANVAS_MIN_WIDTH, assistant: 316, filesWidth: 425, filesHeight: 280 })
  })

  it('on a shell too narrow for the canvas floor, puts the side panels at their floors', () => {
    expect(defaultSizes(900)).toMatchObject({ inspector: 200, canvas: 420, assistant: 280 })
  })
})

describe('canvasMinimumWidth', () => {
  const sides = new Set(['inspector', 'assistant'])

  it('holds the canvas at 480 px while the shell has room beside the open side panels', () => {
    expect(canvasMinimumWidth(1600, sides)).toBe(CANVAS_MIN_WIDTH)
    expect(canvasMinimumWidth(960, sides)).toBe(CANVAS_MIN_WIDTH)
  })

  it("drops to dockview's own floor when 480 px would push the Assistant off the shell", () => {
    expect(canvasMinimumWidth(959, sides)).toBe(DOCKVIEW_GROUP_MIN_WIDTH)
  })

  it('counts the expanded Palette among the side panels', () => {
    expect(canvasMinimumWidth(1100, new Set([...sides, 'palette']))).toBe(DOCKVIEW_GROUP_MIN_WIDTH)
    expect(canvasMinimumWidth(1120, new Set([...sides, 'palette']))).toBe(CANVAS_MIN_WIDTH)
  })
})

describe('isCompatibleLayout', () => {
  it('accepts a layout that names the canvas and only known panels', () => {
    expect(isCompatibleLayout(layout([CANVAS_PANEL_ID, 'files', 'console', 'palette']))).toBe(true)
  })

  it('refuses a layout that names a panel this build does not know', () => {
    expect(isCompatibleLayout(layout([CANVAS_PANEL_ID, 'tray']))).toBe(false)
  })

  it('refuses a layout saved with the Environment panel, which this build does not have', () => {
    expect(isCompatibleLayout(layout([CANVAS_PANEL_ID, 'console', 'runs', 'environment', 'history']))).toBe(false)
  })

  it('refuses a layout with no canvas, and anything that is not a dockview layout', () => {
    expect(isCompatibleLayout(layout(['files', 'inspector']))).toBe(false)
    for (const value of [null, 'a string', {}, { grid: {} }, { panels: {} }]) expect(isCompatibleLayout(value)).toBe(false)
  })
})
