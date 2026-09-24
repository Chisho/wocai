import { beforeEach, describe, expect, it } from 'vitest'

import { clampGeometry, hasDirtyWindow, nextGeometry, useWindowStore } from './windowStore'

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
  it('cascades later windows away from the first, clamped into the viewport', () => {
    const first = nextGeometry(0)
    const second = nextGeometry(1)
    expect(second.position.x).toBeGreaterThan(first.position.x)
    expect(second.position.y).toBeGreaterThan(first.position.y)
    expect(first.position.x + first.size.width).toBeLessThanOrEqual(window.innerWidth)
    expect(first.position.y + first.size.height).toBeLessThanOrEqual(window.innerHeight)
  })

  it('wraps the cascade back toward the corner rather than walking off screen', () => {
    const early = nextGeometry(0)
    const wrapped = nextGeometry(10)
    expect(wrapped.position).toEqual(early.position)
  })
})

describe('windowStore', () => {
  it("tracks each window's dirty flag, and hasDirtyWindow sees any of them (I-3)", () => {
    useWindowStore.getState().open('a.md')
    useWindowStore.getState().open('b.md')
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
    useWindowStore.getState().open('agents/a/soul.md')
    const win = useWindowStore.getState().windows['agents/a/soul.md']
    expect(win).toBeDefined()
    expect(win.minimized).toBe(false)
    expect(win.size.width).toBeGreaterThan(0)
  })

  it('opening an already-open path focuses it instead of creating a second window', () => {
    useWindowStore.getState().open('a.md')
    useWindowStore.getState().open('b.md')
    const zBefore = useWindowStore.getState().windows['a.md'].z
    useWindowStore.getState().open('a.md')
    expect(Object.keys(useWindowStore.getState().windows)).toEqual(['a.md', 'b.md'])
    expect(useWindowStore.getState().windows['a.md'].z).toBeGreaterThan(zBefore)
  })

  it('opening a minimized window restores it', () => {
    useWindowStore.getState().open('a.md')
    useWindowStore.getState().minimize('a.md')
    expect(useWindowStore.getState().windows['a.md'].minimized).toBe(true)
    useWindowStore.getState().open('a.md')
    expect(useWindowStore.getState().windows['a.md'].minimized).toBe(false)
  })

  it('focus brings one window above another without touching its geometry', () => {
    useWindowStore.getState().open('a.md')
    useWindowStore.getState().open('b.md')
    const position = useWindowStore.getState().windows['a.md'].position
    useWindowStore.getState().focus('a.md')
    const state = useWindowStore.getState()
    expect(state.windows['a.md'].z).toBeGreaterThan(state.windows['b.md'].z)
    expect(state.windows['a.md'].position).toEqual(position)
  })

  it('move and resize update one window in place', () => {
    useWindowStore.getState().open('a.md')
    useWindowStore.getState().move('a.md', { x: 10, y: 20 })
    expect(useWindowStore.getState().windows['a.md'].position).toEqual({ x: 10, y: 20 })
    useWindowStore.getState().resize('a.md', { width: 300, height: 200 }, { x: 5, y: 5 })
    expect(useWindowStore.getState().windows['a.md'].size).toEqual({ width: 300, height: 200 })
    expect(useWindowStore.getState().windows['a.md'].position).toEqual({ x: 5, y: 5 })
  })

  it('minimize then restore round-trips, restoring also focuses it', () => {
    useWindowStore.getState().open('a.md')
    useWindowStore.getState().open('b.md')
    useWindowStore.getState().minimize('a.md')
    expect(useWindowStore.getState().windows['a.md'].minimized).toBe(true)
    useWindowStore.getState().restore('a.md')
    const state = useWindowStore.getState()
    expect(state.windows['a.md'].minimized).toBe(false)
    expect(state.windows['a.md'].z).toBeGreaterThan(state.windows['b.md'].z)
  })

  it('close drops the window entirely', () => {
    useWindowStore.getState().open('a.md')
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
    useWindowStore.getState().open('a.md')
    useWindowStore.getState().open('b.md')
    useWindowStore.getState().reset()
    expect(useWindowStore.getState().windows).toEqual({})
  })

  it('clampAll pulls a window back into a shrunk viewport', () => {
    useWindowStore.getState().open('a.md')
    useWindowStore.getState().move('a.md', { x: 900, y: 700 })
    useWindowStore.getState().resize('a.md', { width: 400, height: 300 })
    useWindowStore.getState().clampAll({ width: 640, height: 480 })
    expect(useWindowStore.getState().windows['a.md'].position).toEqual({ x: 240, y: 180 })
    expect(useWindowStore.getState().windows['a.md'].size).toEqual({ width: 400, height: 300 })
  })

  it('clampAll is a no-op (same state reference) when every window already fits', () => {
    useWindowStore.getState().open('a.md')
    const before = useWindowStore.getState()
    useWindowStore.getState().clampAll({ width: 1280, height: 800 })
    expect(useWindowStore.getState()).toBe(before)
  })
})
