import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  CANVAS_MIN_WIDTH,
  CANVAS_PANEL_ID,
  DOCKVIEW_GROUP_MIN_WIDTH,
  canvasMinimumWidth,
  DEFAULT_PLACEMENTS,
  LAYOUT_KEY,
  defaultRowWidths,
  PANEL_IDS,
  clearLayout,
  isCompatibleLayout,
  loadLayout,
  missingPanelIds,
  resolvePosition,
  saveLayout,
  type DefaultPlacement,
} from './layout.ts'
import type { SerializedDockview } from 'dockview-react'

function panel(id: string): [string, { contentComponent: string }] {
  return [id, { contentComponent: id }]
}

function layout(ids: string[]): SerializedDockview {
  return {
    grid: { root: { type: 'branch', data: [] } as never, height: 0, width: 0, orientation: 'HORIZONTAL' as never },
    panels: Object.fromEntries(ids.map(panel)) as never,
  }
}

beforeEach(() => window.localStorage.clear())

describe('resolvePosition', () => {
  const split = (referencePanel?: string): DefaultPlacement => ({
    id: 'palette',
    title: 'Palette',
    kind: 'split',
    direction: 'left',
    referencePanel: referencePanel as never,
  })
  const group = (referencePanel: string): DefaultPlacement => ({
    id: 'unplaced',
    title: 'Unplaced files',
    kind: 'group',
    referencePanel: referencePanel as never,
  })

  it('docks a split placement against its reference when present', () => {
    expect(resolvePosition(split(CANVAS_PANEL_ID), new Set([CANVAS_PANEL_ID]))).toEqual({
      direction: 'left',
      referencePanel: CANVAS_PANEL_ID,
    })
  })

  it('falls back to the grid edge when a split placement\'s reference is absent', () => {
    expect(resolvePosition(split(CANVAS_PANEL_ID), new Set())).toEqual({ direction: 'left' })
  })

  it('has no reference at all for the placement that anchors the grid edge itself', () => {
    const runs: DefaultPlacement = { id: 'runs', title: 'Runs', kind: 'split', direction: 'below' }
    expect(resolvePosition(runs, new Set())).toEqual({ direction: 'below' })
  })

  it('joins its group when present', () => {
    expect(resolvePosition(group('runs'), new Set(['runs']))).toEqual({
      direction: 'within',
      referencePanel: 'runs',
    })
  })

  it('falls back to the grid edge when a group placement\'s reference is absent', () => {
    expect(resolvePosition(group('runs'), new Set())).toEqual({ direction: 'below' })
  })

  it('resolves every default placement against a from-scratch shell without throwing', () => {
    const present = new Set<string>([CANVAS_PANEL_ID])
    for (const placement of DEFAULT_PLACEMENTS) {
      const position = resolvePosition(placement, present)
      expect(position.direction).toBeTruthy()
      present.add(placement.id)
    }
  })
})

describe('DEFAULT_PLACEMENTS sizes (TASK-059 fix round 1)', () => {
  const split = (id: string) => {
    const placement = DEFAULT_PLACEMENTS.find((p) => p.id === id)
    if (!placement || placement.kind !== 'split') throw new Error(`${id} is not a split placement`)
    return placement
  }

  it('gives each side panel its default width and a usable minimum', () => {
    expect(split('palette')).toMatchObject({ initialWidth: 200, minimumWidth: 160 })
    expect(split('inspector')).toMatchObject({ initialWidth: 300, minimumWidth: 260 })
    expect(split('assistant')).toMatchObject({ initialWidth: 360, minimumWidth: 300 })
  })

  it('keeps the bottom group short, so the canvas gets the height', () => {
    expect(split('runs').initialHeight).toBe(170)
    expect(split('runs').minimumHeight).toBeGreaterThan(0)
  })

  it('lays the main row out left to right, the canvas taking the rest', () => {
    expect(defaultRowWidths(1600)).toEqual([
      { id: 'palette', width: 200 },
      { id: CANVAS_PANEL_ID, width: 740 },
      { id: 'inspector', width: 300 },
      { id: 'assistant', width: 360 },
    ])
  })

  it('narrows the side panels toward their minimums before the canvas goes under its own', () => {
    const row = defaultRowWidths(1200)
    expect(row.find((cell) => cell.id === CANVAS_PANEL_ID)?.width).toBe(CANVAS_MIN_WIDTH)
    expect(row.reduce((sum, cell) => sum + cell.width, 0)).toBe(1200)
    for (const cell of row) {
      if (cell.id === CANVAS_PANEL_ID) continue
      expect(cell.width).toBeGreaterThanOrEqual(split(cell.id).minimumWidth ?? 0)
    }
  })

  it('on a shell too narrow for the canvas floor, puts every side panel at its own and gives the canvas the rest', () => {
    // A 1024 px window: the side floors are 720 px, so the canvas gets 304.
    const row = defaultRowWidths(1024)
    expect(row.filter((cell) => cell.id !== CANVAS_PANEL_ID).map((cell) => cell.width)).toEqual([160, 260, 300])
    expect(row.find((cell) => cell.id === CANVAS_PANEL_ID)?.width).toBe(304)
    // Dockview can lay that out: the canvas is above its narrow-shell floor.
    expect(304).toBeGreaterThanOrEqual(canvasMinimumWidth(1024, new Set(['palette', 'inspector', 'assistant'])))
  })
})

describe('canvasMinimumWidth', () => {
  const all = new Set(['palette', 'inspector', 'assistant', 'runs'])

  it('holds the canvas at 480 px while the shell has room for it beside the side floors', () => {
    expect(canvasMinimumWidth(1600, all)).toBe(CANVAS_MIN_WIDTH)
    expect(canvasMinimumWidth(1200, all)).toBe(CANVAS_MIN_WIDTH)
  })

  it("drops to dockview's own floor when 480 px would push the Assistant off the shell", () => {
    expect(canvasMinimumWidth(1100, all)).toBe(DOCKVIEW_GROUP_MIN_WIDTH)
    expect(canvasMinimumWidth(1000, all)).toBe(DOCKVIEW_GROUP_MIN_WIDTH)
  })

  it('counts only the side panels that are open', () => {
    // Palette and Assistant closed: 260 + 480 fits in 1000 px.
    expect(canvasMinimumWidth(1000, new Set(['inspector']))).toBe(CANVAS_MIN_WIDTH)
  })

  it('never starts a panel below its own minimum', () => {
    for (const placement of DEFAULT_PLACEMENTS) {
      if (placement.kind !== 'split') continue
      expect(placement.initialWidth ?? Infinity).toBeGreaterThanOrEqual(placement.minimumWidth ?? 0)
      expect(placement.initialHeight ?? Infinity).toBeGreaterThanOrEqual(placement.minimumHeight ?? 0)
    }
  })
})

describe('isCompatibleLayout', () => {
  it('accepts a layout naming only known components', () => {
    expect(isCompatibleLayout(layout([CANVAS_PANEL_ID, 'palette', 'history']))).toBe(true)
  })

  it('rejects a layout naming a component this build does not register', () => {
    expect(isCompatibleLayout(layout([CANVAS_PANEL_ID, 'a-panel-from-a-future-build']))).toBe(false)
  })

  // Fix round 1, Critical: a layout missing the canvas panel entirely used
  // to pass this check (nothing here named an unknown component), and
  // `Layout.tsx` had no other gate before `fromJSON` — the shell would then
  // render with no canvas and no way to get one back from the UI.
  it('rejects a layout that does not mention the canvas panel at all', () => {
    expect(isCompatibleLayout(layout(['palette', 'inspector']))).toBe(false)
    expect(isCompatibleLayout(layout(['palette', ...PANEL_IDS]))).toBe(false)
  })

  it('rejects anything missing the two required top-level fields', () => {
    expect(isCompatibleLayout(null)).toBe(false)
    expect(isCompatibleLayout('a string')).toBe(false)
    expect(isCompatibleLayout({})).toBe(false)
    expect(isCompatibleLayout({ grid: {} })).toBe(false)
    expect(isCompatibleLayout({ panels: {} })).toBe(false)
  })
})

describe('missingPanelIds', () => {
  it('names every current panel id a restored layout does not mention', () => {
    expect(missingPanelIds(layout([CANVAS_PANEL_ID, 'palette']))).toEqual(
      PANEL_IDS.filter((id) => id !== 'palette'),
    )
  })

  it('is empty once every panel is accounted for', () => {
    expect(missingPanelIds(layout([CANVAS_PANEL_ID, ...PANEL_IDS]))).toEqual([])
  })
})

describe('loadLayout / saveLayout', () => {
  it('round-trips a saved layout', () => {
    const saved = layout([CANVAS_PANEL_ID, 'palette'])
    saveLayout(saved)
    expect(loadLayout()).toEqual(saved)
  })

  it('falls back to null when nothing is stored', () => {
    expect(loadLayout()).toBeNull()
  })

  it('ignores a layout saved under an older key (its proportions are dropped, not migrated)', () => {
    expect(LAYOUT_KEY).toBe('wocai.layout.v3')
    window.localStorage.setItem('wocai.layout.v1', JSON.stringify(layout([CANVAS_PANEL_ID, 'palette'])))
    window.localStorage.setItem('wocai.layout.v2', JSON.stringify(layout([CANVAS_PANEL_ID, 'palette'])))
    expect(loadLayout()).toBeNull()
  })

  it('falls back to null on JSON that does not parse', () => {
    window.localStorage.setItem(LAYOUT_KEY, '{not json')
    expect(loadLayout()).toBeNull()
  })

  it('falls back to null on a value missing the required shape', () => {
    window.localStorage.setItem(LAYOUT_KEY, JSON.stringify({ nope: true }))
    expect(loadLayout()).toBeNull()
  })

  it('falls back to null on a layout naming an unknown component', () => {
    window.localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout([CANVAS_PANEL_ID, 'gone-in-a-later-build'])))
    expect(loadLayout()).toBeNull()
  })

  it('falls back to null on a layout missing the canvas panel (fix round 1)', () => {
    window.localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout(['palette', 'inspector'])))
    expect(loadLayout()).toBeNull()
  })

  it('never throws even when localStorage itself is unavailable', () => {
    const spy = vi.spyOn(window.localStorage, 'getItem').mockImplementation(() => {
      throw new Error('storage disabled')
    })
    expect(() => loadLayout()).not.toThrow()
    expect(loadLayout()).toBeNull()
    spy.mockRestore()
  })

  it('clearLayout removes what was stored, and never throws', () => {
    saveLayout(layout([CANVAS_PANEL_ID, 'palette']))
    clearLayout()
    expect(loadLayout()).toBeNull()

    const spy = vi.spyOn(window.localStorage, 'removeItem').mockImplementation(() => {
      throw new Error('storage disabled')
    })
    expect(() => clearLayout()).not.toThrow()
    spy.mockRestore()
  })
})
