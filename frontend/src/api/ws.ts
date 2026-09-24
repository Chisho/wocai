import { api } from './client'
import { useAssistantStore } from '../store/assistantStore'
import { useCanvasStore } from '../store/canvasStore'
import { useHistoryStore } from '../store/historyStore'
import { useRunStore } from '../store/runStore'
import type { WsEvent } from './types'

const MAX_BACKOFF_MS = 10_000

/**
 * Subscribe to one project's live events.
 *
 * `onOpen` fires on every successful connect, the first included — the caller
 * uses it to re-GET the project. SPEC §12: a dropped socket resyncs from the
 * server, it never replays or merges buffered state.
 */
export function connectCanvasSocket(projectId: string, onOpen: () => void): () => void {
  const store = useCanvasStore
  let socket: WebSocket | null = null
  let attempt = 0
  let disposed = false

  const open = () => {
    if (disposed) return
    store.getState().setConnection('connecting')
    const base = window.location.origin.replace(/^http/, 'ws')
    socket = new WebSocket(`${base}/ws?project=${encodeURIComponent(projectId)}`)

    socket.onopen = () => {
      attempt = 0
      store.getState().setConnection('open')
      onOpen()
      // SPEC §12: a dropped socket resyncs from the server. The project view
      // is the caller's job (it owns the project fetch); runs have no other
      // owner, so this module re-GETs them here. Without it the monitor keeps
      // rendering whatever it held when the socket died — and a run that
      // finished or failed during the outage would still read as running.
      api
        .listRuns(projectId)
        .then((result) => useRunStore.getState().resyncRuns(result.runs))
        .catch(() => {
          // Same transport as the socket: if this GET fails, the socket is
          // about to drop too and the next reconnect retries. Nothing is
          // invented meanwhile — the store keeps the last state the server
          // confirmed, and the header badge stops reading "open" the moment
          // the socket goes.
        })
      api
        .listTurns(projectId)
        .then((result) => useAssistantStore.getState().resyncTurns(result.turns, result.has_more))
        .catch(() => {
          // Same reasoning as the runs resync above.
        })
      api
        .getHistory(projectId)
        .then((result) => useHistoryStore.getState().resyncHistory(result.entries, result.cursor))
        .catch(() => {
          // Same reasoning as the runs resync above.
        })
    }

    socket.onmessage = (event) => {
      const frame = JSON.parse(event.data) as WsEvent
      // One numbered stream, two projections. A run's progress is not canvas
      // state — a stage finishing must not rewrite nodes and edges — so
      // `run.changed` goes to the run store alone. Each store keeps its own
      // high-water mark over the same `seq` sequence, which is enough: both
      // marks only ever move forward, and neither needs the other's.
      if (frame.type === 'history.changed') {
        useHistoryStore.getState().applyHistoryEvent(frame)
        return
      }
      if (frame.type === 'assistant.changed') {
        useAssistantStore.getState().applyAssistantEvent(frame)
        return
      }
      if (frame.type === 'run.changed') {
        useRunStore.getState().applyRunEvent(frame)
        return
      }
      store.getState().applyEvent(frame)
    }
    socket.onclose = () => {
      store.getState().setConnection('closed')
      if (disposed) return
      attempt += 1
      setTimeout(open, Math.min(1000 * 2 ** (attempt - 1), MAX_BACKOFF_MS))
    }
  }

  open()
  return () => {
    disposed = true
    socket?.close()
  }
}
