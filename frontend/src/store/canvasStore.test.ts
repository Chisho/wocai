import { beforeEach, describe, expect, it } from 'vitest'

import { fileChangeSeq, folderChangeSeq, useCanvasStore } from './canvasStore'
import type { NodeView, ProjectView } from '../api/types'

const node = (id: string, x = 0, y = 0): NodeView => ({
  id,
  type: 'input',
  path: `files/${id}.txt`,
  position: { x, y },
  parent: null,
  label: `${id}.txt`,
  status: 'ok',
  description: null,
  resolved_path: null,
  stale: null,
  template_error: null,
  stage_folders: [],
  stages_not_on_canvas: [],
  stages_error: null,
})

const view = (nodes: NodeView[]): ProjectView => ({
  id: 'demo',
  canvas: { nodes, edges: [] },
  not_on_canvas: [],
  not_on_canvas_hidden: 0,
  agents_not_on_canvas: [],
  agents_not_on_canvas_hidden: 0,
  not_declared: [],
  not_declared_hidden: 0,
})

beforeEach(() => useCanvasStore.getState().reset())

describe('canvasStore', () => {
  it('takes server state verbatim', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 1)
    expect(useCanvasStore.getState().nodes.map((n) => n.id)).toEqual(['a'])
    expect(useCanvasStore.getState().seq).toBe(1)
  })

  it('drops a node the server no longer reports rather than merging it', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a'), node('b')]), 1)
    useCanvasStore.getState().replaceFromServer(view([node('b')]), 2)
    expect(useCanvasStore.getState().nodes.map((n) => n.id)).toEqual(['b'])
  })

  it('ignores an event whose seq is not newer', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 5)
    useCanvasStore.getState().applyEvent({
      type: 'canvas.changed',
      seq: 5,
      payload: view([]),
      author: { kind: 'user', id: 'local' },
    })
    expect(useCanvasStore.getState().nodes.map((n) => n.id)).toEqual(['a'])
  })

  it('applies an event whose seq is newer', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 1)
    useCanvasStore.getState().applyEvent({
      type: 'canvas.changed',
      seq: 2,
      payload: view([node('c')]),
      author: { kind: 'user', id: 'local' },
    })
    expect(useCanvasStore.getState().nodes.map((n) => n.id)).toEqual(['c'])
  })

  it('keeps a drag position until the server confirms that same position', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a', 0, 0)]), 1)
    useCanvasStore.getState().setDragPosition('a', { x: 50, y: 50 })
    useCanvasStore.getState().replaceFromServer(view([node('a', 0, 0)]), 2)
    expect(useCanvasStore.getState().dragPositions.a).toEqual({ x: 50, y: 50 })
    useCanvasStore.getState().replaceFromServer(view([node('a', 50, 50)]), 3)
    expect(useCanvasStore.getState().dragPositions.a).toBeUndefined()
  })

  it('forgets drag positions for nodes that no longer exist', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 1)
    useCanvasStore.getState().setDragPosition('a', { x: 5, y: 5 })
    useCanvasStore.getState().replaceFromServer(view([]), 2)
    expect(useCanvasStore.getState().dragPositions).toEqual({})
  })

  it('clears the selection when the selected node disappears', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 1)
    useCanvasStore.getState().select('a')
    expect(useCanvasStore.getState().selectedNodeId).toBe('a')
    useCanvasStore.getState().replaceFromServer(view([]), 2)
    expect(useCanvasStore.getState().selectedNodeId).toBeNull()
  })

  it('keeps the selection when the node is still present', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 1)
    useCanvasStore.getState().select('a')
    useCanvasStore.getState().replaceFromServer(view([node('a', 9, 9)]), 2)
    expect(useCanvasStore.getState().selectedNodeId).toBe('a')
  })

  const fileChanged = (seq: number, path: string) =>
    useCanvasStore.getState().applyEvent({
      type: 'file.changed', seq, payload: { path }, author: { kind: 'assistant', id: 't1' },
    })

  it('counts each file.changed path so an open editor can refresh', () => {
    fileChanged(7, 'agents/x/soul.md')
    expect(fileChangeSeq('agents/x/soul.md')(useCanvasStore.getState())).toBe(1)
    expect(fileChangeSeq('agents/y/soul.md')(useCanvasStore.getState())).toBe(0)
    expect(fileChangeSeq(null)(useCanvasStore.getState())).toBe(0)
    expect(useCanvasStore.getState().seq).toBe(7)
  })

  it('keeps every path of back-to-back frames, not only the last (M-2)', () => {
    // An undo rewrites two files: two frames arrive before React renders.
    fileChanged(3, 'a.md')
    fileChanged(4, 'b.md')
    const state = useCanvasStore.getState()
    expect(fileChangeSeq('a.md')(state)).toBe(1)
    expect(fileChangeSeq('b.md')(state)).toBe(2)
  })

  it("leaves another path's number alone, so its readers do not re-render (M-1)", () => {
    fileChanged(3, 'a.md')
    const before = fileChangeSeq('a.md')(useCanvasStore.getState())
    fileChanged(4, 'runs/r1/out.md')
    fileChanged(5, 'runs/r1/log.md')
    expect(fileChangeSeq('a.md')(useCanvasStore.getState())).toBe(before)
  })

  it('still moves a path forward after a resync restarts the server seq', () => {
    fileChanged(5, 'a.md')
    useCanvasStore.getState().resync(view([]))
    fileChanged(1, 'a.md')
    expect(fileChangeSeq('a.md')(useCanvasStore.getState())).toBe(2)
  })

  it('forgets every count on reset (a project switch)', () => {
    fileChanged(5, 'a.md')
    useCanvasStore.getState().reset()
    expect(fileChangeSeq('a.md')(useCanvasStore.getState())).toBe(0)
  })
})

describe('canvasStore resync', () => {
  // The freeze: hub._seq restarts at 1 after a backend restart, and every
  // subsequent event is <= the mark left by the previous backend, so
  // applyEvent drops all of them while the connection still reads 'open'.
  it('does not freeze after a backend restart resets the server sequence', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 5)
    useCanvasStore.getState().resync(view([node('a')]))
    expect(useCanvasStore.getState().seq).toBe(0)
    useCanvasStore.getState().applyEvent({
      type: 'canvas.changed',
      seq: 1,
      payload: view([node('z')]),
      author: { kind: 'user', id: 'local' },
    })
    expect(useCanvasStore.getState().nodes.map((n) => n.id)).toEqual(['z'])
  })

  // The other half of the contract, and the reason resync is a separate action:
  // a mutation's own HTTP response must NOT reset the mark, or a frame the
  // socket buffered before it would be replayed over newer state.
  it('keeps the high-water mark when a mutation response replaces state', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a')]), 5)
    useCanvasStore.getState().replaceFromServer(view([node('b')]))
    expect(useCanvasStore.getState().seq).toBe(5)
    useCanvasStore.getState().applyEvent({
      type: 'canvas.changed',
      seq: 4,
      payload: view([node('stale')]),
      author: { kind: 'user', id: 'local' },
    })
    expect(useCanvasStore.getState().nodes.map((n) => n.id)).toEqual(['b'])
  })
})

const fileChanged = (seq: number, path: string) => ({
  type: 'file.changed' as const,
  seq,
  payload: { path },
  author: { kind: 'user' as const, id: 'local' },
})

describe('canvasStore — Phase 9', () => {
  it('takes the two file marks and their hidden counts from the server', () => {
    useCanvasStore.getState().replaceFromServer({
      id: 'demo',
      canvas: { nodes: [], edges: [] },
      not_on_canvas: ['files/a.csv'],
      not_on_canvas_hidden: 1,
      agents_not_on_canvas: ['stray'],
      agents_not_on_canvas_hidden: 3,
      not_declared: ['agents/a/runs/r1/x.py'],
      not_declared_hidden: 2,
    })
    expect(useCanvasStore.getState().notOnCanvas).toEqual(['files/a.csv'])
    expect(useCanvasStore.getState().agentsNotOnCanvas).toEqual(['stray'])
    expect(useCanvasStore.getState().agentsNotOnCanvasHidden).toBe(3)
    expect(useCanvasStore.getState().notDeclared).toEqual(['agents/a/runs/r1/x.py'])
    expect(useCanvasStore.getState().notOnCanvasHidden).toBe(1)
    expect(useCanvasStore.getState().notDeclaredHidden).toBe(2)
  })

  it('moves the counter of a folder when a file in it or under it changes', () => {
    const files = () => folderChangeSeq('files')(useCanvasStore.getState())
    const notes = () => folderChangeSeq('files/notes')(useCanvasStore.getState())
    const before = [files(), notes()]
    useCanvasStore.getState().applyEvent(fileChanged(1, 'files/notes/a.md'))
    expect(files()).toBeGreaterThan(before[0])
    expect(notes()).toBeGreaterThan(before[1])
    const other = folderChangeSeq('agents')(useCanvasStore.getState())
    expect(other).toBe(0)
  })

  it('moves the counter of a folder when the folder above it is deleted', () => {
    const run = () => folderChangeSeq('agents/a/runs/r1/out')(useCanvasStore.getState())
    const before = run()
    useCanvasStore.getState().applyEvent(fileChanged(1, 'agents/a/runs/r1'))
    expect(run()).toBeGreaterThan(before)
  })

  it('clears the reveal once the canvas has used it', () => {
    useCanvasStore.getState().replaceFromServer(view([node('n1')]))
    useCanvasStore.getState().revealNode('n1')
    expect(useCanvasStore.getState().reveal).toBe('n1')
    useCanvasStore.getState().clearReveal()
    expect(useCanvasStore.getState().reveal).toBeNull()
    expect(useCanvasStore.getState().selectedNodeId).toBe('n1')
  })

  it('reveals a stage on the canvas through its agent, and selects the stage', () => {
    useCanvasStore.getState().replaceFromServer(view([node('a1'), { ...node('s1'), type: 'stage', parent: 'a1' }]))
    useCanvasStore.getState().revealNode('s1')
    const state = useCanvasStore.getState()
    expect(state.selectedNodeId).toBe('s1')
    expect(state.reveal).toBe('a1')
  })
})
