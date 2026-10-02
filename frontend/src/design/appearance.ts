/**
 * The user's appearance (SPEC §4, Settings → Appearance): the theme, the
 * accent and the text size, kept on the server in the user's settings
 * (`userStore`). Applied as three attributes on `<html>`; the generated
 * `tokens.css` reads them. Every component reads only tokens, so one change
 * here restyles the whole app.
 */
export type Theme = 'light' | 'dark' | 'auto'
export type Accent = 'blue' | 'purple' | 'pink' | 'orange' | 'green' | 'graphite'
export type TextSize = 'small' | 'default' | 'large' | 'larger'

export interface Appearance {
  theme: Theme
  accent: Accent
  text_size: TextSize
}

export const DEFAULT_APPEARANCE: Appearance = { theme: 'auto', accent: 'blue', text_size: 'default' }

export const ACCENTS: readonly Accent[] = ['blue', 'purple', 'pink', 'orange', 'green', 'graphite']

export const TEXT_SIZES: readonly TextSize[] = ['small', 'default', 'large', 'larger']

/** Automatic removes `data-theme`: `tokens.css` then follows
 *  `prefers-color-scheme`. The accent and the text size are always set. */
export function applyAppearance(a: Appearance, root: HTMLElement = document.documentElement): void {
  if (a.theme === 'auto') root.removeAttribute('data-theme')
  else root.setAttribute('data-theme', a.theme)
  root.setAttribute('data-accent', a.accent)
  root.setAttribute('data-text-size', a.text_size)
}

/** The text size now on `root`; the default for a missing or unknown value. */
export function currentTextSize(root: HTMLElement = document.documentElement): TextSize {
  const value = root.getAttribute('data-text-size')
  return TEXT_SIZES.find((size) => size === value) ?? DEFAULT_APPEARANCE.text_size
}
