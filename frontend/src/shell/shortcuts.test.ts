import { describe, expect, it } from 'vitest'

import { ALL_PROJECTS_KEY, MARKDOWN_TOGGLE_KEY, matchesKey, shortcutLabel, type ShortcutKey } from './shortcuts'

const PRIMARY_E: ShortcutKey = { modifier: 'primary', key: 'e', shift: false, label: 'Ctrl+E' }
const ALT_SHIFT_O: ShortcutKey = { modifier: 'alt', key: 'o', shift: true, label: 'Alt+Shift+O' }

const press = (over: Partial<{ code: string; metaKey: boolean; ctrlKey: boolean; shiftKey: boolean; altKey: boolean }>) => ({
  code: 'KeyE',
  metaKey: false,
  ctrlKey: false,
  shiftKey: false,
  altKey: false,
  ...over,
})

describe('matchesKey', () => {
  it('reads Ctrl on Windows and Linux, Cmd on macOS, and refuses any other modifier', () => {
    expect(matchesKey(press({ ctrlKey: true }), PRIMARY_E, false)).toBe(true)
    expect(matchesKey(press({ metaKey: true }), PRIMARY_E, true)).toBe(true)
    expect(matchesKey(press({ ctrlKey: true }), PRIMARY_E, true)).toBe(false)
    expect(matchesKey(press({ ctrlKey: true, shiftKey: true }), PRIMARY_E, false)).toBe(false)
    expect(matchesKey(press({ ctrlKey: true, altKey: true }), PRIMARY_E, false)).toBe(false)
    expect(matchesKey(press({}), PRIMARY_E, false)).toBe(false)
  })

  it('reads the physical key, so the Alt form matches on macOS too (Alt+O types a dead key there)', () => {
    expect(matchesKey(press({ code: 'KeyO', altKey: true, shiftKey: true }), ALT_SHIFT_O, true)).toBe(true)
    expect(matchesKey(press({ code: 'KeyO', altKey: true, shiftKey: true }), ALT_SHIFT_O, false)).toBe(true)
    expect(matchesKey(press({ code: 'KeyO', ctrlKey: true, shiftKey: true }), ALT_SHIFT_O, false)).toBe(false)
  })
})

describe('shortcutLabel', () => {
  it('writes a shortcut as the platform does', () => {
    expect(shortcutLabel('primary', 'e', false, true)).toBe('⌘E')
    expect(shortcutLabel('primary', 'e', false, false)).toBe('Ctrl+E')
    expect(shortcutLabel('primary', 'o', true, true)).toBe('⇧⌘O')
    expect(shortcutLabel('primary', 'o', true, false)).toBe('Ctrl+Shift+O')
    expect(shortcutLabel('alt', 'o', true, true)).toBe('⌥⇧O')
    expect(shortcutLabel('alt', 'o', true, false)).toBe('Alt+Shift+O')
  })
})

describe('the R19 keys', () => {
  it('are E and Shift+O, with Cmd/Ctrl or with Alt, each labelled for this platform', () => {
    expect(MARKDOWN_TOGGLE_KEY).toMatchObject({ key: 'e', shift: false })
    expect(ALL_PROJECTS_KEY).toMatchObject({ key: 'o', shift: true })
    for (const shortcut of [MARKDOWN_TOGGLE_KEY, ALL_PROJECTS_KEY]) {
      expect(shortcut.label).toBe(shortcutLabel(shortcut.modifier, shortcut.key, shortcut.shift))
    }
  })
})
