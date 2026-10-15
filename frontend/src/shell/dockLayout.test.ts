import { createDockview, type DockviewApi } from 'dockview-core'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { addPlacement, buildDefaultLayout, closePalette, finishLayout, presentIds } from './dockLayout'
import { PALETTE_PLACEMENT } from './layout.ts'

// The real dockview, with the one browser API it needs and jsdom lacks.
class NoResize {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal('ResizeObserver', NoResize)

function makeDock(width = 1600, height = 900): DockviewApi {
  const element = document.createElement('div')
  document.body.appendChild(element)
  const dock = createDockview(element, {
    createComponent: () => ({ element: document.createElement('div'), init: () => {}, dispose: () => {} }),
  })
  dock.layout(width, height, true)
  return dock
}

const widthOf = (dock: DockviewApi, id: string) => dock.getPanel(id)?.group.width

afterEach(() => {
  document.body.innerHTML = ''
})

describe('closing the expanded Palette (BUG-039)', () => {
  it('gives its width to the canvas and leaves the Inspector and the Assistant as they were', () => {
    const dock = makeDock()
    buildDefaultLayout(dock)
    finishLayout(dock)
    const before = { inspector: widthOf(dock, 'inspector'), canvas: widthOf(dock, 'canvas'), assistant: widthOf(dock, 'assistant') }

    addPlacement(dock, PALETTE_PLACEMENT, presentIds(dock))
    finishLayout(dock)
    expect(widthOf(dock, 'inspector')).toBe(before.inspector)
    closePalette(dock)

    expect(dock.getPanel('palette')).toBeUndefined()
    expect(widthOf(dock, 'inspector')).toBe(before.inspector)
    expect(widthOf(dock, 'assistant')).toBe(before.assistant)
    expect(widthOf(dock, 'canvas')).toBe(before.canvas)
  })

  it('keeps an Inspector the user made wider than the default', () => {
    const dock = makeDock()
    buildDefaultLayout(dock)
    addPlacement(dock, PALETTE_PLACEMENT, presentIds(dock))
    finishLayout(dock)
    dock.getPanel('inspector')?.group.api.setSize({ width: 300 })
    const inspector = widthOf(dock, 'inspector')
    closePalette(dock)
    expect(widthOf(dock, 'inspector')).toBe(inspector)
  })
})
