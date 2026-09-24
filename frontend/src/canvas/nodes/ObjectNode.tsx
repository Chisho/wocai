import { Handle, Position, type NodeProps } from 'reactflow'

import type { NodeType, NodeView } from '../../api/types'
import { MissingBadge } from './MissingBadge'

/**
 * The payload every Input and Script node carries (SPEC §4). An agent is a
 * compound node of its own (`AgentNode.tsx`, D1) — its stages and its docked
 * Outputs render there, never here; this component only ever receives an
 * `input` or a `script` node (Canvas.tsx sends every other type — stage,
 * output — to a row inside its owning agent, and an agent itself to
 * `AgentNode`).
 */
export interface ObjectNodeData {
  node: NodeView
}

// Which types can originate an edge (a source handle) and which can receive
// one (a target handle) — mirrors edgeRules.ts's LEGAL_EDGES (D6). Only
// input/script ever reach this component, but the table stays keyed by the
// full `NodeType` union rather than a narrower alias: it is a lookup table,
// not a claim about which types render here.
const CAN_SOURCE: Record<NodeType, boolean> = {
  input: true,
  agent: false,
  stage: false,
  script: true,
  output: true,
}

const CAN_TARGET: Record<NodeType, boolean> = {
  input: false,
  agent: true,
  stage: true,
  script: false,
  output: false,
}

export function ObjectNode({ data }: NodeProps<ObjectNodeData>) {
  const { node } = data
  // The store says which absence it is (SPEC §2/§12): `missing` is a real
  // problem — the backing file was expected and is gone.
  const missing = node.status === 'missing'

  return (
    <div
      data-testid={`node-${node.id}`}
      data-node-type={node.type}
      className={`wocai-node wocai-node-${node.type}${missing ? ' wocai-node-missing' : ''}`}
    >
      {CAN_TARGET[node.type] && <Handle type="target" position={Position.Left} />}
      <div className="wocai-node-badge">{node.type}</div>
      <div className="wocai-node-label" title={node.path}>
        {node.label}
      </div>
      {missing && <MissingBadge />}
      {CAN_SOURCE[node.type] && <Handle type="source" position={Position.Right} />}
    </div>
  )
}
