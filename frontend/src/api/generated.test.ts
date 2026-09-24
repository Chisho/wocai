import { readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, it } from 'vitest'
import openapiTS, { astToString, COMMENT_HEADER } from 'openapi-typescript'

/**
 * `generated.ts` is generated, never hand-edited (A3, TASK-051). This test
 * regenerates it in memory from the same schema `npm run gen:api` reads and
 * fails the moment the file on disk drifts from it — a backend route added,
 * a field renamed, anything the frontend's hand-written re-exports would
 * otherwise silently stop matching.
 *
 * Paths are resolved from `process.cwd()`, the same as the CLI's own
 * relative argument (`npm run gen:api` is always run from `frontend/`) —
 * not `import.meta.url`: Vite rewrites that under vitest to something that
 * is not a plain `file:` URL, and passing openapiTS a URL at all makes it
 * try to `fetch()` the schema, which jsdom's shim cannot do for a local
 * file. A parsed object sidesteps both.
 */
it('matches what `npm run gen:api` would write from the backend schema', async () => {
  const schema = JSON.parse(readFileSync(path.resolve(process.cwd(), '../backend/openapi.json'), 'utf8'))
  const ast = await openapiTS(schema)
  const fresh = `${COMMENT_HEADER}${astToString(ast)}`

  const onDisk = readFileSync(path.resolve(process.cwd(), 'src/api/generated.ts'), 'utf8')

  // Only line endings are normalized — a stray CRLF must not fail a
  // developer's checkout while a real drift (a field, a schema, a whole
  // route) still fails loudly.
  const normalize = (text: string) => text.replace(/\r\n/g, '\n')

  expect(normalize(onDisk), 'generated.ts is stale — run `npm run gen:api` and commit the result').toBe(
    normalize(fresh),
  )
})
