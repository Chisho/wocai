import { parseOutputId } from './outputs'

/**
 * A fixed, always-rendered (invisible) `source` handle every agent card
 * carries in addition to its per-row ones (`ObjectNode.tsx`). Nothing ever
 * draws a *new* edge from it — `onConnect`/`isValidConnection` resolve a
 * dragged handle back to a domain `NodeView` first, and no `NodeView` ever
 * has this id, so `edgeTypeFor` never sees it. Its only job is to give a
 * BROKEN chain edge (SPEC §12, D2: an Output whose template entry was
 * removed) a real handle to anchor on when the row that used to render its
 * own handle no longer exists — React Flow refuses to render an edge whose
 * `sourceHandle`/`targetHandle` names no rendered `Handle` at all.
 */
export const BROKEN_EDGE_HANDLE = '__broken__'

export interface EdgeAnchor {
  nodeId: string
  handleId?: string
}

/**
 * Where one edge endpoint id actually anchors in the rendered graph, or
 * `null` if nothing of it is left to draw on at all.
 *
 * 1. The id names a rendered top-level node (input/agent/script) — its own
 *    default handle, no id needed.
 * 2. The id names a live row — a stage or an Output that still has a
 *    `NodeView` (`rowOwner` maps it, `Canvas.tsx`) — its owning agent's
 *    handle for that row, the id the row itself renders.
 * 3. Neither, but the id still parses as a derived Output id
 *    (`out:<agent node id>:<name>`) whose agent node still exists: the
 *    entry left the template, but the agent that used to declare it did
 *    not — anchor on that agent's `BROKEN_EDGE_HANDLE` (D2/SPEC §12: shown
 *    broken, never repaired, still selectable and deletable).
 *
 * Case 3 is the only one a caller can't get from `rowOwner`/`nodeIds`
 * alone, which is why this exists as its own function rather than being
 * folded into `Canvas.tsx`'s edge mapping.
 */
export function resolveEdgeAnchor(
  id: string,
  nodeIds: ReadonlySet<string>,
  rowOwner: ReadonlyMap<string, string>,
): EdgeAnchor | null {
  if (nodeIds.has(id)) return { nodeId: id }
  const owner = rowOwner.get(id)
  if (owner) return { nodeId: owner, handleId: id }
  const parsed = parseOutputId(id)
  if (parsed && nodeIds.has(parsed.agent)) return { nodeId: parsed.agent, handleId: BROKEN_EDGE_HANDLE }
  return null
}

export interface ResolvedEdgeEndpoints {
  source: EdgeAnchor
  target: EdgeAnchor
}

/**
 * Both ends of one edge, with the last resort SPEC §12 asks for: if an
 * endpoint has nothing left of its own to anchor on (its agent is gone too,
 * not just its Output entry), it anchors on whatever the OTHER endpoint
 * resolved to instead, using `BROKEN_EDGE_HANDLE` on the source side so
 * React Flow still finds a `source`-typed handle there — a self-loop-shaped
 * stub is still visible and still deletable, which is the point; it never
 * silently vanishes. Returns `null` only when both endpoints are gone,
 * which leaves nothing anywhere to draw on.
 */
export function resolveEdgeEndpoints(
  edge: { source: string; target: string },
  nodeIds: ReadonlySet<string>,
  rowOwner: ReadonlyMap<string, string>,
): ResolvedEdgeEndpoints | null {
  const source = resolveEdgeAnchor(edge.source, nodeIds, rowOwner)
  const target = resolveEdgeAnchor(edge.target, nodeIds, rowOwner)
  if (!source && !target) return null
  return {
    source: source ?? { nodeId: target!.nodeId, handleId: BROKEN_EDGE_HANDLE },
    target: target ?? { nodeId: source!.nodeId },
  }
}

/**
 * The edges `resolveEdgeEndpoints` finds nothing to draw on (BUG-030): both
 * ends gone, agents included — possible only through a hand edit of
 * `canvas.json` or `agent.json`. React Flow cannot show them, so the canvas
 * lists them in a banner instead (`UndrawableEdges.tsx`), where each can
 * still be seen and deleted: the canvas never hides a broken edge.
 */
export function undrawableEdges<E extends { source: string; target: string }>(
  edges: readonly E[],
  nodeIds: ReadonlySet<string>,
  rowOwner: ReadonlyMap<string, string>,
): E[] {
  return edges.filter((edge) => resolveEdgeEndpoints(edge, nodeIds, rowOwner) === null)
}
