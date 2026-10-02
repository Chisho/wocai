/**
 * Keyboard shortcuts that a browser can keep for itself (R19). The key is in
 * the primary form (Cmd on macOS, Ctrl elsewhere). Playwright sends key
 * events to the page, so it cannot see a browser's own accelerators. The
 * probe ran in Chrome on Windows on 2026-10-02: Chrome takes Ctrl+E for its
 * address bar when the keyboard focus is outside the page's own handler. The
 * ruling is to keep Ctrl+E and to catch it at the document while a Markdown
 * window is active (`FileWindow`). The "All projects" key is removed: other
 * software on the user's machine takes it.
 */
export interface ShortcutKey {
  /** 'primary': Cmd on macOS, Ctrl on Windows and Linux. 'alt': Alt (Option on macOS). */
  modifier: 'primary' | 'alt'
  key: 'e'
  shift: boolean
  /** As the platform writes it: "⌘E", "Ctrl+E", "⌥⇧E", "Alt+Shift+E". */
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

/** The raw or the rendered view of a Markdown file window. */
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
