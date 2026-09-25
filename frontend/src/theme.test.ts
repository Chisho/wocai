import { readFileSync } from 'node:fs'
import path from 'node:path'

import { describe, expect, it } from 'vitest'

/**
 * The AA contrast of every text/surface pair `app.css` uses (D13, TASK-059),
 * computed from the `:root` tokens themselves — so a token edit that breaks
 * a pair fails here, not in a user's eyes. A token with alpha (the ink scale,
 * `--accent-muted`) is blended over what it sits on first, the way the
 * browser paints it. Paths resolve from `process.cwd()` (`frontend/`), the
 * same as `api/generated.test.ts`.
 */

type Rgba = [number, number, number, number]
type Rgb = [number, number, number]

const css = readFileSync(path.resolve(process.cwd(), 'src/app.css'), 'utf8')

function rootTokens(source: string): Map<string, string> {
  const block = /:root\s*\{([^}]*)\}/.exec(source)
  if (!block) throw new Error('app.css has no :root block')
  const tokens = new Map<string, string>()
  for (const match of block[1].matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) tokens.set(match[1], match[2].trim())
  return tokens
}

const tokens = rootTokens(css)

function parseColor(value: string): Rgba {
  const hex = /^#([0-9a-f]{6})$/i.exec(value)
  if (hex) {
    const n = parseInt(hex[1], 16)
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255, 1]
  }
  const rgba = /^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$/i.exec(value)
  if (rgba) return [Number(rgba[1]), Number(rgba[2]), Number(rgba[3]), rgba[4] === undefined ? 1 : Number(rgba[4])]
  throw new Error(`not a colour: ${value}`)
}

function token(name: string): Rgba {
  const value = tokens.get(name)
  if (value === undefined) throw new Error(`no token ${name}`)
  return parseColor(value)
}

function over(top: Rgba, below: Rgb): Rgb {
  const a = top[3]
  return [0, 1, 2].map((i) => top[i] * a + below[i] * (1 - a)) as Rgb
}

/** An opaque surface, or a translucent layer painted over one. */
function surface(name: string, base?: string): Rgb {
  const color = token(name)
  if (color[3] === 1) return [color[0], color[1], color[2]]
  if (!base) throw new Error(`${name} is translucent; name the surface under it`)
  return over(color, surface(base))
}

function luminance([r, g, b]: Rgb): number {
  const channel = (c: number) => {
    const s = c / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
}

function contrast(fg: string, bg: Rgb): number {
  const a = luminance(over(token(fg), bg))
  const b = luminance(bg)
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
}

const ALL_SURFACES = ['--surface-0', '--surface-1', '--surface-2', '--surface-3', '--surface-4']
// Where a state or type colour appears as text: panels (1), cards, nodes and
// the editor (2), hover and title bars (3) — never on surface-4.
const TEXT_SURFACES = ['--surface-0', '--surface-1', '--surface-2', '--surface-3']

interface Pair {
  fg: string
  bg: Rgb
  where: string
}

const pairs: Pair[] = []
const on = (fgs: string[], bgs: string[]) => {
  for (const fg of fgs) for (const bg of bgs) pairs.push({ fg, bg: surface(bg), where: bg })
}

// Body text, secondary text, hints and placeholders, links: on every surface.
on(['--ink-1', '--ink-2', '--ink-3', '--accent-text'], ALL_SURFACES)
// Status words (errors, warnings, "finished") and the type accents used as
// badge and syntax colours.
on(['--state-error', '--state-warning', '--state-ok'], TEXT_SURFACES)
on(['--accent-agent', '--accent-stage', '--accent-input', '--accent-output', '--accent-script'], TEXT_SURFACES)
// A primary button's label.
pairs.push({ fg: '--on-accent', bg: surface('--accent'), where: '--accent' })
pairs.push({ fg: '--on-accent', bg: surface('--accent-hover'), where: '--accent-hover' })
// Text on an accent-muted layer: the user's chat bubble and toggles (over
// surface-1), a running stage row, the stage timeline's running row and the
// editor's selection (over surface-2), the View menu's hovered row (over
// surface-3).
for (const base of ['--surface-1', '--surface-2', '--surface-3']) {
  for (const fg of ['--ink-1', '--ink-2', '--ink-3', '--accent-text']) {
    pairs.push({ fg, bg: surface('--accent-muted', base), where: `--accent-muted over ${base}` })
  }
}

describe('theme tokens', () => {
  it.each(pairs.map((p) => [p.fg, p.where, p] as const))('%s on %s meets 4.5:1', (_fg, _where, pair) => {
    expect(contrast(pair.fg, pair.bg)).toBeGreaterThanOrEqual(4.5)
  })

  // Non-text UI (WCAG 1.4.11): the focus ring and the running/selected
  // accent border against every surface they are drawn on.
  it.each(TEXT_SURFACES)('the accent focus ring on %s meets 3:1', (bg) => {
    expect(contrast('--accent', surface(bg))).toBeGreaterThanOrEqual(3)
  })

  // The selected node's border (fix round 1): accent against the canvas it
  // stands on and the card it outlines.
  it.each(['--surface-0', '--surface-2'])('the selected-node accent border on %s meets 3:1', (bg) => {
    expect(contrast('--accent', surface(bg))).toBeGreaterThanOrEqual(3)
  })

  it('keeps the state and error colours distinguishable from the surfaces they mark', () => {
    for (const fg of ['--state-error', '--state-ok', '--state-running', '--state-warning']) {
      expect(contrast(fg, surface('--surface-2'))).toBeGreaterThanOrEqual(3)
    }
  })

  it('never uses pure white for text', () => {
    for (const name of ['--ink-1', '--ink-2', '--ink-3']) expect(token(name)[3]).toBeLessThan(1)
  })
})
