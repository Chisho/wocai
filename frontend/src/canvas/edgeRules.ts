import type { EdgeType, NodeType } from '../api/types'

/**
 * Mirrors the server's LEGAL_EDGES (D6). Three edge types only: an Output is
 * docked to its agent (ownership, not an edge), so there is nothing an agent
 * itself ever sources. A `chain` edge's source is the Output's derived id
 * (`out:<agent node id>:<name>`), which carries the `output` node type like
 * any other Output endpoint. The server still validates — this is a hint.
 */
export const LEGAL_EDGES: Record<EdgeType, [NodeType, NodeType]> = {
  data_in: ['input', 'agent'],
  chain: ['output', 'agent'],
  attach: ['script', 'stage'],
}

export function edgeTypeFor(source: NodeType, target: NodeType): EdgeType | null {
  const found = Object.entries(LEGAL_EDGES).find(
    ([, [from, to]]) => from === source && to === target,
  )
  return found ? (found[0] as EdgeType) : null
}
