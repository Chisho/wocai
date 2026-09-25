import { readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, it } from 'vitest'

/**
 * Every colour goes through a token (D13, TASK-059): no hex, rgb or hsl
 * literal and no named colour (`red`, `white`, …) anywhere in `src/` except
 * inside `app.css`'s `:root` block, where the tokens are defined. Covers
 * inline styles, React Flow props, CodeMirror theme objects — anything a
 * `.ts`, `.tsx` or `.css` file can hold. `api/generated.ts` is generated
 * from the backend schema and is skipped.
 */
const SRC = path.resolve(process.cwd(), 'src')
const SKIP = new Set([path.join(SRC, 'api', 'generated.ts')])
const LITERAL = /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\s*\(/g

/** The CSS named colours (CSS Color 4). `transparent` and `currentColor`
 *  are keywords, not colours of their own, and stay allowed. */
const NAMED = new Set(
  `aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown
  burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan
  darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid
  darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet
  deeppink deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro
  ghostwhite gold goldenrod gray green greenyellow grey honeydew hotpink indianred indigo ivory khaki
  lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan lightgoldenrodyellow
  lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray
  lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine
  mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise
  mediumvioletred midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab
  orange orangered orchid palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru
  pink plum powderblue purple rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown
  seagreen seashell sienna silver skyblue slateblue slategray slategrey snow springgreen steelblue tan
  teal thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen`.split(/\s+/),
)

/** A bare word in a value: not part of a hyphenated name (`--red-x`,
 *  `.white-row`), a class (`.white`), an id or a longer identifier. */
const WORD = /(?<![\w.#-])[a-zA-Z]+(?![\w-])/g

/** CSS: every declaration value, comments removed. A selector such as
 *  `a:hover {` also matches, harmlessly — its "value" ends at the brace. */
const CSS_DECLARATION = /(?<![\w-])[a-z-]+\s*:\s*([^;{}]+)/g

/** TS/TSX: a quoted value given to a colour-bearing style key or prop —
 *  `color: 'white'`, `borderLeftColor: "red"`, `fill="black"`, `stroke={'navy'}`.
 *  Only these: an ordinary string ("the node turns red") is not a colour. */
const TS_STYLE_VALUE =
  /\b\w*(?:[cC]olor|[bB]ackground|[fF]ill|[sS]troke|[bB]order|[oO]utline|[sS]hadow)\w*['"]?\s*[:=]\s*\{?\s*(['"`])([^'"`]*)\1/g

function lineOf(text: string, index: number): number {
  return text.slice(0, index).split('\n').length
}

function namedIn(value: string): string[] {
  return [...value.matchAll(WORD)].map((match) => match[0]).filter((word) => NAMED.has(word.toLowerCase()))
}

/** Named colours in `text`, as `line: word`, for a `.css` or a `.ts(x)` file. */
function namedColours(text: string, kind: 'css' | 'ts'): string[] {
  const findings: string[] = []
  if (kind === 'css') {
    // Comments blanked, not removed, so line numbers still point right.
    const code = text.replace(/\/\*[\s\S]*?\*\//g, (comment) => comment.replace(/[^\n]/g, ' '))
    for (const match of code.matchAll(CSS_DECLARATION)) {
      for (const word of namedIn(match[1])) findings.push(`${lineOf(code, match.index)}: ${word}`)
    }
  } else {
    for (const match of text.matchAll(TS_STYLE_VALUE)) {
      for (const word of namedIn(match[2])) findings.push(`${lineOf(text, match.index)}: ${word}`)
    }
  }
  return findings
}

function sourceFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) return sourceFiles(full)
    return /\.(tsx?|css)$/.test(entry.name) && !SKIP.has(full) ? [full] : []
  })
}

/** `app.css` minus its `:root { … }` block, with the line count kept so a
 *  finding still points at the right line. */
function withoutRoot(source: string): string {
  return source.replace(/:root\s*\{[^}]*\}/, (block) => block.replace(/[^\n]/g, ' '))
}

function readSource(file: string): string {
  const text = readFileSync(file, 'utf8')
  return path.basename(file) === 'app.css' ? withoutRoot(text) : text
}

it('finds no colour literal outside the :root tokens', () => {
  const findings: string[] = []
  for (const file of sourceFiles(SRC)) {
    const text = readSource(file)
    text.split('\n').forEach((line, index) => {
      for (const match of line.matchAll(LITERAL)) {
        findings.push(`${path.relative(SRC, file)}:${index + 1}: ${match[0]}`)
      }
    })
  }
  expect(findings).toEqual([])
})

it('finds no named colour outside the :root tokens', () => {
  const findings: string[] = []
  for (const file of sourceFiles(SRC)) {
    // This file names every colour on purpose.
    if (path.basename(file) === 'colorLiterals.test.ts') continue
    const kind = file.endsWith('.css') ? 'css' : 'ts'
    for (const finding of namedColours(readSource(file), kind)) findings.push(`${path.relative(SRC, file)}:${finding}`)
  }
  expect(findings).toEqual([])
})

it('does find a literal when one is present (the pattern is live)', () => {
  // Assembled from pieces so this file never holds a literal of its own.
  const hash = '#'
  const paren = '('
  const samples = [`color: ${hash}fff;`, `fill="${hash}13131f"`, `rgba${paren}0, 0, 0, 0.2)`, `hsl${paren}200 50% 50%)`]
  for (const sample of samples) expect(sample.match(LITERAL)).not.toBeNull()
  expect('#root'.match(LITERAL)).toBeNull()
})

it('does find a named colour in a value, and only there (the pattern is live)', () => {
  expect(namedColours('.x {\n  color: red;\n}', 'css')).toEqual(['2: red'])
  expect(namedColours('.x { border: 1px solid White; }', 'css')).toEqual(['1: White'])
  expect(namedColours('.x { box-shadow: 0 0 0 2px black, var(--shadow-s); }', 'css')).toEqual(['1: black'])
  expect(namedColours("const theme = { '.cm-cursor': { borderLeftColor: 'white' } }", 'ts')).toEqual(['1: white'])
  expect(namedColours('<circle fill="navy" />', 'ts')).toEqual(['1: navy'])
  expect(namedColours("style={{ backgroundColor: 'gold' }}", 'ts')).toEqual(['1: gold'])

  // Keywords, token names, class names, selectors and prose are not colours.
  expect(namedColours('.x { color: transparent; fill: currentColor; background: inherit; }', 'css')).toEqual([])
  expect(namedColours('.x { color: var(--red-text); border-color: var(--line-2); }', 'css')).toEqual([])
  expect(namedColours('.white-row:hover, .tan { font-family: system-ui, sans-serif; }', 'css')).toEqual([])
  expect(namedColours('/* the node turns red */ .x { color: var(--state-error); }', 'css')).toEqual([])
  expect(namedColours('<div className="red wf-row" title="the node turns red">', 'ts')).toEqual([])
  expect(namedColours("const label = 'orange'", 'ts')).toEqual([])
})
