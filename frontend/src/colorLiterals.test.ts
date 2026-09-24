import { readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, it } from 'vitest'

/**
 * Every colour goes through a token (D13, TASK-059): no hex, rgb or hsl
 * literal anywhere in `src/` except inside `app.css`'s `:root` block, where
 * the tokens are defined. Covers inline styles, React Flow props, CodeMirror
 * theme objects — anything a `.ts`, `.tsx` or `.css` file can hold.
 * `api/generated.ts` is generated from the backend schema and is skipped.
 */
const SRC = path.resolve(process.cwd(), 'src')
const SKIP = new Set([path.join(SRC, 'api', 'generated.ts')])
const LITERAL = /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\s*\(/g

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

it('finds no colour literal outside the :root tokens', () => {
  const findings: string[] = []
  for (const file of sourceFiles(SRC)) {
    let text = readFileSync(file, 'utf8')
    if (path.basename(file) === 'app.css') text = withoutRoot(text)
    text.split('\n').forEach((line, index) => {
      for (const match of line.matchAll(LITERAL)) {
        findings.push(`${path.relative(SRC, file)}:${index + 1}: ${match[0]}`)
      }
    })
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
