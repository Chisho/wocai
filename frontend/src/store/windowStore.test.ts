import { beforeEach, describe, expect, it } from 'vitest'

import { openArea } from '../windows/placement'
import { clampGeometry, hasDirtyWindow, nextGeometry, topWindowPath, useWindowStore } from './windowStore'

beforeEach(() => useWindowStore.getState().reset())

describe('clampGeometry', () => {
  it('leaves a window that already fits untouched', () => {
    const geometry = { position: { x: 40, y: 40 }, size: { width: 400, height: 300 } }
    expect(clampGeometry(geometry, { width: 1280, height: 800 })).toEqual(geometry)
  })

  it('shrinks a window bigger than the viewport, growing it no further', () => {
    const geometry = { position: { x: 0, y: 0 }, size: { width: 1000, height: 900 } }
    expect(clampGeometry(geometry, { width: 640, height: 480 })).toEqual({
      position: { x: 0, y: 0 },
      size: { width: 640, height: 480 },
    })
  })

  it('pulls a window whose position is now off-screen back into view, keeping its size', () => {
    const geometry = { position: { x: 900, y: 700 }, size: { width: 400, height: 300 } }
    expect(clampGeometry(geometry, { width: 640, height: 480 })).toEqual({
      position: { x: 240, y: 180 },
      size: { width: 400, height: 300 },
    })
  })

  it('never produces a negative position even when the viewport is smaller than the window', () => {
    const geometry = { position: { x: -50, y: -50 }, size: { width: 400, height: 300 } }
    expect(clampGeometry(geometry, { width: 200, height: 150 })).toEqual({
      position: { x: 0, y: 0 },
      size: { width: 200, height: 150 },
    })
  })
})

describe('nextGeometry', () => {
  // The canvas panel at 1600×950 with the default layout: right of the
  // palette, under the header.
  const canvas = { x: 220, y: 75, width: 660, height: 705 }
  const screen = { width: 1600, height: 950 }

  it('opens inside the canvas panel, not over the palette at the page corner', () => {
    const first = nextGeometry([], canvas, screen)
    expect(first.position.x).toBeGreaterThan(canvas.x)
    expect(first.position.y).toBeGreaterThan(canvas.y)
    expect(first.position.y + first.size.height).toBeLessThanOrEqual(canvas.y + canvas.height)
  })

  it('cascades a second window away from the first', () => {
    const first = nextGeometry([], canvas, screen)
    const second = nextGeometry([first.position], canvas, screen)
    expect(second.position.x).toBeGreaterThan(first.position.x)
    expect(second.position.y).toBeGreaterThan(first.position.y)
  })

  it('takes the first free slot, so a window closed mid-cascade leaves no exact overlap', () => {
    const slots = [0, 1, 2].reduce<{ x: number; y: number }[]>(
      (taken) => [...taken, nextGeometry(taken, canvas, screen).position],
      [],
    )
    const reopened = nextGeometry([slots[0], slots[2]], canvas, screen)
    expect(reopened.position).toEqual(slots[1])
  })

  it('shrinks to the area, but not under a usable size, and stays inside the viewport', () => {
    const narrow = nextGeometry([], { x: 1000, y: 40, width: 300, height: 300 }, { width: 1280, height: 400 })
    expect(narrow.size.width).toBe(560)
    expect(narrow.size.height).toBe(400)
    expect(narrow.position.x + narrow.size.width).toBeLessThanOrEqual(1280)
    expect(narrow.position.y).toBe(0)
  })

  it('judges a slot where it really lands, after the clamp into the viewport', () => {
    // A canvas at the viewport's right edge: every slot's x clamps to the
    // same value, so slot 0 as stored (clamped) is not slot 0 as computed —
    // the second window must still see it taken and step down to slot 1.
    const corner = { x: 1100, y: 100, width: 500, height: 700 }
    const first = nextGeometry([], corner, screen)
    const second = nextGeometry([first.position], corner, screen)
    expect(second.position).not.toEqual(first.position)
  })

  it('wraps the cascade back to the corner once every slot is taken', () => {
    const taken = Array.from({ length: 6 }, (_, slot) => ({ x: 236 + slot * 28, y: 91 + slot * 28 }))
    expect(nextGeometry(taken, canvas, screen).position).toEqual(taken[0])
  })
})

describe('windowStore', () => {
  it('opens inside the area its caller gives, reading no layout itself', () => {
    const at = { area: { x: 300, y: 100, width: 900, height: 700 }, viewport: { width: 1600, height: 950 } }
    useWindowStore.getState().open('a.md', at)
    const win = useWindowStore.getState().windows['a.md']
    expect(win.position.x).toBeGreaterThanOrEqual(300)
    expect(win.position.y).toBeGreaterThanOrEqual(100)
  })

  it("counts a maximized window's restore spot as taken", () => {
    const at = { area: { x: 300, y: 100, width: 900, height: 700 }, viewport: { width: 1600, height: 950 } }
    useWindowStore.getState().open('a.md', at)
    const spot = useWindowStore.getState().windows['a.md'].position
    useWindowStore.getState().toggleMaximize('a.md', { x: 0, y: 40, width: 1600, height: 910 })
    useWindowStore.getState().open('b.md', at)
    expect(useWindowStore.getState().windows['b.md'].position).not.toEqual(spot)
  })

  it("tracks each window's dirty flag, and hasDirtyWindow sees any of them (I-3)", () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().open('b.md', openArea())
    expect(useWindowStore.getState().windows['a.md'].dirty).toBe(false)
    expect(hasDirtyWindow(useWindowStore.getState())).toBe(false)

    useWindowStore.getState().setDirty('b.md', true)
    expect(hasDirtyWindow(useWindowStore.getState())).toBe(true)

    // Reported on every keystroke: an unchanged flag is no new state.
    const before = useWindowStore.getState().windows
    useWindowStore.getState().setDirty('b.md', true)
    expect(useWindowStore.getState().windows).toBe(before)

    useWindowStore.getState().setDirty('b.md', false)
    expect(hasDirtyWindow(useWindowStore.getState())).toBe(false)
    // A window already closed is not reopened by a late report.
    useWindowStore.getState().close('a.md')
    useWindowStore.getState().setDirty('a.md', true)
    expect(useWindowStore.getState().windows['a.md']).toBeUndefined()
  })

  it('opens a window with a default geometry and brings it to the front', () => {
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    const win = useWindowStore.getState().windows['agents/a/soul.md']
    expect(win).toBeDefined()
    expect(win.minimized).toBe(false)
    expect(win.size.width).toBeGreaterThan(0)
  })

  it('opening an already-open path focuses it instead of creating a second window', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().open('b.md', openArea())
    const zBefore = useWindowStore.getState().windows['a.md'].z
    useWindowStore.getState().open('a.md', openArea())
    expect(Object.keys(useWindowStore.getState().windows)).toEqual(['a.md', 'b.md'])
    expect(useWindowStore.getState().windows['a.md'].z).toBeGreaterThan(zBefore)
  })

  it('opening a minimized window restores it', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().minimize('a.md')
    expect(useWindowStore.getState().windows['a.md'].minimized).toBe(true)
    useWindowStore.getState().open('a.md', openArea())
    expect(useWindowStore.getState().windows['a.md'].minimized).toBe(false)
  })

  it('focus brings one window above another without touching its geometry', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().open('b.md', openArea())
    const position = useWindowStore.getState().windows['a.md'].position
    useWindowStore.getState().focus('a.md')
    const state = useWindowStore.getState()
    expect(state.windows['a.md'].z).toBeGreaterThan(state.windows['b.md'].z)
    expect(state.windows['a.md'].position).toEqual(position)
  })

  it('move and resize update one window in place', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().move('a.md', { x: 10, y: 20 })
    expect(useWindowStore.getState().windows['a.md'].position).toEqual({ x: 10, y: 20 })
    useWindowStore.getState().resize('a.md', { width: 300, height: 200 }, { x: 5, y: 5 })
    expect(useWindowStore.getState().windows['a.md'].size).toEqual({ width: 300, height: 200 })
    expect(useWindowStore.getState().windows['a.md'].position).toEqual({ x: 5, y: 5 })
  })

  it('minimize then restore round-trips, restoring also focuses it', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().open('b.md', openArea())
    useWindowStore.getState().minimize('a.md')
    expect(useWindowStore.getState().windows['a.md'].minimized).toBe(true)
    useWindowStore.getState().restore('a.md')
    const state = useWindowStore.getState()
    expect(state.windows['a.md'].minimized).toBe(false)
    expect(state.windows['a.md'].z).toBeGreaterThan(state.windows['b.md'].z)
  })

  it('close drops the window entirely', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().close('a.md')
    expect(useWindowStore.getState().windows['a.md']).toBeUndefined()
  })

  it('a call naming a path with no window is a harmless no-op', () => {
    expect(() => useWindowStore.getState().focus('missing')).not.toThrow()
    expect(() => useWindowStore.getState().move('missing', { x: 0, y: 0 })).not.toThrow()
    expect(() => useWindowStore.getState().minimize('missing')).not.toThrow()
    expect(useWindowStore.getState().windows).toEqual({})
  })

  it('reset drops every window', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().open('b.md', openArea())
    useWindowStore.getState().reset()
    expect(useWindowStore.getState().windows).toEqual({})
  })

  it('clampAll pulls a window back into a shrunk viewport', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().move('a.md', { x: 900, y: 700 })
    useWindowStore.getState().resize('a.md', { width: 400, height: 300 })
    useWindowStore.getState().clampAll({ width: 640, height: 480 }, { x: 0, y: 40, width: 640, height: 440 })
    expect(useWindowStore.getState().windows['a.md'].position).toEqual({ x: 240, y: 180 })
    expect(useWindowStore.getState().windows['a.md'].size).toEqual({ width: 400, height: 300 })
  })

  it('clampAll is a no-op (same state reference) when every window already fits', () => {
    useWindowStore.getState().open('a.md', openArea())
    const before = useWindowStore.getState()
    useWindowStore.getState().clampAll({ width: 1280, height: 800 }, { x: 0, y: 40, width: 1280, height: 760 })
    expect(useWindowStore.getState()).toBe(before)
  })

  it('maximize fills the given area and restore puts the window back where it was', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().move('a.md', { x: 100, y: 120 })
    useWindowStore.getState().resize('a.md', { width: 400, height: 300 })
    const shell = { x: 0, y: 42, width: 1024, height: 700 }

    useWindowStore.getState().toggleMaximize('a.md', shell)
    let win = useWindowStore.getState().windows['a.md']
    expect(win.position).toEqual({ x: 0, y: 42 })
    expect(win.size).toEqual({ width: 1024, height: 700 })
    expect(win.restoreTo).toEqual({ position: { x: 100, y: 120 }, size: { width: 400, height: 300 } })

    useWindowStore.getState().toggleMaximize('a.md', shell)
    win = useWindowStore.getState().windows['a.md']
    expect(win.position).toEqual({ x: 100, y: 120 })
    expect(win.size).toEqual({ width: 400, height: 300 })
    expect(win.restoreTo).toBeNull()
  })

  it('maximize is clamped to the viewport, and clampAll re-fits a maximized window to the new area', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().toggleMaximize('a.md', { x: 0, y: 42, width: 5000, height: 5000 })
    let win = useWindowStore.getState().windows['a.md']
    expect(win.size.width).toBeLessThanOrEqual(window.innerWidth)
    expect(win.size.height).toBeLessThanOrEqual(window.innerHeight)

    useWindowStore.getState().clampAll({ width: 1600, height: 950 }, { x: 0, y: 42, width: 1600, height: 908 })
    win = useWindowStore.getState().windows['a.md']
    expect(win.position).toEqual({ x: 0, y: 42 })
    expect(win.size).toEqual({ width: 1600, height: 908 })
    expect(win.restoreTo).not.toBeNull()
  })

  it('topWindowPath names the highest window that is not minimized', () => {
    expect(topWindowPath(useWindowStore.getState())).toBeNull()
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().open('b.md', openArea())
    expect(topWindowPath(useWindowStore.getState())).toBe('b.md')
    useWindowStore.getState().minimize('b.md')
    expect(topWindowPath(useWindowStore.getState())).toBe('a.md')
    useWindowStore.getState().restore('b.md')
    useWindowStore.getState().focus('a.md')
    expect(topWindowPath(useWindowStore.getState())).toBe('a.md')
  })
})

describe('markdownView (R22)', () => {
  it('keeps the view of each path after its window closes, until a project switch', () => {
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().setMarkdownView('a.md', 'raw')
    useWindowStore.getState().close('a.md')
    expect(useWindowStore.getState().markdownView).toEqual({ 'a.md': 'raw' })
    useWindowStore.getState().reset()
    expect(useWindowStore.getState().markdownView).toEqual({})
  })
})
