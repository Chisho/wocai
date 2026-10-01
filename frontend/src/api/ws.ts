import { api } from './client'
import { useEnvironmentStore } from '../environment/environmentStore'
import { parseRunPath } from '../runPath'
import { useAssistantStore } from '../store/assistantStore'
import { useCanvasStore } from '../store/canvasStore'
import { useHistoryStore } from '../store/historyStore'
import { useRunStore } from '../store/runStore'
import type { EnvironmentLinePayload, EnvironmentView, FileChangedPayload, WsEvent } from './types'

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

  // The environment view: re-read on every open (the resync), and after a
  // write under `environment/` — an edit of requirements.in makes the
  // environment stale, and the server sends no `environment.changed` then.
  const reloadEnvironment = () => {
    useEnvironmentStore
      .getState()
      .load(projectId)
      .catch(() => {
        // Same reasoning as the runs read above.
      })
  }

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
      reloadEnvironment()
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
      // The environment frames carry no `seq` order of their own to keep:
      // each `environment.changed` is the whole view, and the lines are
      // shown as they come.
      if (frame.type === 'environment.changed') {
        useEnvironmentStore.getState().applyView(frame.payload as EnvironmentView)
        return
      }
      if (frame.type === 'environment.line') {
        useEnvironmentStore.getState().appendLine(projectId, (frame.payload as EnvironmentLinePayload).line)
        return
      }
      if (frame.type === 'file.changed') {
        const changed = parseRunPath((frame.payload as FileChangedPayload).path)
        if (changed && changed.rest.length === 0) reloadRuns()
      }
      if (frame.type === 'file.changed' && (frame.payload as FileChangedPayload).path.startsWith('environment/')) {
        reloadEnvironment()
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
 * subscribes it to the topic of the user (Task 6). It carries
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
