import { afterEach, expect, it, vi } from 'vitest'

import { ApiError, PROJECT_IMPORT_BODY_MAX, api } from './client'

afterEach(() => vi.unstubAllGlobals())

it('has the project import body limit of 1,032 MiB', () => {
  expect(PROJECT_IMPORT_BODY_MAX).toBe(1_082_130_432)
})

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

function recordFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn(
    async (_input: RequestInfo | URL, _init?: RequestInit) =>
      new Response(status === 204 ? null : JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

it('PATCHes the user settings with only the fields given', async () => {
  const fetchMock = recordFetch({})
  const appearance = { theme: 'dark', accent: 'green', text_size: 'large' } as const
  await api.patchMySettings({ appearance })
  expect(fetchMock).toHaveBeenCalledWith(
    '/api/me/settings',
    expect.objectContaining({ method: 'PATCH', body: JSON.stringify({ appearance }), keepalive: true }),
  )
})

it('checks Copilot with GET /api/copilot/check', async () => {
  const fetchMock = recordFetch({ found: true, path: 'C:\\npm\\copilot.cmd', version: '1.2.3', message: 'ok' })
  expect((await api.checkCopilot()).version).toBe('1.2.3')
  expect(fetchMock.mock.calls[0][0]).toBe('/api/copilot/check')
  expect(fetchMock.mock.calls[0][1]?.method).toBeUndefined()
})

it('pins and unpins under /api/me/pins, with the project id encoded', async () => {
  const fetchMock = recordFetch({})
  await api.pinProject('my project')
  await api.unpinProject('my project')
  expect(fetchMock.mock.calls.map((call) => [call[0], call[1]?.method])).toEqual([
    ['/api/me/pins/my%20project', 'PUT'],
    ['/api/me/pins/my%20project', 'DELETE'],
  ])
})

it('reads, writes and deletes the layout of a project under /api/me/layouts', async () => {
  const get = recordFetch({ layout: null })
  expect(await api.getLayout('demo')).toEqual({ layout: null })
  expect(get.mock.calls[0][0]).toBe('/api/me/layouts/demo')

  const put = recordFetch(null, 204)
  await api.putLayout('demo', { dockview: { grid: {} }, palette: 'collapsed' })
  expect(put.mock.calls[0][0]).toBe('/api/me/layouts/demo')
  expect(put.mock.calls[0][1]).toMatchObject({ method: 'PUT', body: '{"dockview":{"grid":{}},"palette":"collapsed"}' })

  const del = recordFetch(null, 204)
  await api.deleteLayout('demo')
  expect(del.mock.calls[0][0]).toBe('/api/me/layouts/demo')
  expect(del.mock.calls[0][1]).toMatchObject({ method: 'DELETE' })
})

it('sends an import with its target folder, the drop point and each relative path', async () => {
  const fetchSpy = vi.fn(async () => new Response(JSON.stringify({}), { status: 200 }))
  vi.stubGlobal('fetch', fetchSpy)
  const file = new File(['x'], 'a.md')
  await api.importFiles('demo', [{ file, path: 'notes/a.md' }], { into: 'files/in', place: { x: 1, y: 2 } })
  const [url, init] = fetchSpy.mock.calls[0] as unknown as [string, RequestInit]
  expect(url).toBe('/api/projects/demo/files')
  const form = init.body as FormData
  expect(form.get('into')).toBe('files/in')
  expect(form.get('x')).toBe('1')
  expect(form.get('y')).toBe('2')
  expect((form.get('uploads') as File).name).toBe('notes/a.md')
})

it('sends no drop point for an import from the Files panel', async () => {
  const fetchSpy = vi.fn(async () => new Response(JSON.stringify({}), { status: 200 }))
  vi.stubGlobal('fetch', fetchSpy)
  await api.importFiles('demo', [{ file: new File(['x'], 'a.md'), path: 'a.md' }], { into: 'files' })
  const form = (fetchSpy.mock.calls[0] as unknown as [string, RequestInit])[1].body as FormData
  expect(form.has('x')).toBe(false)
})

it('builds the range read and the cached raw URL', async () => {
  const fetchSpy = vi.fn(async () => new Response(JSON.stringify({ path: 'a', offset: 0, end: 1, size: 1, text: 'a' }), { status: 200 }))
  vi.stubGlobal('fetch', fetchSpy)
  await api.readRange('demo', 'agents/a/runs/r 1/run.log', -262144)
  expect((fetchSpy.mock.calls[0] as unknown as [string])[0]).toBe(
    '/api/projects/demo/file/range?path=agents%2Fa%2Fruns%2Fr%201%2Frun.log&offset=-262144&length=262144',
  )
  expect(api.rawUrl('demo', 'files/a b.png', '2026-10-01T10:00:00Z')).toBe(
    '/api/projects/demo/raw?path=files%2Fa%20b.png&v=2026-10-01T10%3A00%3A00Z',
  )
})

it('sends the import as the form field upload, with the signal that can stop it', async () => {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify({ id: 'demo', agents: [] }), { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  const controller = new AbortController()
  const file = new File(['zip'], 'demo.zip')
  await api.importProject(file, controller.signal)
  const [path, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
  expect(path).toBe('/api/project-imports')
  expect(init.method).toBe('POST')
  expect(init.signal).toBe(controller.signal)
  expect((init.body as FormData).get('upload')).toBeInstanceOf(File)
})

it('uses the first validation error of a 422 as the message, with the field it names', async () => {
  const msg = 'Input should be less than or equal to 600'
  respondWith(JSON.stringify({ detail: [{ loc: ['body', 'defaults', 'stage_time_limit_minutes'], msg, type: 'less_than_equal' }] }), 422)
  const failure = await api.createProject('x').catch((e) => e)
  expect(failure).toMatchObject({ status: 422, code: 'http_422', message: `stage_time_limit_minutes: ${msg}` })
})

it('gives only the message when the loc of a 422 names only the part of the request', async () => {
  respondWith(JSON.stringify({ detail: [{ loc: ['body'], msg: 'Field required', type: 'missing' }] }), 422)
  const failure = await api.createProject('x').catch((e) => e)
  expect(failure.message).toBe('Field required')
})
