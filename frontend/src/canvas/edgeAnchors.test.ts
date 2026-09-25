import { describe, expect, it } from 'vitest'

import { BROKEN_EDGE_HANDLE, resolveEdgeAnchor, resolveEdgeEndpoints, undrawableEdges } from './edgeAnchors'

describe('resolveEdgeAnchor', () => {
  it('anchors directly on a rendered top-level node (input/agent/script)', () => {
    const nodeIds = new Set(['files/a.csv', 'agents/x'])
    expect(resolveEdgeAnchor('agents/x', nodeIds, new Map())).toEqual({ nodeId: 'agents/x' })
    expect(resolveEdgeAnchor('files/a.csv', nodeIds, new Map())).toEqual({ nodeId: 'files/a.csv' })
  })

  it('anchors a live row (stage or Output that still has a NodeView) on its agent, at its own handle', () => {
    const nodeIds = new Set(['agents/x'])
    const rowOwner = new Map([['out:agents/x:report.md', 'agents/x']])
    expect(resolveEdgeAnchor('out:agents/x:report.md', nodeIds, rowOwner)).toEqual({
      nodeId: 'agents/x',
      handleId: 'out:agents/x:report.md',
    })
  })

  it('anchors a broken Output (template entry removed, agent still there) on the agent, at the broken handle', () => {
    const nodeIds = new Set(['agents/x'])
    // No rowOwner entry: the entry left the template, so no NodeView (and so
    // no rendered row handle) exists for it any more.
    expect(resolveEdgeAnchor('out:agents/x:removed.md', nodeIds, new Map())).toEqual({
      nodeId: 'agents/x',
      handleId: BROKEN_EDGE_HANDLE,
    })
  })

  it('resolves to nothing when the agent itself is also gone', () => {
    const nodeIds = new Set<string>() // agents/x no longer exists either
    expect(resolveEdgeAnchor('out:agents/x:removed.md', nodeIds, new Map())).toBeNull()
  })

  it('resolves to nothing for an id that is neither a node, a row, nor a parseable Output id', () => {
    expect(resolveEdgeAnchor('garbage', new Set(), new Map())).toBeNull()
  })
})

describe('resolveEdgeEndpoints', () => {
  it('resolves a plain edge between two live nodes (the common case)', () => {
    const nodeIds = new Set(['files/a.csv', 'agents/x'])
    const result = resolveEdgeEndpoints({ source: 'files/a.csv', target: 'agents/x' }, nodeIds, new Map())
    expect(result).toEqual({ source: { nodeId: 'files/a.csv' }, target: { nodeId: 'agents/x' } })
  })

  it('keeps a live row endpoint on its own row handle', () => {
    const nodeIds = new Set(['agents/x', 'agents/y'])
    const rowOwner = new Map([['out:agents/x:report.md', 'agents/x']])
    const result = resolveEdgeEndpoints(
      { source: 'out:agents/x:report.md', target: 'agents/y' },
      nodeIds,
      rowOwner,
    )
    expect(result).toEqual({
      source: { nodeId: 'agents/x', handleId: 'out:agents/x:report.md' },
      target: { nodeId: 'agents/y' },
    })
  })

  it('anchors a broken chain edge on its surviving agent, never drops it (SPEC §12)', () => {
    const nodeIds = new Set(['agents/x', 'agents/y'])
    const result = resolveEdgeEndpoints(
      { source: 'out:agents/x:removed.md', target: 'agents/y' },
      nodeIds,
      new Map(),
    )
    expect(result).toEqual({
      source: { nodeId: 'agents/x', handleId: BROKEN_EDGE_HANDLE },
      target: { nodeId: 'agents/y' },
    })
  })

  it('anchors on the surviving target when the source Output\'s own agent is gone too', () => {
    const nodeIds = new Set(['agents/y']) // agents/x (the source's agent) no longer exists
    const result = resolveEdgeEndpoints(
      { source: 'out:agents/x:removed.md', target: 'agents/y' },
      nodeIds,
      new Map(),
    )
    expect(result).toEqual({
      source: { nodeId: 'agents/y', handleId: BROKEN_EDGE_HANDLE },
      target: { nodeId: 'agents/y' },
    })
  })

  it('returns null only when both endpoints are gone — nothing anywhere left to draw on', () => {
    const result = resolveEdgeEndpoints(
      { source: 'out:agents/x:removed.md', target: 'out:agents/y:also-removed.md' },
      new Set(),
      new Map(),
    )
    expect(result).toBeNull()
  })
})

describe('undrawableEdges', () => {
  it('lists only the edges with neither end left to draw on (BUG-030)', () => {
    const nodeIds = new Set(['agents/x', 'files/a.csv'])
    const edges = [
      { id: 'e1', source: 'files/a.csv', target: 'agents/x' },
      // Broken but drawable: its Output left the template, its agent did not.
      { id: 'e2', source: 'out:agents/x:gone.md', target: 'agents/y' },
      // Both agents gone: nothing to anchor on.
      { id: 'e3', source: 'out:agents/gone:r.md', target: 'agents/also-gone' },
    ]
    expect(undrawableEdges(edges, nodeIds, new Map()).map((edge) => edge.id)).toEqual(['e3'])
  })
})
