import { create } from 'zustand'

import type { EdgeView, FileChangedPayload, NodeView, ProjectView, WsEvent, XY } from '../api/types'

export type Connection = 'closed' | 'connecting' | 'open'

interface CanvasState {
  projectId: string | null
  nodes: NodeView[]
  edges: EdgeView[]
  unplaced: string[]
  seq: number
  connection: Connection
  dragPositions: Record<string, XY>
  selectedNodeId: string | null
  /**
   * A counter per path, bumped by every `file.changed` frame for it. A map,
   * not one "last change" slot: an undo (or an undone Assistant turn) sends
   * several frames back to back, React batches them, and a single slot would
   * keep only the last — a window on an earlier path would never reload. A
   * reader selects its own path's number (`fileChangeSeq`), so a frame for
   * another path does not re-render it. The numbers come from `fileTick`,
   * not the frame's `seq`: after a backend restart the hub's seq starts at 1
   * again, and a repeated number would read as "no change".
   */
  fileChanges: Record<string, number>
  fileTick: number
  reset: () => void
  replaceFromServer: (view: ProjectView, seq?: number) => void
  resync: (view: ProjectView) => void
  applyEvent: (event: WsEvent) => void
  setDragPosition: (id: string, position: XY) => void
  setConnection: (connection: Connection) => void
  select: (id: string | null) => void
}

const EMPTY = {
  projectId: null,
  nodes: [] as NodeView[],
  edges: [] as EdgeView[],
  unplaced: [] as string[],
  seq: 0,
  connection: 'closed' as Connection,
  dragPositions: {} as Record<string, XY>,
  selectedNodeId: null as string | null,
  fileChanges: {} as Record<string, number>,
  fileTick: 0,
}

/** A drag position lives only until the server reports that same position. */
function pruneDragPositions(
  current: Record<string, XY>,
  nodes: NodeView[],
): Record<string, XY> {
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const next: Record<string, XY> = {}
  for (const [id, local] of Object.entries(current)) {
    const node = byId.get(id)
    if (!node) continue
    if (node.position && node.position.x === local.x && node.position.y === local.y) continue
    next[id] = local
  }
  return next
}

export const useCanvasStore = create<CanvasState>((set, get) => ({
  ...EMPTY,

  reset: () => set({ ...EMPTY, dragPositions: {}, fileChanges: {} }),

  // SPEC §12: the server is always authoritative. Replace, never merge — this
  // is what makes reconnect correct with no reconciliation logic.
  replaceFromServer: (view, seq) =>
    set((state) => ({
      projectId: view.id,
      nodes: view.canvas.nodes,
      edges: view.canvas.edges,
      unplaced: [...view.not_on_canvas, ...view.not_declared],
      seq: seq ?? state.seq,
      dragPositions: pruneDragPositions(state.dragPositions, view.canvas.nodes),
      selectedNodeId: view.canvas.nodes.some((n) => n.id === state.selectedNodeId)
        ? state.selectedNodeId
        : null,
    })),

  // A full resync over a freshly opened socket. Distinct from
  // replaceFromServer, which keeps the high-water mark because it carries one
  // mutation's own HTTP response and must still reject frames the socket
  // buffered before it. A resync has no such ordering to preserve: the server
  // is authoritative and the sequence it is about to send starts wherever that
  // server's hub currently stands. After a backend restart that is 1 again, so
  // carrying the old mark over discards every event from the new backend
  // forever while the header still reads "open" — the client silently freezes.
  resync: (view) => get().replaceFromServer(view, 0),

  applyEvent: (event) => {
    if (event.seq <= get().seq) return // stale or duplicate frame
    if (event.type === 'canvas.changed') {
      get().replaceFromServer(event.payload as ProjectView, event.seq)
    } else if (event.type === 'file.changed') {
      const { path } = event.payload as FileChangedPayload
      set((state) => {
        const tick = state.fileTick + 1
        return { seq: event.seq, fileTick: tick, fileChanges: { ...state.fileChanges, [path]: tick } }
      })
    } else {
      set({ seq: event.seq })
    }
  },

  setDragPosition: (id, position) =>
    set((state) => ({ dragPositions: { ...state.dragPositions, [id]: position } })),

  setConnection: (connection) => set({ connection }),

  select: (id) => set({ selectedNodeId: id }),
}))

/** The selector a file reader uses: `path`'s change counter, 0 if no
 *  `file.changed` for it arrived since the project opened. A primitive, so
 *  the reader re-renders only when its own path changes. */
export const fileChangeSeq =
  (path: string | null) =>
  (state: CanvasState): number =>
    path === null ? 0 : (state.fileChanges[path] ?? 0)
