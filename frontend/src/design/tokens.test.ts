import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, it } from 'vitest'

import { ACCENTS, TEXT_SIZES } from './appearance'

/**
 * `src/design/tokens.css` is generated from `.docs/design-system/tokens.json`
 * and committed (R17: the build of the frontend does not read `.docs`). This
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
