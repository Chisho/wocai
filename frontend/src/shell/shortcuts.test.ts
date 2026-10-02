import { describe, expect, it } from 'vitest'

import { MARKDOWN_TOGGLE_KEY, matchesKey, shortcutLabel, type ShortcutKey } from './shortcuts'

const PRIMARY_E: ShortcutKey = { modifier: 'primary', key: 'e', shift: false, label: 'Ctrl+E' }
const ALT_SHIFT_E: ShortcutKey = { modifier: 'alt', key: 'e', shift: true, label: 'Alt+Shift+E' }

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

  it('reads the physical key, so the Alt form matches on macOS too (Alt+E types a dead key there)', () => {
    expect(matchesKey(press({ altKey: true, shiftKey: true }), ALT_SHIFT_E, true)).toBe(true)
    expect(matchesKey(press({ altKey: true, shiftKey: true }), ALT_SHIFT_E, false)).toBe(true)
    expect(matchesKey(press({ ctrlKey: true, shiftKey: true }), ALT_SHIFT_E, false)).toBe(false)
  })
})

describe('shortcutLabel', () => {
  it('writes a shortcut as the platform does', () => {
    expect(shortcutLabel('primary', 'e', false, true)).toBe('⌘E')
    expect(shortcutLabel('primary', 'e', false, false)).toBe('Ctrl+E')
    expect(shortcutLabel('primary', 'e', true, false)).toBe('Ctrl+Shift+E')
    expect(shortcutLabel('alt', 'e', true, true)).toBe('⌥⇧E')
    expect(shortcutLabel('alt', 'e', true, false)).toBe('Alt+Shift+E')
  })
})

describe('the R19 key', () => {
  it('is Cmd/Ctrl+E, labelled for this platform', () => {
    expect(MARKDOWN_TOGGLE_KEY).toMatchObject({ modifier: 'primary', key: 'e', shift: false })
    expect(MARKDOWN_TOGGLE_KEY.label).toBe(
      shortcutLabel(MARKDOWN_TOGGLE_KEY.modifier, MARKDOWN_TOGGLE_KEY.key, MARKDOWN_TOGGLE_KEY.shift),
    )
  })
})
