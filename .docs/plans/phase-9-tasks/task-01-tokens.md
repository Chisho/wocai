### Task 1: Token layer

Contract note: the contract maps `--accent` and `--state-running` to `--accent-fill` in every place. That target fails the 3:1 rule for a ring in dark (blue fill on `surface-3`: 2.4:1). The migration script maps them by the property they colour: a fill (`background`, `background-color`, `accent-color`, `fill`) gets `--accent-fill`, `color` gets `--accent-text`, every outline, border, box-shadow and `--dv-*` colour gets `--accent-ring` (brand.md: "accent-ring for focus, selection borders and the running-stage ring").
Contract note: "dark = 8 % lighter" gives a hover fill under 4.5:1 with `text-on-accent` for four accents (blue 4.38, purple 4.48, orange 4.19, green 4.31). The dark hover values below are lighter by the largest whole percent, 8 % or less, that keeps 4.5:1 (blue 6 %, purple 7 %, pink 8 %, orange 3 %, green 5 %, graphite 8 %). The light values are 8 % darker, as the contract says.
Contract note: `--line-1` and `--line-2` both become `--hairline`; `--line-3` becomes `--hairline-strong`. A field at rest gets `--hairline-strong` by a hand edit (TextField.md).
Contract note (from the coordinator): this task copies the shared design-system classes `.wc-btn`, `.wc-icon-btn`, `.wc-field`, `.wc-seg`, `.wc-dot`, `.wc-list-row`, `.wc-menu`, `.wc-menu-item`, `.wc-toast` and `.wc-dialog` (with the `.wc-float`, `.wc-list`, `.wc-check`, `.wc-key`, `.wc-menu-sep`, `.wc-menu-label` and `.wc-scrim` that go with them) from `.docs/design-system/components.css` into `app.css`, on the new tokens, without the preview-only `data-demo` selectors. Later tasks use them and do not copy them. The primary button's hover uses `--accent-fill-hover` (R16), not `filter: brightness()`.
Contract note: R5 ("`canvas/fitOnOpen.ts` is tuned again for the four sizes") has no other task. This task does it: `OPEN_MIN_ZOOM` is replaced by `openMinZoom(textSize)`, and `appearance.ts` also exports `currentTextSize()`.

**Agent:** frontend-developer.

**Files:**
- Modify: `.docs/design-system/tokens.json:140-363` (13 hover tokens), `.docs/design-system/tokens.css:20-47, 86-113, 153-180` (the same 13 lines in each theme block), `.docs/design-system/README.md:16` ("58 colors" → "65 colors")
- Create: `frontend/scripts/gen-tokens.mjs`, `frontend/src/design/tokens.css` (generated, committed), `frontend/src/design/appearance.ts`
- Modify: `frontend/package.json:6-14` (`gen:tokens`), `:15-32` (`lucide-react`)
- Modify: `frontend/src/main.tsx:1-11`
- Modify: `frontend/src/app.css` (all of it: `:1-89` deleted, every variable renamed, hand edits at the blocks named in Step 6)
- Modify: `frontend/src/windows/editorTheme.ts:1-102` (rewrite)
- Modify: `frontend/src/shell/Layout.tsx:2-12, 300`
- Modify: `frontend/src/canvas/fitOnOpen.ts:84-120`, `frontend/src/canvas/Canvas.tsx:27, 178`
- Test: `frontend/src/design/tokens.test.ts` (new), `frontend/src/design/appearance.test.ts` (new), `frontend/src/theme.test.ts` (rewrite), `frontend/src/colorLiterals.test.ts:6-14, 96-104, 128-131`, `frontend/src/canvas/fitOnOpen.test.ts` (extend)

**Interfaces:**
- Consumes: nothing.
- Produces: `tokens.json` color tokens `accent-<name>-fill-hover` (6 accents, light and dark) and `accent-fill-hover` (alias `{accent-blue-fill-hover}`); `npm run gen:tokens` → `frontend/src/design/tokens.css`; `src/design/appearance.ts` with `Theme`, `Accent`, `TextSize`, `Appearance`, `DEFAULT_APPEARANCE`, `ACCENTS`, `TEXT_SIZES`, `applyAppearance(a, root?)` exactly as the contract says, plus `currentTextSize(root?) => TextSize`; the CSS variables `--fs-caption`, `--fs-secondary`, `--fs-body`, `--fs-title`, `--fs-heading`, `--fs-mono` (set by `[data-text-size]`), and `--accent-fill`, `--accent-text`, `--accent-ring`, `--accent-tint`, `--accent-fill-hover` (set by `[data-accent]`); the shared CSS classes `.wc-float`, `.wc-btn` (`.primary`, `.plain`, `.danger`, `.lg`), `.wc-icon-btn`, `.wc-field`, `.wc-select`, `.wc-seg`, `.wc-dot` (`.success`, `.danger`, `.warning`, `.running`, `.idle`), `.wc-list`, `.wc-list-row`, `.wc-menu`, `.wc-menu-item`, `.wc-check`, `.wc-key`, `.wc-menu-sep`, `.wc-menu-label`, `.wc-toast`, `.wc-scrim`, `.wc-dialog`, plus `.visually-hidden` and `.lucide` (stroke 1.5); `canvas/fitOnOpen.ts` `BODY_PX`, `READABLE_BODY_PX`, `openMinZoom(size)`, `openingViewport(bounds, pane, minZoom)`; `lucide-react` in `dependencies`.

- [ ] **Step 1: Add the hover tokens to the design system**

Write this one-off script to a temporary file outside the repository (for example `"$TMPDIR/add-hover-tokens.mjs"`) and run it from the repository root: `node "$TMPDIR/add-hover-tokens.mjs"`. Do not commit the script.

```js
// One-off (Phase 9, Task 1, R16): adds accent-<name>-fill-hover and accent-fill-hover
// to tokens.json and to the reference tokens.css. Run from the repository root.
import { readFileSync, writeFileSync } from 'node:fs'

// [light: 8 % darker than the fill, dark: lighter by the largest whole percent up to
//  8 % that keeps text-on-accent at 4.5:1 or more]
const HOVER = {
  blue: ['#005abc', '#1977d4'],
  purple: ['#7f35aa', '#a152cd'],
  pink: ['#b72249', '#d43967'],
  orange: ['#a24a00', '#b55f08'],
  green: ['#1c7130', '#2c8644'],
  graphite: ['#555559', '#6f6f74'],
}
const NAMES = { blue: 'Blue (the default)', purple: 'Purple', pink: 'Pink', orange: 'Orange', green: 'Green', graphite: 'Graphite' }

const jsonFile = '.docs/design-system/tokens.json'
const json = JSON.parse(readFileSync(jsonFile, 'utf8'))
const tokens = []
for (const token of json.color.tokens) {
  tokens.push(token)
  const fill = /^accent-([a-z]+)-fill$/.exec(token.name)
  if (fill && HOVER[fill[1]]) {
    const [light, dark] = HOVER[fill[1]]
    tokens.push({
      name: `accent-${fill[1]}-fill-hover`,
      value: { light, dark },
      usage: `${NAMES[fill[1]]} accent fill on hover: the primary button and the selected accent segment under the pointer, with text-on-accent on it. Light: 8 % darker than the fill; dark: lighter, but never under 4.5:1 with text-on-accent.`,
    })
  }
  if (token.name === 'accent-fill') {
    tokens.push({
      name: 'accent-fill-hover',
      value: { light: '{accent-blue-fill-hover}', dark: '{accent-blue-fill-hover}' },
      usage: 'The current accent fill on hover. Points at the accent the user chose in Settings > Appearance.',
    })
  }
}
json.color.tokens = tokens
// tokens.json has no newline at its end; keep it so.
writeFileSync(jsonFile, JSON.stringify(json, null, 2))

const cssFile = '.docs/design-system/tokens.css'
let theme = 'light'
const lines = []
for (const line of readFileSync(cssFile, 'utf8').split('\n')) {
  if (line.startsWith('[data-theme="dark"]')) theme = 'dark'
  lines.push(line)
  const fill = /^(\s*)--accent-([a-z]+)-fill: [^;]+;$/.exec(line)
  if (fill && HOVER[fill[2]]) lines.push(`${fill[1]}--accent-${fill[2]}-fill-hover: ${HOVER[fill[2]][theme === 'light' ? 0 : 1]};`)
  const alias = /^(\s*)--accent-fill: var\(--accent-blue-fill\);$/.exec(line)
  if (alias) lines.push(`${alias[1]}--accent-fill-hover: var(--accent-blue-fill-hover);`)
}
writeFileSync(cssFile, lines.join('\n'))
console.log('add-hover-tokens: done')
```

Then in `.docs/design-system/README.md:16` change "58 colors in two themes" to "65 colors in two themes".

Checks: `node -e "const t=require('./.docs/design-system/tokens.json').color.tokens;console.log(t.filter(x=>x.name.endsWith('fill-hover')).length)"` → `7` (six accents and the alias); `grep -c "fill-hover" .docs/design-system/tokens.css` → `21` (seven lines in each of the three theme blocks); `git diff --stat .docs/design-system/tokens.json` shows only added lines.

- [ ] **Step 2: Install lucide-react and add the generator script entry**

```bash
cd frontend && npm install lucide-react
```

In `frontend/package.json` `scripts`, after `"gen:api"`, add:

```json
    "gen:tokens": "node scripts/gen-tokens.mjs"
```

- [ ] **Step 3: Write the failing tests**

`frontend/src/design/tokens.test.ts` (new):

```ts
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, it } from 'vitest'

import { ACCENTS, TEXT_SIZES } from './appearance'

/**
 * `src/design/tokens.css` is generated from `.docs/design-system/tokens.json`
 * and committed (R17: `.docs` is not in the Docker build context). This
 * fails when someone edits tokens.json and does not run `npm run gen:tokens`,
 * or edits the generated file by hand. Paths resolve from `process.cwd()`
 * (`frontend/`), the same as `api/generated.test.ts`.
 */
const FRONTEND = process.cwd()
const committed = readFileSync(path.join(FRONTEND, 'src/design/tokens.css'), 'utf8').replace(/\r\n/g, '\n')

it('the committed tokens.css equals a fresh generation from tokens.json (else run npm run gen:tokens)', () => {
  const fresh = execFileSync(process.execPath, [path.join(FRONTEND, 'scripts/gen-tokens.mjs'), '--stdout'], {
    encoding: 'utf8',
  })
  expect(committed).toBe(fresh)
})

it('has a block for every accent and every text size that Settings offers', () => {
  for (const accent of ACCENTS) expect(committed).toContain(`[data-accent="${accent}"] {`)
  for (const size of TEXT_SIZES) expect(committed).toContain(`[data-text-size="${size}"] {`)
})

it('keeps the accent aliases out of the theme blocks, so data-accent wins in every theme', () => {
  const darkAuto = committed.slice(committed.indexOf(':root:not([data-theme]) {'))
  const darkAutoBlock = darkAuto.slice(0, darkAuto.indexOf('}'))
  expect(darkAutoBlock).not.toContain('--accent-fill:')
  expect(darkAutoBlock).toContain('--accent-blue-fill-hover:')
})
```

`frontend/src/design/appearance.test.ts` (new):

```ts
import { afterEach, describe, expect, it } from 'vitest'

import { ACCENTS, DEFAULT_APPEARANCE, TEXT_SIZES, applyAppearance, currentTextSize } from './appearance'

const root = document.documentElement

afterEach(() => {
  for (const name of ['data-theme', 'data-accent', 'data-text-size']) root.removeAttribute(name)
})

describe('applyAppearance', () => {
  it('sets the theme, the accent and the text size on <html>', () => {
    applyAppearance({ theme: 'dark', accent: 'purple', text_size: 'larger' })
    expect(root.getAttribute('data-theme')).toBe('dark')
    expect(root.getAttribute('data-accent')).toBe('purple')
    expect(root.getAttribute('data-text-size')).toBe('larger')
  })

  it('removes data-theme for Automatic, so prefers-color-scheme decides', () => {
    applyAppearance({ theme: 'light', accent: 'green', text_size: 'small' })
    applyAppearance(DEFAULT_APPEARANCE)
    expect(root.hasAttribute('data-theme')).toBe(false)
    expect(root.getAttribute('data-accent')).toBe('blue')
    expect(root.getAttribute('data-text-size')).toBe('default')
  })

  it('writes to the root it is given, and only there', () => {
    const element = document.createElement('div')
    applyAppearance({ theme: 'light', accent: 'orange', text_size: 'large' }, element)
    expect(element.getAttribute('data-theme')).toBe('light')
    expect(element.getAttribute('data-accent')).toBe('orange')
    expect(root.hasAttribute('data-accent')).toBe(false)
  })
})

describe('the choices', () => {
  it('offers six accents and four text sizes; the default is Automatic, Blue, Default', () => {
    expect(ACCENTS).toEqual(['blue', 'purple', 'pink', 'orange', 'green', 'graphite'])
    expect(TEXT_SIZES).toEqual(['small', 'default', 'large', 'larger'])
    expect(DEFAULT_APPEARANCE).toEqual({ theme: 'auto', accent: 'blue', text_size: 'default' })
  })
})

describe('currentTextSize', () => {
  it('reads data-text-size, and gives the default for a missing or an unknown value', () => {
    expect(currentTextSize()).toBe('default')
    root.setAttribute('data-text-size', 'large')
    expect(currentTextSize()).toBe('large')
    root.setAttribute('data-text-size', 'huge')
    expect(currentTextSize()).toBe('default')
  })
})
```

`frontend/src/theme.test.ts` (replace the whole file):

```ts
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
```

`frontend/src/colorLiterals.test.ts` — replace lines 6-14 (the doc comment and `SKIP`), lines 96-104 (`withoutRoot` and `readSource`) and the sample on line 129:

```ts
/**
 * Every colour goes through a token (Phase 9): no hex, rgb or hsl literal and
 * no named colour (`red`, `white`, …) anywhere in `src/` except in
 * `design/tokens.css`, which `npm run gen:tokens` generates from
 * `.docs/design-system/tokens.json`. Covers inline styles, React Flow props,
 * CodeMirror theme objects — anything a `.ts`, `.tsx` or `.css` file can
 * hold. `api/generated.ts` is generated from the backend schema and is
 * skipped too.
 */
const SRC = path.resolve(process.cwd(), 'src')
const SKIP = new Set([path.join(SRC, 'api', 'generated.ts'), path.join(SRC, 'design', 'tokens.css')])
```

```ts
function readSource(file: string): string {
  return readFileSync(file, 'utf8')
}
```

and in the live-pattern test:

```ts
  expect(namedColours('.x { box-shadow: 0 0 0 2px black, var(--shadow-menu); }', 'css')).toEqual(['1: black'])
```

```ts
  expect(namedColours('.x { color: var(--red-text); border-color: var(--hairline); }', 'css')).toEqual([])
```

```ts
  expect(namedColours('/* the node turns red */ .x { color: var(--status-danger); }', 'css')).toEqual([])
```

Replace the two test names "outside the :root tokens" with "outside the generated tokens".

`frontend/src/canvas/fitOnOpen.test.ts` — change the import on line 3 and add a `describe` at the end; in `describe('openingViewport')` every call gets a third argument `MIN` and every `OPEN_MIN_ZOOM` becomes `MIN`:

```ts
import { readFileSync } from 'node:fs'
import path from 'node:path'

import { describe, expect, it } from 'vitest'

import { TEXT_SIZES } from '../design/appearance'
import {
  BODY_PX,
  OPEN_MAX_ZOOM,
  READABLE_BODY_PX,
  openMinZoom,
  openingViewport,
  shouldFitView,
  type FitState,
} from './fitOnOpen'

const MIN = openMinZoom('default')
```

```ts
describe('openMinZoom (R5: the four text sizes)', () => {
  it('keeps body text at READABLE_BODY_PX screen pixels or more at every text size', () => {
    for (const size of TEXT_SIZES) expect(BODY_PX[size] * openMinZoom(size)).toBeGreaterThanOrEqual(READABLE_BODY_PX - 1e-9)
  })

  it('lets a larger text size open further out, and never past 100 %', () => {
    expect(openMinZoom('larger')).toBeLessThan(openMinZoom('large'))
    expect(openMinZoom('large')).toBeLessThan(openMinZoom('default'))
    expect(openMinZoom('default')).toBeLessThan(openMinZoom('small'))
    for (const size of TEXT_SIZES) expect(openMinZoom(size)).toBeLessThanOrEqual(OPEN_MAX_ZOOM)
  })

  it('knows the body size of each step as tokens.json gives it', () => {
    const tokensFile = path.resolve(process.cwd(), '../.docs/design-system/tokens.json')
    const json = JSON.parse(readFileSync(tokensFile, 'utf8')) as { textSize: { tokens: { name: string; value: string }[] } }
    for (const size of TEXT_SIZES) {
      expect(`${BODY_PX[size]}px`).toBe(json.textSize.tokens.find((t) => t.name === `text-${size}-body`)?.value)
    }
  })
})
```

- [ ] **Step 4: Run to see them fail**

Run: `cd frontend && npx vitest run src/design src/theme.test.ts src/colorLiterals.test.ts src/canvas/fitOnOpen.test.ts`
Expected: FAIL — `Cannot find module './appearance'` (design tests, theme.test.ts, fitOnOpen.test.ts); `ENOENT … src/design/tokens.css`; `colorLiterals.test.ts` lists every literal in the `:root` block of `app.css` (that block is no longer skipped).

- [ ] **Step 5: Implement the generator, the generated file and `appearance.ts`**

`frontend/scripts/gen-tokens.mjs` (new):

```js
#!/usr/bin/env node
/**
 * Writes src/design/tokens.css from .docs/design-system/tokens.json (Phase 9, R17).
 * The output is committed: the Docker build context has no .docs/. Run it after
 * every change to tokens.json (`npm run gen:tokens`); src/design/tokens.test.ts
 * fails while the committed file is stale.
 *
 *   node scripts/gen-tokens.mjs           writes the file
 *   node scripts/gen-tokens.mjs --stdout  prints the CSS and writes nothing
 *
 * Output, in this order: the light theme on :root and [data-theme="light"]; the
 * dark theme on [data-theme="dark"] and, with no data-theme (Appearance:
 * Automatic), inside prefers-color-scheme: dark; the accent aliases (default on
 * :root, then one [data-accent] block per accent); the text-size variables
 * (default on :root, then one [data-text-size] block per step); every token that
 * does not change with the theme. The accent aliases are never in a theme
 * block: `:root:not([data-theme])` is more specific than `[data-accent]` and
 * would keep the default accent in the Automatic dark theme.
 */
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const SOURCE = path.resolve(here, '../../.docs/design-system/tokens.json')
const TARGET = path.resolve(here, '../src/design/tokens.css')

const THEMES = ['light', 'dark']
const DEFAULT_ACCENT = 'blue'
const DEFAULT_TEXT_SIZE = 'default'
const ROLES = ['caption', 'secondary', 'body', 'title', 'heading']
const REFERENCE = /^\{([a-z0-9-]+)\}$/

function fail(message) {
  throw new Error(`gen-tokens: ${message}`)
}

/** The accents, in the order tokens.json gives their fills. */
function accentsOf(colors) {
  const accents = []
  for (const token of colors) {
    const fill = /^accent-([a-z]+)-fill$/.exec(token.name)
    if (fill && !REFERENCE.test(token.value.light)) accents.push(fill[1])
  }
  if (!accents.includes(DEFAULT_ACCENT)) fail(`no accent "${DEFAULT_ACCENT}"`)
  return accents
}

/** For an alias (`accent-fill` = `{accent-blue-fill}` in both themes): the
 *  part after the accent name (`fill`). Null for a token with its own value. */
function aliasPart(token) {
  const targets = THEMES.map((theme) => REFERENCE.exec(token.value[theme])?.[1] ?? null)
  if (targets.every((target) => target === null)) return null
  const prefix = `accent-${DEFAULT_ACCENT}-`
  if (targets.some((target) => target !== targets[0]) || !targets[0].startsWith(prefix)) {
    fail(`${token.name}: an alias must name the same ${prefix}<part> token in both themes`)
  }
  const part = targets[0].slice(prefix.length)
  if (token.name !== `accent-${part}`) fail(`${token.name}: the alias of ${prefix}${part} must be named accent-${part}`)
  return part
}

/** The text-size steps, in the order tokens.json gives them. */
function stepsOf(tokens) {
  const steps = []
  for (const token of tokens) {
    const match = /^text-([a-z]+)-([a-z]+)$/.exec(token.name)
    if (!match || !ROLES.includes(match[2])) fail(`unexpected text-size token ${token.name}`)
    if (!steps.includes(match[1])) steps.push(match[1])
  }
  if (!steps.includes(DEFAULT_TEXT_SIZE)) fail(`no text size "${DEFAULT_TEXT_SIZE}"`)
  return steps
}

function block(selector, entries, indent = '') {
  const lines = entries.map(([name, value]) => {
    if (typeof value !== 'string' || value.trim() === '') fail(`--${name} has no value`)
    return `${indent}  --${name}: ${value};`
  })
  return [`${indent}${selector} {`, ...lines, `${indent}}`]
}

function generate(json) {
  const colors = json.color.tokens
  const accents = accentsOf(colors)
  const own = colors.filter((token) => aliasPart(token) === null)
  const parts = colors.map(aliasPart).filter((part) => part !== null)
  const themed = (theme) => [
    ...own.map((token) => [token.name, token.value[theme]]),
    ...json.shadow.tokens.map((token) => [token.name, token.value[theme]]),
  ]
  const accentEntries = (accent) => parts.map((part) => [`accent-${part}`, `var(--accent-${accent}-${part})`])
  const sizeEntries = (step) => [
    ...ROLES.map((role) => [`fs-${role}`, `var(--text-${step}-${role})`]),
    ['fs-mono', `var(--text-${step}-body)`],
  ]
  const fixed = [
    ...json.spacing.tokens,
    ...json.radius.tokens,
    ...json.size.tokens,
    ...json.duration.tokens,
    ...json.easing.tokens,
    ...json.blur.tokens,
    ...json.opacity.tokens,
    ...json.textSize.tokens,
    ...json.zIndex.tokens,
  ].map((token) => [token.name, token.value])
  const fonts = Object.entries(json.type.families).map(([name, value]) => [`font-${name}`, value])

  const light = block(':root, [data-theme="light"]', themed('light'))
  light.splice(1, 0, '  color-scheme: light;')
  const dark = block('[data-theme="dark"]', themed('dark'))
  dark.splice(1, 0, '  color-scheme: dark;')
  const auto = block(':root:not([data-theme])', themed('dark'), '  ')
  auto.splice(1, 0, '    color-scheme: dark;')

  return [
    '/* Generated by scripts/gen-tokens.mjs from .docs/design-system/tokens.json.',
    '   Do not edit: change tokens.json, then run `npm run gen:tokens`. */',
    ...light,
    '',
    ...dark,
    '',
    '@media (prefers-color-scheme: dark) {',
    ...auto,
    '}',
    '',
    ...block(':root', accentEntries(DEFAULT_ACCENT)),
    '',
    ...accents.flatMap((accent) => [...block(`[data-accent="${accent}"]`, accentEntries(accent)), '']),
    ...block(':root', sizeEntries(DEFAULT_TEXT_SIZE)),
    '',
    ...stepsOf(json.textSize.tokens).flatMap((step) => [...block(`[data-text-size="${step}"]`, sizeEntries(step)), '']),
    ...block(':root', [...fixed, ...fonts]),
    '',
  ].join('\n')
}

const css = generate(JSON.parse(readFileSync(SOURCE, 'utf8')))
if (process.argv.includes('--stdout')) {
  process.stdout.write(css)
} else {
  mkdirSync(path.dirname(TARGET), { recursive: true })
  writeFileSync(TARGET, css)
  console.log(`gen-tokens: wrote ${path.relative(process.cwd(), TARGET)}`)
}
```

Generate the file: `cd frontend && npm run gen:tokens` → `gen-tokens: wrote src/design/tokens.css`. Commit the generated file.

`frontend/src/design/appearance.ts` (new):

```ts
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
```

`frontend/src/main.tsx` (replace the whole file):

```tsx
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import 'reactflow/dist/style.css'
import './design/tokens.css'
import './app.css'
import { App } from './App.tsx'
import { DEFAULT_APPEARANCE, applyAppearance } from './design/appearance'

// The default until the user's settings load (`userStore.load`), so the first
// paint already has an accent and a text size.
applyAppearance(DEFAULT_APPEARANCE)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
```

- [ ] **Step 6: Move `app.css` to the new tokens**

6a. Write this one-off script to a temporary file (for example `"$TMPDIR/rename-tokens.mjs"`) and run it from `frontend/`: `node "$TMPDIR/rename-tokens.mjs" src/app.css`. Do not commit the script.

```js
// One-off migration of src/app.css to the generated token names (Phase 9, Task 1).
// Run from frontend/: node <this file> src/app.css
import { readFileSync, writeFileSync } from 'node:fs'

const file = process.argv[2]
let css = readFileSync(file, 'utf8').replace(/\r\n/g, '\n')

// 1. The old header comment and the :root token block go: tokens.css holds every value now.
const HEADER = `/* Wocai's one stylesheet (Phase 9). Every value comes from a token in
   src/design/tokens.css, which scripts/gen-tokens.mjs generates from
   .docs/design-system/tokens.json — this file holds no colour value at all
   (src/colorLiterals.test.ts). src/theme.test.ts checks the contrast of every
   pair the design names, in both themes and with all six accents. */
`
const rootBlock = /^\/\*[\s\S]*?\*\/\n:root \{\n[\s\S]*?\n\}\n/
if (!rootBlock.test(css)) throw new Error('app.css does not start with the header comment and the :root block')
css = css.replace(rootBlock, HEADER)

// 2. One-to-one renames.
const RENAME = {
  'ink-1': 'text-primary', 'ink-2': 'text-secondary', 'ink-3': 'text-tertiary',
  'line-1': 'hairline', 'line-2': 'hairline', 'line-3': 'hairline-strong',
  'accent-hover': 'accent-fill-hover', 'accent-muted': 'accent-tint', 'on-accent': 'text-on-accent',
  'accent-agent': 'type-agent', 'accent-stage': 'type-stage', 'accent-input': 'type-input',
  'accent-output': 'type-output', 'accent-script': 'type-script',
  'state-ok': 'status-success', 'state-error': 'status-danger', 'state-warning': 'status-warning',
  'text-xs': 'fs-caption', 'text-s': 'fs-secondary', 'text-m': 'fs-body', 'text-l': 'fs-title', 'text-xl': 'fs-heading',
  'radius-s': 'radius-control', 'radius-m': 'radius-node', 'radius-l': 'radius-panel',
  'space-xs': 'space-2', 'space-s': 'space-4', 'space-m': 'space-6', 'space-l': 'space-7', 'space-xl': 'space-8',
  'shadow-s': 'shadow-menu', 'shadow-m': 'shadow-window', 'shadow-l': 'shadow-dialog',
}
css = css.replace(/var\(--([a-z0-9-]+)\)/g, (whole, name) => (name in RENAME ? `var(--${RENAME[name]})` : whole))
css = css.replaceAll('var(--motion)', 'var(--duration-fast) var(--ease-standard)')

// 3. The accent and the running state, by the property they colour: a fill
//    paints an area, `color` is text, everything else (outline, border,
//    box-shadow, --dv-* colours) is a ring, which meets 3:1.
const FILL = new Set(['background', 'background-color', 'accent-color', 'fill'])
function propertyAt(index) {
  const start = Math.max(css.lastIndexOf(';', index), css.lastIndexOf('{', index)) + 1
  return css.slice(start, index).split(':')[0].trim()
}
css = css.replace(/var\(--(accent|state-running)\)/g, (_whole, name, index) => {
  const property = propertyAt(index)
  if (name === 'accent' && FILL.has(property)) return 'var(--accent-fill)'
  if (name === 'accent' && property === 'color') return 'var(--accent-text)'
  return 'var(--accent-ring)'
})

writeFileSync(file, css)
console.log('rename-tokens: done')
```

6b. Hand edits in `src/app.css` (the text below is the text after 6a):

- Focus ring (section "Base"):

```css
:focus-visible {
  outline: var(--focus-width) solid var(--accent-ring);
  outline-offset: var(--focus-offset);
}
```

  replaces the block with `outline: 2px solid var(--accent-ring);` / `outline-offset: 1px;`.

- Disabled controls: `sed -i 's/opacity: 0\.45;/opacity: var(--opacity-disabled);/' src/app.css` (two places: `button:disabled`, `input:disabled, select:disabled, textarea:disabled`).

- Primary button: in `button.primary, button[type='submit'] {` replace `border-color: var(--accent-ring);` with `border-color: transparent;`; in its `:hover:not(:disabled)` block replace `border-color: var(--accent-fill-hover);` with `border-color: transparent;`.

- Fields (TextField.md): in the `input, select, textarea {` block replace `border: 1px solid var(--hairline);` with `border: 1px solid var(--hairline-strong);`; replace the hover and focus blocks with:

```css
input:hover:not(:disabled),
select:hover:not(:disabled),
textarea:hover:not(:disabled) {
  border-color: var(--text-tertiary);
}

input:focus-visible,
select:focus-visible,
textarea:focus-visible {
  outline: var(--focus-width) solid var(--accent-ring);
  outline-offset: 0;
  border-color: transparent;
}
```

  and delete the old `input:focus, select:focus, textarea:focus { outline: none; border-color: …; box-shadow: 0 0 0 3px var(--accent-tint); }` block.

- Dockview theme: `.shell .dockview-theme-dark {` becomes `.shell .wocai-dock {`, and in it `--dv-transition-duration: 160ms;` becomes `--dv-transition-duration: var(--duration-fast);`.

- Canvas dots: `.react-flow__background circle { fill: var(--hairline); }` becomes `fill: var(--canvas-dot);`.

- Wires: in `.react-flow__edge-path, .react-flow__connection-path {` replace `stroke: var(--text-tertiary);` with `stroke: var(--wire);`; in `.react-flow__edge.wocai-edge-attach .react-flow__edge-path {` replace `stroke: var(--text-tertiary);` with `stroke: var(--wire);`.

- The agent node, the one bold element: add `border-radius: var(--radius-agent);` to `.wocai-node-agent {`.

6c. Append to the end of section "Controls" (before `/* -- App shell`):

```css
/* Lucide icons (brand.md): a 1.5 stroke everywhere. CSS wins over the
   stroke-width attribute lucide-react writes. */
.lucide {
  flex: none;
  stroke-width: 1.5;
}

/* Read by a screen reader, not shown. */
.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  padding: 0;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
  border: 0;
}
```

Then add a new section after section "Controls" (before `/* -- App shell`), with this text:

```css
/* -- Shared components (.docs/design-system/components.css) ---------------- */

/* The design system's component classes, on the generated tokens. The
   preview-only `data-demo` selectors are left out. Later screens use these
   classes and do not copy them again. */

/* Floating parts (menus, dialogs, toasts): surface-float with a blur; solid
   with reduce transparency. */
.wc-float {
  background: var(--surface-float);
  -webkit-backdrop-filter: blur(var(--blur-float)) saturate(1.4);
  backdrop-filter: blur(var(--blur-float)) saturate(1.4);
}

@media (prefers-reduced-transparency: reduce) {
  .wc-float {
    background: var(--surface-2);
    -webkit-backdrop-filter: none;
    backdrop-filter: none;
  }
}

/* Button (Button.md): secondary by default; primary, plain, danger; lg on sheets. */
.wc-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--space-3);
  height: var(--size-control);
  min-height: 0;
  padding: 0 var(--space-4);
  border: 1px solid var(--hairline);
  border-radius: var(--radius-control);
  background: var(--surface-2);
  color: var(--text-primary);
  font: inherit;
  font-size: var(--fs-body);
  line-height: 1;
  white-space: nowrap;
  cursor: default;
  transition:
    background var(--duration-fast) var(--ease-standard),
    border-color var(--duration-fast) var(--ease-standard);
}

.wc-btn.lg {
  height: var(--size-control-large);
  padding: 0 var(--space-5);
}

.wc-btn:hover:not(:disabled) {
  background: var(--surface-3);
  border-color: var(--hairline-strong);
  color: var(--text-primary);
}

.wc-btn:active:not(:disabled) {
  background: var(--surface-4);
}

.wc-btn.primary {
  background: var(--accent-fill);
  border-color: transparent;
  color: var(--text-on-accent);
  font-weight: 600;
}

.wc-btn.primary:hover:not(:disabled),
.wc-btn.primary:active:not(:disabled) {
  background: var(--accent-fill-hover);
  border-color: transparent;
  color: var(--text-on-accent);
}

.wc-btn.plain {
  background: transparent;
  border-color: transparent;
  color: var(--accent-text);
}

.wc-btn.plain:hover:not(:disabled) {
  background: var(--surface-3);
  border-color: transparent;
  color: var(--accent-text);
}

.wc-btn.danger,
.wc-btn.danger:hover:not(:disabled) {
  color: var(--status-danger);
}

.wc-btn:disabled,
.wc-btn[aria-disabled='true'] {
  opacity: var(--opacity-disabled);
  background: var(--surface-2);
}

.wc-btn.primary:disabled {
  background: var(--accent-fill);
}

/* Icon button (IconButton.md): 24 px, no border, one 16 px icon, an
   aria-label and a title. A toggle that is on: surface-4, accent icon. */
.wc-icon-btn {
  display: inline-grid;
  place-items: center;
  width: var(--size-control);
  height: var(--size-control);
  min-height: 0;
  padding: 0;
  border: 0;
  border-radius: var(--radius-control);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  transition:
    background var(--duration-fast) var(--ease-standard),
    color var(--duration-fast) var(--ease-standard);
}

.wc-icon-btn:hover:not(:disabled) {
  background: var(--surface-3);
  color: var(--text-primary);
}

.wc-icon-btn:active:not(:disabled) {
  background: var(--surface-4);
}

.wc-icon-btn[aria-pressed='true'] {
  background: var(--surface-4);
  color: var(--accent-text);
}

.wc-icon-btn:disabled,
.wc-icon-btn[aria-disabled='true'] {
  opacity: var(--opacity-disabled);
  background: transparent;
}

.wc-icon-btn > .lucide {
  width: var(--size-icon);
  height: var(--size-icon);
}

/* Text field (TextField.md), and the select button for model choices. */
.wc-field {
  box-sizing: border-box;
  height: var(--size-control);
  min-height: 0;
  min-width: 0;
  padding: 0 var(--space-4);
  border: 1px solid var(--hairline-strong);
  border-radius: var(--radius-control);
  background: var(--surface-2);
  color: var(--text-primary);
  font: inherit;
  font-size: var(--fs-body);
  transition: border-color var(--duration-fast) var(--ease-standard);
}

.wc-field.lg {
  height: var(--size-control-large);
}

.wc-field::placeholder {
  color: var(--text-tertiary);
}

.wc-field:hover:not(:disabled) {
  border-color: var(--text-tertiary);
}

.wc-field:focus-visible {
  outline: var(--focus-width) solid var(--accent-ring);
  outline-offset: 0;
  border-color: transparent;
}

.wc-field:disabled {
  opacity: var(--opacity-disabled);
}

.wc-field[aria-invalid='true'] {
  border-color: var(--status-danger);
}

.wc-field-error {
  font-size: var(--fs-secondary);
  color: var(--status-danger);
}

.wc-select {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}

/* Segmented control (SegmentedControl.md): a radio group or a tab list. */
.wc-seg {
  display: inline-flex;
  gap: var(--space-1);
  padding: var(--space-1);
  border-radius: calc(var(--radius-control) + 2px);
  background: var(--surface-3);
}

.wc-seg button {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  height: calc(var(--size-control) - 4px);
  min-height: 0;
  padding: 0 var(--space-4);
  border: 0;
  border-radius: var(--radius-control);
  background: transparent;
  color: var(--text-secondary);
  font: inherit;
  font-size: var(--fs-secondary);
  transition:
    background var(--duration-base) var(--ease-standard),
    color var(--duration-fast) var(--ease-standard);
}

.wc-seg button:hover:not(:disabled) {
  background: var(--surface-4);
  color: var(--text-primary);
}

.wc-seg button[aria-selected='true'],
.wc-seg button[aria-checked='true'],
.wc-seg button[aria-selected='true']:hover:not(:disabled),
.wc-seg button[aria-checked='true']:hover:not(:disabled) {
  background: var(--surface-2);
  color: var(--text-primary);
  font-weight: 600;
  box-shadow: 0 0 0 0.5px var(--hairline-strong);
}

.wc-seg button:disabled {
  opacity: var(--opacity-disabled);
}

/* State dot (StateIndicators.md): rows and the connection state. */
.wc-dot {
  flex: none;
  width: var(--size-dot);
  height: var(--size-dot);
  border-radius: 50%;
  background: var(--text-tertiary);
}

.wc-dot.success {
  background: var(--status-success);
}

.wc-dot.danger {
  background: var(--status-danger);
}

.wc-dot.warning {
  background: var(--status-warning);
}

.wc-dot.running {
  background: var(--accent-ring);
}

.wc-dot.idle {
  background: transparent;
  box-shadow: inset 0 0 0 1.5px var(--text-tertiary);
}

/* List row (ListRow.md): 28 px; hover surface-3; selected surface-4; row
   actions show on hover or keyboard focus. */
.wc-list {
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: var(--space-2);
  list-style: none;
}

.wc-list-row {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  height: var(--size-row);
  padding: 0 var(--space-4);
  border-radius: var(--radius-control);
  font-size: var(--fs-secondary);
  color: var(--text-primary);
  transition: background var(--duration-fast) var(--ease-standard);
}

.wc-list-row .wc-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.wc-list-row .wc-meta {
  font-size: var(--fs-caption);
  color: var(--text-tertiary);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.wc-list-row .lucide {
  width: var(--size-icon);
  height: var(--size-icon);
  color: var(--text-secondary);
}

.wc-list-row:hover {
  background: var(--surface-3);
}

.wc-list-row[aria-selected='true'],
.wc-list-row[aria-current='true'] {
  background: var(--surface-4);
}

.wc-list-row[aria-disabled='true'] {
  opacity: var(--opacity-disabled);
}

.wc-list-row .wc-row-actions {
  display: none;
  gap: var(--space-1);
}

.wc-list-row:hover .wc-row-actions,
.wc-list-row:focus-within .wc-row-actions {
  display: inline-flex;
}

.wc-list-row .wc-icon-btn {
  width: 20px;
  height: 20px;
}

/* Menu (Menu.md): with `.wc-float`. Hover surface-4; the item the keyboard
   chose is the accent fill, as in macOS. A check column or an icon column,
   never both. */
.wc-menu {
  display: flex;
  flex-direction: column;
  min-width: 200px;
  margin: 0;
  padding: var(--space-2);
  list-style: none;
  border-radius: var(--radius-node);
  box-shadow: var(--shadow-menu);
}

.wc-menu-item {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  width: 100%;
  height: var(--size-row);
  min-height: 0;
  padding: 0 var(--space-4);
  border: 0;
  border-radius: var(--radius-control);
  background: transparent;
  color: var(--text-primary);
  font: inherit;
  font-size: var(--fs-body);
  text-align: left;
}

.wc-menu-item .lucide {
  width: var(--size-icon);
  height: var(--size-icon);
  color: var(--text-secondary);
}

.wc-menu-item .wc-key {
  margin-left: auto;
  font-size: var(--fs-caption);
  color: var(--text-tertiary);
}

.wc-menu-item .wc-check {
  flex: none;
  width: var(--size-icon);
  height: var(--size-icon);
  color: var(--accent-text);
}

.wc-menu-item:hover:not(:disabled) {
  background: var(--surface-4);
  color: var(--text-primary);
}

.wc-menu-item:focus-visible {
  outline: none;
  background: var(--accent-fill);
  color: var(--text-on-accent);
}

.wc-menu-item:focus-visible .lucide,
.wc-menu-item:focus-visible .wc-key,
.wc-menu-item:focus-visible .wc-check {
  color: var(--text-on-accent);
}

.wc-menu-item[aria-disabled='true'] {
  opacity: var(--opacity-disabled);
}

.wc-menu-item.danger {
  color: var(--status-danger);
}

.wc-menu-sep {
  height: 1px;
  margin: var(--space-2) var(--space-4);
  background: var(--hairline);
}

.wc-menu-label {
  padding: var(--space-2) var(--space-4);
  font-size: var(--fs-caption);
  color: var(--text-tertiary);
}

/* Toast (Toast.md): with `.wc-float`; an icon in the status colour, never a
   tinted toast. */
.wc-toast {
  display: flex;
  align-items: flex-start;
  gap: var(--space-4);
  width: 320px;
  max-width: 100%;
  box-sizing: border-box;
  padding: var(--space-4) var(--space-4) var(--space-4) var(--space-5);
  border-radius: var(--radius-node);
  box-shadow: var(--shadow-toast);
  font-size: var(--fs-body);
  color: var(--text-primary);
}

.wc-toast .wc-toast-body {
  flex: 1;
  min-width: 0;
  padding-top: 3px;
}

.wc-toast .wc-toast-icon {
  margin-top: 4px;
}

.wc-toast.error .wc-toast-icon {
  color: var(--status-danger);
}

.wc-toast.success .wc-toast-icon {
  color: var(--status-success);
}

.wc-toast.warning .wc-toast-icon {
  color: var(--status-warning);
}

.wc-toast .wc-detail {
  display: block;
  margin-top: var(--space-1);
  font-size: var(--fs-secondary);
  color: var(--text-secondary);
}

/* Dialog sheet (Dialog.md): with `.wc-float`, above a `.wc-scrim`. */
.wc-scrim {
  display: grid;
  place-items: center;
  padding: var(--space-7);
  background: var(--scrim);
}

.wc-dialog {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  width: 420px;
  max-width: 100%;
  box-sizing: border-box;
  padding: var(--space-7) var(--space-7) var(--space-6);
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow-dialog);
}

.wc-dialog h2 {
  margin: 0;
  font-size: var(--fs-title);
  font-weight: 600;
}

.wc-dialog p {
  margin: 0;
  color: var(--text-secondary);
}

.wc-dialog .wc-actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-4);
  margin-top: var(--space-5);
}
```

6d. Checks (each must print nothing):

```bash
cd frontend
grep -rnE 'var\(--(ink-[123]|line-[123]|accent|accent-hover|accent-muted|accent-(agent|stage|input|output|script)|on-accent|state-(ok|error|warning|running)|text-(xs|s|m|l|xl)|radius-(s|m|l)|space-(xs|s|m|l|xl)|shadow-(s|m|l)|motion)\)' src
grep -nE '#[0-9a-fA-F]{3,8}\b|\b(rgba?|hsla?)\s*\(' src/app.css
grep -n '^:root' src/app.css
grep -rn 'themeDark\|dockview-theme-dark' src
```

- [ ] **Step 7: Rewrite the editor theme on the new tokens**

`frontend/src/windows/editorTheme.ts` (replace the whole file):

```ts
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language'
import type { Extension } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { tags as t } from '@lezer/highlight'

/**
 * The one CodeMirror theme (Phase 9): the editor chrome and the syntax
 * colours read the generated tokens through `var(--…)`, so the editor
 * follows the theme, the accent and the text size like everything else.
 * No `dark` flag: the chrome below sets every colour CodeMirror's base
 * theme would set, in both themes. Shared by the file window's editor
 * (`FileEditor`) and the stale-save diff (`DiffView`). The syntax colours
 * meet 4.5:1 on `surface-2` (the editor) and `surface-3` (the active line):
 * `theme.test.ts`.
 */
const chrome = EditorView.theme({
  '&': {
    color: 'var(--text-primary)',
    backgroundColor: 'var(--surface-2)',
    fontSize: 'var(--fs-mono)',
    height: '100%',
  },
  '.cm-scroller': { fontFamily: 'var(--font-mono)', lineHeight: '1.54' },
  '.cm-content': { caretColor: 'var(--accent-ring)', padding: 'var(--space-4) 0' },
  '.cm-cursor, .cm-dropCursor': { borderLeftColor: 'var(--accent-ring)', borderLeftWidth: '2px' },
  '&.cm-focused': { outline: 'none' },
  '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground, .cm-content ::selection':
    { backgroundColor: 'var(--accent-tint)' },
  '.cm-activeLine': { backgroundColor: 'var(--surface-3)' },
  '.cm-gutters': {
    backgroundColor: 'var(--surface-1)',
    color: 'var(--text-tertiary)',
    border: 'none',
    borderRight: '1px solid var(--hairline)',
  },
  '.cm-activeLineGutter': { backgroundColor: 'var(--surface-3)', color: 'var(--text-secondary)' },
  '.cm-foldPlaceholder': {
    backgroundColor: 'var(--surface-3)',
    border: '1px solid var(--hairline)',
    color: 'var(--text-secondary)',
  },
  '.cm-selectionMatch': { backgroundColor: 'var(--accent-tint)' },
  '&.cm-focused .cm-matchingBracket': {
    backgroundColor: 'var(--surface-4)',
    outline: '1px solid var(--hairline-strong)',
  },
  '.cm-searchMatch': { backgroundColor: 'var(--accent-tint)', outline: '1px solid var(--accent-ring)' },
  '.cm-panels': { backgroundColor: 'var(--surface-1)', color: 'var(--text-primary)' },
  '.cm-panels.cm-panels-top': { borderBottom: '1px solid var(--hairline)' },
  '.cm-panels.cm-panels-bottom': { borderTop: '1px solid var(--hairline)' },
  '.cm-textfield': {
    backgroundColor: 'var(--surface-2)',
    color: 'var(--text-primary)',
    border: '1px solid var(--hairline-strong)',
    borderRadius: 'var(--radius-control)',
  },
  '.cm-button': {
    backgroundImage: 'none',
    backgroundColor: 'var(--surface-3)',
    color: 'var(--text-primary)',
    border: '1px solid var(--hairline)',
    borderRadius: 'var(--radius-control)',
  },
  '.cm-tooltip': {
    backgroundColor: 'var(--surface-2)',
    color: 'var(--text-primary)',
    border: '1px solid var(--hairline)',
    borderRadius: 'var(--radius-control)',
    boxShadow: 'var(--shadow-menu)',
  },
  '.cm-tooltip-autocomplete > ul > li[aria-selected]': {
    backgroundColor: 'var(--accent-fill)',
    color: 'var(--text-on-accent)',
  },
  // @codemirror/merge's own base theme hard-codes its colours; these are its
  // markers on the token scale — side a (the file on disk) in the danger hue,
  // side b (the draft) in the success hue.
  '&.cm-merge-a .cm-changedLine, .cm-deletedChunk': {
    backgroundColor: 'color-mix(in srgb, var(--status-danger) 10%, transparent)',
  },
  '&.cm-merge-b .cm-changedLine': {
    backgroundColor: 'color-mix(in srgb, var(--status-success) 10%, transparent)',
  },
  '&.cm-merge-a .cm-changedText, .cm-deletedChunk .cm-deletedText': {
    background: 'color-mix(in srgb, var(--status-danger) 28%, transparent)',
  },
  '&.cm-merge-b .cm-changedText': {
    background: 'color-mix(in srgb, var(--status-success) 28%, transparent)',
  },
  '.cm-collapsedLines': { background: 'var(--surface-1)', color: 'var(--text-secondary)' },
  '&.cm-merge-a .cm-changedLineGutter, .cm-deletedLineGutter': { background: 'var(--status-danger)' },
  '&.cm-merge-b .cm-changedLineGutter': { background: 'var(--status-success)' },
})

const highlight = HighlightStyle.define([
  { tag: [t.keyword, t.operatorKeyword, t.modifier, t.controlKeyword], color: 'var(--syntax-keyword)' },
  { tag: [t.string, t.special(t.string), t.regexp], color: 'var(--syntax-string)' },
  { tag: [t.number, t.bool, t.null, t.atom], color: 'var(--syntax-number)' },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], color: 'var(--syntax-function)' },
  { tag: [t.className, t.typeName, t.definition(t.typeName)], color: 'var(--syntax-function)' },
  { tag: [t.propertyName, t.attributeName], color: 'var(--text-primary)' },
  { tag: [t.comment, t.lineComment, t.blockComment], color: 'var(--syntax-comment)', fontStyle: 'italic' },
  { tag: [t.operator, t.punctuation, t.bracket], color: 'var(--text-secondary)' },
  { tag: t.heading, color: 'var(--syntax-heading)', fontWeight: '600' },
  { tag: t.strong, fontWeight: '600' },
  { tag: t.emphasis, fontStyle: 'italic' },
  { tag: t.strikethrough, textDecoration: 'line-through' },
  { tag: [t.link, t.url], color: 'var(--syntax-link)', textDecoration: 'underline' },
  { tag: [t.monospace], color: 'var(--syntax-string)' },
  { tag: [t.quote], color: 'var(--text-secondary)', fontStyle: 'italic' },
  { tag: [t.processingInstruction, t.meta], color: 'var(--syntax-comment)' },
  { tag: t.invalid, color: 'var(--status-danger)' },
])

export const editorTheme: Extension = [chrome, syntaxHighlighting(highlight)]
```

- [ ] **Step 8: The dockview theme from tokens, and the opening zoom per text size**

`frontend/src/shell/Layout.tsx` — in the import on lines 2-11 delete `themeDark,` and add `type DockviewTheme,`; after `const SAVE_DEBOUNCE_MS = 500` add:

```ts
/** The shell's dockview theme (Phase 9): dockview's light theme supplies the
 *  values that are not colours; `.shell .wocai-dock` in app.css sets every
 *  colour from a token, so the shell follows the user's appearance. `gap`
 *  is `--space-2` (4 px), the space between panel cards (Workspace.md). */
const DOCK_THEME: DockviewTheme = { name: 'wocai', className: 'dockview-theme-light wocai-dock', gap: 4 }
```

and on line 300 replace `theme={themeDark}` with `theme={DOCK_THEME}`.

`frontend/src/canvas/fitOnOpen.ts` — replace lines 84-120 (from the `OPEN_MIN_ZOOM` comment to the end) with:

```ts
/** The body text size of each Appearance step, in px (`text-<step>-body` in
 *  tokens.json; `fitOnOpen.test.ts` checks that the two agree). */
export const BODY_PX: Readonly<Record<TextSize, number>> = { small: 12, default: 13, large: 14, larger: 16 }

/** The smallest body text, in screen px, the canvas opens at: 13 px drawn at
 *  Phase 7's floor of 0.8. A larger text size can open further out (R5). */
export const READABLE_BODY_PX = 10.4
export const OPEN_MAX_ZOOM = 1
/** Screen pixels between the pane's edge and the nodes. */
const OPEN_MARGIN = 32

/** The lowest zoom the canvas opens at for a text size. */
export function openMinZoom(size: TextSize): number {
  return Math.min(OPEN_MAX_ZOOM, READABLE_BODY_PX / BODY_PX[size])
}

export interface Bounds {
  x: number
  y: number
  width: number
  height: number
}

/**
 * The viewport the canvas opens at: the whole graph fitted and centred when
 * it fits at a readable zoom (`minZoom`, from `openMinZoom`); otherwise that
 * zoom, with the graph's top-left corner in view (on each axis that does not
 * fit) — where its flow starts, inputs on the left — so the user pans or
 * zooms out on purpose rather than landing on text too small to read.
 */
export function openingViewport(bounds: Bounds, pane: { width: number; height: number }, minZoom: number) {
  const fitZoom = Math.min(
    (pane.width - 2 * OPEN_MARGIN) / Math.max(bounds.width, 1),
    (pane.height - 2 * OPEN_MARGIN) / Math.max(bounds.height, 1),
  )
  const zoom = Math.min(OPEN_MAX_ZOOM, Math.max(minZoom, fitZoom))
  const place = (start: number, length: number, room: number) =>
    length * zoom <= room - 2 * OPEN_MARGIN ? room / 2 - (start + length / 2) * zoom : OPEN_MARGIN - start * zoom
  return {
    x: place(bounds.x, bounds.width, pane.width),
    y: place(bounds.y, bounds.height, pane.height),
    zoom,
  }
}
```

and add at the top of the file: `import type { TextSize } from '../design/appearance'`.

`frontend/src/canvas/Canvas.tsx` — line 27 becomes `import { FIT_VIEW_OPTIONS, openMinZoom, openingViewport, shouldFitView } from './fitOnOpen'`, add `import { currentTextSize } from '../design/appearance'`, and line 178 becomes:

```ts
    rf.setViewport(openingViewport(getNodesBounds(rf.getNodes()), paneSize, openMinZoom(currentTextSize())))
```

Check: `grep -rn "OPEN_MIN_ZOOM" src` prints nothing.

- [ ] **Step 9: Run the tests**

Run: `cd frontend && npx vitest run src/design src/theme.test.ts src/colorLiterals.test.ts src/canvas/fitOnOpen.test.ts` → PASS.
Then `npm test` → PASS, `npm run lint` → no error, `npm run build` → succeeds. Open the dev UI (`npm run dev`) once: the app shows in the light or dark theme the operating system asks for, with a blue accent; nothing is unstyled.

- [ ] **Step 10: Commit**

```bash
git add .docs/design-system/tokens.json .docs/design-system/tokens.css .docs/design-system/README.md \
  frontend/package.json frontend/package-lock.json frontend/scripts/gen-tokens.mjs frontend/src/design \
  frontend/src/main.tsx frontend/src/app.css frontend/src/theme.test.ts frontend/src/colorLiterals.test.ts \
  frontend/src/windows/editorTheme.ts frontend/src/shell/Layout.tsx frontend/src/canvas/fitOnOpen.ts \
  frontend/src/canvas/fitOnOpen.test.ts frontend/src/canvas/Canvas.tsx
git commit -m "9: generated design tokens: light, dark and automatic themes, six accents, four text sizes, hover fills" \
  -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
