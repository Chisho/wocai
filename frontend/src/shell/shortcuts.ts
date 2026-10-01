/**
 * Keyboard shortcuts that a browser can keep for itself (R19). Both keys are
 * in the primary form (Cmd on macOS, Ctrl elsewhere). The probe of Task 8
 * (the line under R19 in .docs/plans/phase-9-interface-redesign.md) is not
 * run yet: Playwright sends key events to the page, so it cannot see a
 * browser's own accelerators. If Chromium or Firefox keeps a key, change that
 * constant to its Alt form (`shortcut('alt', 'e', false)` or
 * `shortcut('alt', 'o', true)`).
 */
export interface ShortcutKey {
  /** 'primary': Cmd on macOS, Ctrl on Windows and Linux. 'alt': Alt (Option on macOS). */
  modifier: 'primary' | 'alt'
  key: 'e' | 'o'
  shift: boolean
  /** As the platform writes it: "⌘E", "Ctrl+E", "⌥⇧O", "Alt+Shift+O". */
  label: string
}

export function isMac(platform: string = navigator.platform): boolean {
  return /Mac|iPhone|iPad/.test(platform)
}

export function shortcutLabel(
  modifier: ShortcutKey['modifier'],
  key: ShortcutKey['key'],
  shift: boolean,
  mac: boolean = isMac(),
): string {
  const letter = key.toUpperCase()
  if (mac) return `${modifier === 'alt' ? '⌥' : ''}${shift ? '⇧' : ''}${modifier === 'primary' ? '⌘' : ''}${letter}`
  return [modifier === 'primary' ? 'Ctrl' : 'Alt', shift ? 'Shift' : null, letter].filter(Boolean).join('+')
}

function shortcut(modifier: ShortcutKey['modifier'], key: ShortcutKey['key'], shift: boolean): ShortcutKey {
  return { modifier, key, shift, label: shortcutLabel(modifier, key, shift) }
}

/** "All projects…" in the project switcher (Task 13). */
export const ALL_PROJECTS_KEY: ShortcutKey = shortcut('primary', 'o', true)

/** The raw or the rendered view of a Markdown file window (Task 11). */
export const MARKDOWN_TOGGLE_KEY: ShortcutKey = shortcut('primary', 'e', false)

interface KeyPress {
  code: string
  metaKey: boolean
  ctrlKey: boolean
  shiftKey: boolean
  altKey: boolean
}

/** True when `event` is `shortcut`, with no other modifier held. It reads
 *  `event.code`, the physical key: with Alt, macOS types a dead key. */
export function matchesKey(event: KeyPress, shortcut: ShortcutKey, mac: boolean = isMac()): boolean {
  const primary = mac ? event.metaKey : event.ctrlKey
  const other = mac ? event.ctrlKey : event.metaKey
  const wantsPrimary = shortcut.modifier === 'primary'
  return (
    event.code === `Key${shortcut.key.toUpperCase()}` &&
    primary === wantsPrimary &&
    event.altKey === !wantsPrimary &&
    !other &&
    event.shiftKey === shortcut.shift
  )
}
