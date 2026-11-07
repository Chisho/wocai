import { create } from 'zustand'

import type { EdgeView, FileChangedPayload, NodeView, ProjectView, WsEvent, XY } from '../api/types'

export type Connection = 'closed' | 'connecting' | 'open'

interface CanvasState {
  projectId: string | null
  nodes: NodeView[]
  edges: EdgeView[]
  /** Files under `files/` that no node shows: the "Not on canvas" mark. */
  notOnCanvas: string[]
  /** How many names under `files/` the app cannot use (SPEC §12). */
  notOnCanvasHidden: number
  /** The names of the folders under `agents/` with no agent node: the same
   *  mark on the folder. A run can start such an agent by name. */
  agentsNotOnCanvas: string[]
  /** How many folders under `agents/` the app cannot use the names of (SPEC §12). */
  agentsNotOnCanvasHidden: number
  /** Files of the latest run of each kind that nothing declared: the
   *  "Not declared" mark. */
  notDeclared: string[]
  /** How many names in those runs the app cannot use (SPEC §12). */
  notDeclaredHidden: number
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
  /**
   * A counter for each folder, moved by each `file.changed` frame for a
   * path under it (at any depth). The Files panel reads one folder's
   * counter (`folderChangeSeq`), so a write in another folder does not
   * read that folder again. A folder that appears deep in a tree moves the
   * counters of the folders above it too.
   */
  dirChanges: Record<string, number>
  fileTick: number
  /** The last "Show on canvas": the id of the top-level node to bring into
   *  view (an agent for a stage or an Output row). The canvas
   *  clears it when it has moved the view, so a new canvas does not do it
   *  again. */
  reveal: string | null
  reset: () => void
  replaceFromServer: (view: ProjectView, seq?: number) => void
  resync: (view: ProjectView) => void
  applyEvent: (event: WsEvent) => void
  setDragPosition: (id: string, position: XY) => void
  setConnection: (connection: Connection) => void
  select: (id: string | null) => void
  revealNode: (id: string) => void
  clearReveal: () => void
}

const EMPTY = {
  projectId: null,
  nodes: [] as NodeView[],
  edges: [] as EdgeView[],
  notOnCanvas: [] as string[],
  notOnCanvasHidden: 0,
  agentsNotOnCanvas: [] as string[],
  agentsNotOnCanvasHidden: 0,
  notDeclared: [] as string[],
  notDeclaredHidden: 0,
  seq: 0,
  connection: 'closed' as Connection,
  dragPositions: {} as Record<string, XY>,
  selectedNodeId: null as string | null,
  fileChanges: {} as Record<string, number>,
  dirChanges: {} as Record<string, number>,
  fileTick: 0,
  reveal: null as CanvasState['reveal'],
}

/** The folders above `path`, nearest first, the project root ('') last. */
function foldersAbove(path: string): string[] {
  const folders: string[] = []
  for (let slash = path.lastIndexOf('/'); slash > 0; slash = path.lastIndexOf('/', slash - 1)) {
    folders.push(path.slice(0, slash))
  }
  folders.push('')
  return folders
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

  reset: () => set({ ...EMPTY, dragPositions: {}, fileChanges: {}, dirChanges: {} }),

  // SPEC §12: the server is always authoritative. Replace, never merge — this
  // is what makes reconnect correct with no reconciliation logic.
  replaceFromServer: (view, seq) =>
    set((state) => ({
      projectId: view.id,
      nodes: view.canvas.nodes,
      edges: view.canvas.edges,
      notOnCanvas: view.not_on_canvas,
      notOnCanvasHidden: view.not_on_canvas_hidden,
      agentsNotOnCanvas: view.agents_not_on_canvas,
      agentsNotOnCanvasHidden: view.agents_not_on_canvas_hidden,
      notDeclared: view.not_declared,
      notDeclaredHidden: view.not_declared_hidden,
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
        const dirChanges = { ...state.dirChanges }
        for (const folder of foldersAbove(path)) dirChanges[folder] = tick
        return { seq: event.seq, fileTick: tick, fileChanges: { ...state.fileChanges, [path]: tick }, dirChanges }
      })
    } else {
      set({ seq: event.seq })
    }
  },

  setDragPosition: (id, position) =>
    set((state) => ({ dragPositions: { ...state.dragPositions, [id]: position } })),

  setConnection: (connection) => set({ connection }),

  select: (id) => set({ selectedNodeId: id }),

  revealNode: (id) =>
    set((state) => {
      const node = state.nodes.find((candidate) => candidate.id === id)
      if (!node) return state
      const row = (node.type === 'stage' || node.type === 'output') && node.parent
      return {
        selectedNodeId: id,
        reveal: row ? (node.parent as string) : id,
      }
    }),

  clearReveal: () => set({ reveal: null }),
}))

/** The selector a file reader uses: `path`'s change counter, 0 if no
 *  `file.changed` for it arrived since the project opened. A primitive, so
 *  the reader re-renders only when its own path changes. */
export const fileChangeSeq =
  (path: string | null) =>
  (state: CanvasState): number =>
    path === null ? 0 : (state.fileChanges[path] ?? 0)

/**
 * The selector of the Files panel: a number that moves when something in
 * `folder` (at any depth) changed, or when `folder` or a folder above it
 * was written or deleted. A primitive, so a change elsewhere does not
 * render the panel again.
 */
export const folderChangeSeq =
  (folder: string) =>
  (state: CanvasState): number => {
    let sum = state.dirChanges[folder] ?? 0
    const parts = folder.split('/').filter(Boolean)
    for (let depth = 1; depth <= parts.length; depth += 1) sum += state.fileChanges[parts.slice(0, depth).join('/')] ?? 0
    return sum
  }
