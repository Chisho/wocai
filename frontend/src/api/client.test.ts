import { afterEach, expect, it, vi } from 'vitest'

import { ApiError, api } from './client'

afterEach(() => vi.unstubAllGlobals())

function respondWith(body: string, status: number, contentType = 'application/json') {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(body, { status, headers: { 'Content-Type': contentType } })),
  )
}

it('surfaces the server error envelope as an ApiError', async () => {
  respondWith(JSON.stringify({ error: { code: 'name_conflict', message: 'taken', detail: null } }), 409)
  const failure = await api.createProject('x').catch((e) => e)
  expect(failure).toBeInstanceOf(ApiError)
  expect(failure).toMatchObject({ status: 409, code: 'name_conflict', message: 'taken', detail: null })
})

it('carries the envelope\'s detail verbatim, for the one flow that reads it', async () => {
  respondWith(
    JSON.stringify({ error: { code: 'model_in_use', message: 'still used', detail: 'extractor, writer' } }),
    409,
  )
  const failure = await api.createProject('x').catch((e) => e)
  expect(failure.detail).toBe('extractor, writer')
})

it('falls back to a status-shaped code for a body that is not our envelope', async () => {
  // FastAPI's own 422 shape is {"detail": [...]}, not our envelope.
  respondWith(JSON.stringify({ detail: [{ loc: ['body', 'name'], msg: 'field required' }] }), 422)
  const failure = await api.createProject('x').catch((e) => e)
  expect(failure).toBeInstanceOf(ApiError)
  expect(failure.status).toBe(422)
  expect(failure.code).toBe('http_422')
})

it('turns a non-JSON error page into an ApiError, not a SyntaxError', async () => {
  respondWith('<html>502 Bad Gateway</html>', 502, 'text/html')
  const failure = await api.createProject('x').catch((e) => e)
  expect(failure).toBeInstanceOf(ApiError)
  expect(failure.status).toBe(502)
  expect(failure.code).toBe('http_502')
})

it('turns a network failure into an ApiError, not a raw TypeError', async () => {
  // fetch() rejecting outright — the backend is down. This is the case the UI
  // hits during the reconnect exit test, so it must not surface as a TypeError.
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => {
      throw new TypeError('Failed to fetch')
    }),
  )
  const failure = await api.listProjects().catch((e) => e)
  expect(failure).toBeInstanceOf(ApiError)
  expect(failure.status).toBe(0)
  expect(failure.code).toBe('network')
})

function recordRequests() {
  const calls: { url: string; init?: RequestInit }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init })
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } })
    }),
  )
  return calls
}

it('pins an Output by carrying its id in the body, so a nested name still routes (I-1)', async () => {
  const calls = recordRequests()
  await api.pinOutput('demo', 'out:n_1:out/a b#c%.md', 'r1')
  expect(calls[0].url).toBe('/api/projects/demo/outputs/pin')
  expect(calls[0].init?.method).toBe('POST')
  expect(JSON.parse(String(calls[0].init?.body))).toEqual({ node_id: 'out:n_1:out/a b#c%.md', run_id: 'r1' })
})

it('encodes every id that goes in a URL path segment', async () => {
  const calls = recordRequests()
  const odd = 'a b#c?d%e'
  await api.getProject(odd)
  await api.patchNode('p', odd, { position: { x: 0, y: 0 } })
  await api.removeNode('p', odd)
  await api.disconnect('p', odd)
  await api.deleteStage('p', odd, odd)
  await api.getRun('p', odd, odd)
  await api.cancelTurn('p', odd)
  await api.turnRange('p', odd)
  const encoded = encodeURIComponent(odd)
  expect(calls.map((c) => c.url)).toEqual([
    `/api/projects/${encoded}`,
    `/api/projects/p/nodes/${encoded}`,
    `/api/projects/p/nodes/${encoded}?delete_backing=false`,
    `/api/projects/p/edges/${encoded}`,
    `/api/projects/p/agents/${encoded}/stages/${encoded}`,
    `/api/projects/p/agents/${encoded}/runs/${encoded}`,
    `/api/projects/p/assistant/turns/${encoded}/cancel`,
    `/api/projects/p/history/turns/${encoded}`,
  ])
})
