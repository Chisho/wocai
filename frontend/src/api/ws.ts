import { api } from './client'
import { parseRunPath } from '../runPath'
import { useAppStore } from '../store/appStore'
import { useAssistantStore } from '../store/assistantStore'
import { useCanvasStore } from '../store/canvasStore'
import { useHistoryStore } from '../store/historyStore'
import { useRunStore } from '../store/runStore'
import type { FileChangedPayload, WsEvent } from './types'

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

  // The runs, read again: on every open (the resync), and when a run folder
  // itself is made or deleted. A delete sends no `run.changed` frame, and
  // without this read a deleted run stays in the Runs panel and the Console
  // of every other client.
  const reloadRuns = () => {
    api
      .listRuns(projectId)
      .then((result) => useRunStore.getState().resyncRuns(result.runs))
      .catch(() => {
        // Same transport as the socket: if this GET fails, the socket is
        // about to drop too and the next reconnect retries.
      })
  }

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
      // owner, so this module reads them again. Without it the Runs panel
      // keeps rendering whatever it held when the socket died, and a run that
      // finished or failed during the outage would still read as running.
      reloadRuns()
      api
        .listTurns(projectId)
        .then((result) => useAssistantStore.getState().resyncTurns(result.turns, result.has_more))
        .catch(() => {
          // Same reasoning as the runs read above.
        })
      api
        .getHistory(projectId)
        .then((result) => useHistoryStore.getState().resyncHistory(result.entries, result.cursor))
        .catch(() => {
          // Same reasoning as the runs read above.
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
      // The runtime view is read again when a run or a turn ends, and on no
      // other frame: its `copilot_version` comes with the first sandboxed
      // start of a stage or a turn, and the toolbar's tooltip shows it.
      if (frame.type === 'assistant.changed') {
        if (useAssistantStore.getState().applyAssistantEvent(frame)) useAppStore.getState().reloadRuntime()
        return
      }
      if (frame.type === 'run.changed') {
        if (useRunStore.getState().applyRunEvent(frame)) useAppStore.getState().reloadRuntime()
        return
      }
      if (frame.type === 'file.changed') {
        const changed = parseRunPath((frame.payload as FileChangedPayload).path)
        if (changed && changed.rest.length === 0) reloadRuns()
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

/**
 * The user's own socket (Phase 9): `/ws` with no project, so the server
 * subscribes it to the topic of the user. It carries
 * `project.status` for each project of the user, for the picker and the
 * switcher. It is open while the app is open, the picker included.
 *
 * `onOpen` runs on every connect, the first included: the caller reads the
 * list again (SPEC §12: a dropped socket resyncs from the server). It does
 * not touch the connection state of the toolbar; that is the project socket.
 */
export function connectUserSocket(onEvent: (event: WsEvent) => void, onOpen?: () => void): () => void {
  let socket: WebSocket | null = null
  let attempt = 0
  let disposed = false

  const open = () => {
    if (disposed) return
    const base = window.location.origin.replace(/^http/, 'ws')
    socket = new WebSocket(`${base}/ws`)
    socket.onopen = () => {
      attempt = 0
      onOpen?.()
    }
    socket.onmessage = (event) => onEvent(JSON.parse(event.data) as WsEvent)
    socket.onclose = () => {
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
