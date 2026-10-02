import { readFileSync } from 'node:fs'
import path from 'node:path'

import { describe, expect, it } from 'vitest'

import { ACCENTS } from './design/appearance'

/**
 * WCAG AA for every pair `.docs/design-system/brand.md` names (SPEC §4,
 * Phase 9), computed from `tokens.json` itself, in both themes and with all
 * six accents: text 4.5:1 on every surface and tint it sits on; focus rings,
 * selection and running borders, type-colour icons and wires 3:1. A token
 * with alpha (`surface-float`) is composited over what it sits on first, the
 * way the browser paints it. Paths resolve from `process.cwd()` (`frontend/`).
 */

type Rgb = [number, number, number]
type Rgba = [number, number, number, number]
type ThemeId = 'light' | 'dark'

interface ColorToken {
  name: string
  value: Record<ThemeId, string>
}

const tokensFile = path.resolve(process.cwd(), '../.docs/design-system/tokens.json')
const COLORS = (JSON.parse(readFileSync(tokensFile, 'utf8')) as { color: { tokens: ColorToken[] } }).color.tokens
const THEMES: ThemeId[] = ['light', 'dark']
const SURFACES = ['surface-0', 'surface-1', 'surface-2', 'surface-3', 'surface-4']
const TEXT = ['text-primary', 'text-secondary', 'text-tertiary']
const STATUS = ['status-success', 'status-danger', 'status-warning']
const TYPES = ['type-agent', 'type-stage', 'type-input', 'type-output', 'type-script']
const SYNTAX = [
  'syntax-keyword',
  'syntax-string',
  'syntax-number',
  'syntax-comment',
  'syntax-function',
  'syntax-heading',
  'syntax-link',
]
const ACCENT_PARTS = ['fill', 'text', 'ring', 'tint', 'fill-hover']
const REFERENCE = /^\{([a-z0-9-]+)\}$/

function value(name: string, theme: ThemeId): string {
  const token = COLORS.find((t) => t.name === name)
  if (!token) throw new Error(`no token ${name}`)
  const raw = token.value[theme]
  const reference = REFERENCE.exec(raw)
  return reference ? value(reference[1], theme) : raw
}

function parseColor(raw: string): Rgba {
  const hex = /^#([0-9a-f]{6})$/i.exec(raw)
  if (hex) {
    const n = parseInt(hex[1], 16)
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255, 1]
  }
  const rgba = /^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$/i.exec(raw)
  if (rgba) return [Number(rgba[1]), Number(rgba[2]), Number(rgba[3]), rgba[4] === undefined ? 1 : Number(rgba[4])]
  throw new Error(`not a colour: ${raw}`)
}

const color = (name: string, theme: ThemeId): Rgba => parseColor(value(name, theme))

function opaque(name: string, theme: ThemeId): Rgb {
  const [r, g, b, a] = color(name, theme)
  if (a !== 1) throw new Error(`${name} is translucent; composite it over a surface first`)
  return [r, g, b]
}

function over(top: Rgba, below: Rgb): Rgb {
  const a = top[3]
  return [0, 1, 2].map((i) => top[i] * a + below[i] * (1 - a)) as Rgb
}

function luminance([r, g, b]: Rgb): number {
  const channel = (c: number) => {
    const s = c / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
}

function contrast(fg: Rgba, bg: Rgb): number {
  const a = luminance(over(fg, bg))
  const b = luminance(bg)
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
}

interface Pair {
  label: string
  theme: ThemeId
  fg: string
  bg: Rgb
  min: number
}

function pairsOf(theme: ThemeId): Pair[] {
  const pairs: Pair[] = []
  const add = (fg: string, on: string, bg: Rgb, min: number) =>
    pairs.push({ label: `${theme}: ${fg} on ${on} meets ${min}:1`, theme, fg, bg, min })

  for (const surface of SURFACES) {
    const bg = opaque(surface, theme)
    for (const fg of [...TEXT, ...STATUS]) add(fg, surface, bg, 4.5)
    for (const fg of TYPES) add(fg, surface, bg, 3)
    const float = over(color('surface-float', theme), bg)
    for (const fg of TEXT) add(fg, `surface-float over ${surface}`, float, 4.5)
    for (const accent of ACCENTS) {
      add(`accent-${accent}-text`, surface, bg, 4.5)
      add(`accent-${accent}-ring`, surface, bg, 3)
    }
  }
  for (const accent of ACCENTS) {
    const tint = opaque(`accent-${accent}-tint`, theme)
    for (const fg of [...TEXT, `accent-${accent}-text`]) add(fg, `accent-${accent}-tint`, tint, 4.5)
    add('text-on-accent', `accent-${accent}-fill`, opaque(`accent-${accent}-fill`, theme), 4.5)
    add('text-on-accent', `accent-${accent}-fill-hover`, opaque(`accent-${accent}-fill-hover`, theme), 4.5)
  }
  add('wire', 'surface-0', opaque('surface-0', theme), 3)
  for (const surface of ['surface-2', 'surface-3']) {
    for (const fg of SYNTAX) add(fg, surface, opaque(surface, theme), 4.5)
  }
  return pairs
}

const PAIRS = THEMES.flatMap(pairsOf)

describe('contrast, both themes, all six accents', () => {
  it.each(PAIRS.map((pair) => [pair.label, pair] as const))('%s', (_label, pair) => {
    expect(contrast(color(pair.fg, pair.theme), pair.bg)).toBeGreaterThanOrEqual(pair.min)
  })
})

describe('the accent tokens', () => {
  it('every accent has a fill, text, ring, tint and hover fill in both themes', () => {
    for (const theme of THEMES) {
      for (const accent of ACCENTS) {
        for (const part of ACCENT_PARTS) expect(() => color(`accent-${accent}-${part}`, theme)).not.toThrow()
      }
    }
  })

  it('the current-accent aliases point at Blue, the default', () => {
    for (const part of ACCENT_PARTS) {
      const alias = COLORS.find((t) => t.name === `accent-${part}`)
      expect(alias?.value).toEqual({ light: `{accent-blue-${part}}`, dark: `{accent-blue-${part}}` })
    }
  })

  it('a hover fill is darker than its fill in light, and lighter in dark', () => {
    for (const accent of ACCENTS) {
      const fill = (theme: ThemeId) => luminance(opaque(`accent-${accent}-fill`, theme))
      const hover = (theme: ThemeId) => luminance(opaque(`accent-${accent}-fill-hover`, theme))
      expect(hover('light')).toBeLessThan(fill('light'))
      expect(hover('dark')).toBeGreaterThan(fill('dark'))
    }
  })
})

describe('the generated stylesheet', () => {
  const css = readFileSync(path.resolve(process.cwd(), 'src/design/tokens.css'), 'utf8').replace(/\r\n/g, '\n')

  function declarationsOf(selector: string): string[] {
    const start = css.indexOf(`${selector} {`)
    if (start < 0) throw new Error(`tokens.css has no block ${selector}`)
    const body = css.slice(css.indexOf('{', start) + 1, css.indexOf('}', start))
    return body
      .split('\n')
      .map((line) => line.trim())
      .filter((line) => line !== '')
  }

  it('the Automatic dark block equals the Dark block', () => {
    expect(declarationsOf(':root:not([data-theme])')).toEqual(declarationsOf('[data-theme="dark"]'))
  })
})
