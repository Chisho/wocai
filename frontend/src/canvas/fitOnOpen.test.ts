import { readFileSync } from 'node:fs'
import path from 'node:path'

import { describe, expect, it } from 'vitest'

import { TEXT_SIZES } from '../design/appearance'
import {
  BODY_PX,
  OPEN_MAX_ZOOM,
  READABLE_BODY_PX,
  openMinZoom,
  openingViewport,
  shouldFitView,
  type FitState,
} from './fitOnOpen'

const MIN = openMinZoom('default')

const ready: FitState = { fitted: false, width: 900, height: 600, nodeCount: 3, nodesMeasured: true }

describe('shouldFitView', () => {
  it('fits once the panel has a size and every node is measured', () => {
    expect(shouldFitView(ready)).toBe(true)
  })

  it('waits for the dockview panel to have a non-zero size', () => {
    expect(shouldFitView({ ...ready, width: 0 })).toBe(false)
    expect(shouldFitView({ ...ready, height: 0 })).toBe(false)
  })

  it('waits for a node, and for React Flow to have measured the nodes', () => {
    expect(shouldFitView({ ...ready, nodeCount: 0 })).toBe(false)
    expect(shouldFitView({ ...ready, nodesMeasured: false })).toBe(false)
  })

  it('fits only once per opened project', () => {
    expect(shouldFitView({ ...ready, fitted: true })).toBe(false)
  })
})

describe('openingViewport', () => {
  const pane = { width: 660, height: 705 }

  it('fits and centres a graph that fits at a readable zoom', () => {
    const view = openingViewport({ x: 0, y: 0, width: 500, height: 300 }, pane, MIN)
    expect(view.zoom).toBe(OPEN_MAX_ZOOM)
    // Centred on both axes: the graph's middle lands on the pane's middle.
    expect(view.x + 250 * view.zoom).toBeCloseTo(pane.width / 2)
    expect(view.y + 150 * view.zoom).toBeCloseTo(pane.height / 2)
  })

  it('never zooms in past 100 %, however small the graph', () => {
    expect(openingViewport({ x: 0, y: 0, width: 50, height: 20 }, pane, MIN).zoom).toBe(OPEN_MAX_ZOOM)
  })

  it('zooms out to fit, but not under the readable floor', () => {
    const between = openingViewport({ x: 0, y: 0, width: 680, height: 300 }, pane, MIN)
    expect(between.zoom).toBeGreaterThan(MIN)
    expect(between.zoom).toBeLessThan(OPEN_MAX_ZOOM)
    // The screenshot case: a graph ~1400 flow units wide in a 660 px pane.
    expect(openingViewport({ x: -292, y: 20, width: 1420, height: 500 }, pane, MIN).zoom).toBe(MIN)
  })

  it('shows the start of a graph too wide to fit, and still centres the axis that fits', () => {
    const view = openingViewport({ x: -292, y: 20, width: 1420, height: 500 }, pane, MIN)
    // The left edge (the inputs) sits just inside the pane, not off it.
    const left = view.x + -292 * view.zoom
    expect(left).toBeGreaterThan(0)
    expect(left).toBeLessThan(64)
    expect(view.y + (20 + 250) * view.zoom).toBeCloseTo(pane.height / 2)
  })
})

describe('openMinZoom (R5: the four text sizes)', () => {
  it('keeps body text at READABLE_BODY_PX screen pixels or more at every text size', () => {
    for (const size of TEXT_SIZES) expect(BODY_PX[size] * openMinZoom(size)).toBeGreaterThanOrEqual(READABLE_BODY_PX - 1e-9)
  })

  it('lets a larger text size open further out, and never past 100 %', () => {
    expect(openMinZoom('larger')).toBeLessThan(openMinZoom('large'))
    expect(openMinZoom('large')).toBeLessThan(openMinZoom('default'))
    expect(openMinZoom('default')).toBeLessThan(openMinZoom('small'))
    for (const size of TEXT_SIZES) expect(openMinZoom(size)).toBeLessThanOrEqual(OPEN_MAX_ZOOM)
  })

  it('knows the body size of each step as tokens.json gives it', () => {
    const tokensFile = path.resolve(process.cwd(), '../.docs/design-system/tokens.json')
    const json = JSON.parse(readFileSync(tokensFile, 'utf8')) as { textSize: { tokens: { name: string; value: string }[] } }
    for (const size of TEXT_SIZES) {
      expect(`${BODY_PX[size]}px`).toBe(json.textSize.tokens.find((t) => t.name === `text-${size}-body`)?.value)
    }
  })
})
