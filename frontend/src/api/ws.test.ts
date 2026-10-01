import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { connectCanvasSocket, connectUserSocket } from './ws'
import { useCanvasStore } from '../store/canvasStore'

class FakeSocket {
  static instances: FakeSocket[] = []
  onopen: (() => void) | null = null
  onmessage: ((event: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  close = vi.fn(() => this.onclose?.())
  readonly url: string

  // Longhand, not a parameter property: the scaffold's `erasableSyntaxOnly`
  // default forbids syntax that emits runtime code. Same reason as ApiError.
  constructor(url: string) {
    this.url = url
    FakeSocket.instances.push(this)
  }
}

beforeEach(() => {
  FakeSocket.instances = []
  vi.stubGlobal('WebSocket', FakeSocket as unknown as typeof WebSocket)
  vi.useFakeTimers()
  useCanvasStore.getState().reset()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('resyncs on the first connect', () => {
  const onOpen = vi.fn()
  connectCanvasSocket('demo', onOpen)
  FakeSocket.instances[0].onopen?.()
  expect(onOpen).toHaveBeenCalledTimes(1)
  expect(useCanvasStore.getState().connection).toBe('open')
})

it('reconnects after a drop and resyncs again', () => {
  const onOpen = vi.fn()
  connectCanvasSocket('demo', onOpen)
  FakeSocket.instances[0].onopen?.()
  FakeSocket.instances[0].onclose?.()
  expect(useCanvasStore.getState().connection).toBe('closed')
  vi.advanceTimersByTime(1000)
  expect(FakeSocket.instances).toHaveLength(2)
  FakeSocket.instances[1].onopen?.()
  expect(onOpen).toHaveBeenCalledTimes(2)
})

it('stops reconnecting once disposed', () => {
  const dispose = connectCanvasSocket('demo', vi.fn())
  FakeSocket.instances[0].onopen?.()
  dispose()
  vi.advanceTimersByTime(30000)
  expect(FakeSocket.instances).toHaveLength(1)
})

it('feeds incoming frames to the store', () => {
  connectCanvasSocket('demo', vi.fn())
  FakeSocket.instances[0].onopen?.()
  FakeSocket.instances[0].onmessage?.({
    data: JSON.stringify({
      type: 'canvas.changed',
      seq: 1,
      payload: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: ['files/x.txt'], not_declared: [] },
      author: { kind: 'user', id: 'local' },
    }),
  })
  expect(useCanvasStore.getState().notOnCanvas).toEqual(['files/x.txt'])
})

it('routes assistant frames to the assistant store, not the canvas store', async () => {
  const { useAssistantStore } = await import('../store/assistantStore')
  useAssistantStore.getState().resetTurns()
  connectCanvasSocket('demo', vi.fn())
  const socket = FakeSocket.instances[0]
  socket.onopen?.()
  socket.onmessage?.({
    data: JSON.stringify({
      type: 'assistant.changed',
      seq: 1,
      payload: {
        turn_id: 't1', project: 'demo', status: 'running', created_at: '2026-09-16T10:00:00Z',
        finished_at: null, requested_by: { kind: 'user', id: 'local' }, user_text: 'x',
        reply_text: null, messages: [], changes: [], changelog: '', usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
        usage_known: true, iterations: 0, reason: null, steps: [],
      },
      author: { kind: 'assistant', id: 't1' },
    }),
  })
  expect(useAssistantStore.getState().turns.t1.status).toBe('running')
  expect(useCanvasStore.getState().seq).toBe(0)
})

it('routes history frames to the history store, not the canvas store', async () => {
  const { useHistoryStore } = await import('../store/historyStore')
  useHistoryStore.getState().resetHistory()
  connectCanvasSocket('demo', vi.fn())
  const socket = FakeSocket.instances[0]
  socket.onopen?.()
  const entry = {
    id: 'h1', seq: 1, at: '2026-09-16T10:00:00Z', author: { kind: 'user', id: 'local' },
    command: 'WriteFile', summary: 'wrote files/a.md', paths: ['files/a.md'], files: [], canvas: [],
    reversible: true, reason: null, undo_of: [], skipped: [], during_runs: [], failed: null, state: 'live',
  }
  socket.onmessage?.({
    data: JSON.stringify({
      type: 'history.changed',
      seq: 1,
      payload: { entry, cursor: { undo: entry, redo: null } },
      author: { kind: 'user', id: 'local' },
    }),
  })
  expect(useHistoryStore.getState().entries[0].id).toBe('h1')
  expect(useHistoryStore.getState().cursor.undo?.id).toBe('h1')
  expect(useCanvasStore.getState().seq).toBe(0)
})

it('routes environment frames to the environment store', async () => {
  const { useEnvironmentStore } = await import('../environment/environmentStore')
  useEnvironmentStore.setState({ views: {}, lines: {} })
  connectCanvasSocket('demo', vi.fn())
  const socket = FakeSocket.instances[0]
  const view = {
    project: 'demo',
    state: 'syncing',
    live: 'sync',
    in_path: 'environment/requirements.in',
    txt_path: 'environment/requirements.txt',
    last_failed_log: null,
    logs: [],
  }
  socket.onmessage?.({
    data: JSON.stringify({ type: 'environment.changed', seq: 1, payload: view, author: { kind: 'user', id: 'local' } }),
  })
  socket.onmessage?.({
    data: JSON.stringify({
      type: 'environment.line',
      seq: 2,
      payload: { line: 'Resolved 5 packages' },
      author: { kind: 'user', id: 'local' },
    }),
  })
  expect(useEnvironmentStore.getState().views.demo.state).toBe('syncing')
  expect(useEnvironmentStore.getState().lines.demo).toEqual(['Resolved 5 packages'])
})

it('reads the runs again when a run folder itself changes (a run deleted or made)', async () => {
  const { api } = await import('./client')
  const listRuns = vi.spyOn(api, 'listRuns').mockResolvedValue({ runs: [] })
  connectCanvasSocket('demo', vi.fn())
  const socket = FakeSocket.instances[0]
  socket.onopen?.()
  listRuns.mockClear()
  const frame = (seq: number, path: string) => ({
    data: JSON.stringify({ type: 'file.changed', seq, payload: { path }, author: { kind: 'user', id: 'local' } }),
  })
  socket.onmessage?.(frame(1, 'agents/a/runs/r1'))
  expect(listRuns).toHaveBeenCalledWith('demo')
  listRuns.mockClear()
  socket.onmessage?.(frame(2, 'agents/a/runs/r1/run.log'))
  expect(listRuns).not.toHaveBeenCalled()
  listRuns.mockRestore()
})

it('the user socket subscribes without a project and hands on each frame', () => {
  const onEvent = vi.fn()
  const onOpen = vi.fn()
  connectUserSocket(onEvent, onOpen)
  const socket = FakeSocket.instances[0]
  expect(socket.url).toMatch(/\/ws$/)
  socket.onopen?.()
  expect(onOpen).toHaveBeenCalledTimes(1)
  socket.onmessage?.({
    data: JSON.stringify({
      type: 'project.status',
      seq: 1,
      payload: { project: 'p', status: { kind: 'idle' }, changed_at: null },
      author: { kind: 'agent_run', id: 'r1' },
    }),
  })
  expect(onEvent).toHaveBeenCalledWith(expect.objectContaining({ type: 'project.status' }))
  expect(useCanvasStore.getState().connection).toBe('closed')
})

it('the user socket reconnects after a drop and calls onOpen again, until disposed', () => {
  const onOpen = vi.fn()
  const dispose = connectUserSocket(vi.fn(), onOpen)
  FakeSocket.instances[0].onopen?.()
  FakeSocket.instances[0].onclose?.()
  vi.advanceTimersByTime(1000)
  expect(FakeSocket.instances).toHaveLength(2)
  FakeSocket.instances[1].onopen?.()
  expect(onOpen).toHaveBeenCalledTimes(2)
  dispose()
  vi.advanceTimersByTime(30_000)
  expect(FakeSocket.instances).toHaveLength(2)
})
