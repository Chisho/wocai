import { Handle, Position, type NodeProps } from 'reactflow'

import type { NodeType, NodeView } from '../../api/types'
import { selectScriptRuns, useAppStore } from '../../store/appStore'
import { useShellStore } from '../../store/shellStore'
import { useWindowStore } from '../../store/windowStore'
import { scriptAgent } from '../../windows/paths'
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
  const openRunScript = useShellStore((s) => s.openRunScript)
  const scriptRuns = useAppStore(selectScriptRuns)
  // A script of an agent can run on its own in mode off (Phase 8C); a
  // missing one cannot. In sandbox mode no script run exists (SPEC §4).
  const agent = scriptRuns && node.type === 'script' && !missing ? scriptAgent(node.path) : null
  // A run starts the file on disk: while a window holds unsaved text of
  // it, that text would not run.
  const dirty = useWindowStore((s) => s.windows[node.path]?.dirty ?? false)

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
      {agent && (
        <button
          type="button"
          // `nodrag`: a press on the button is not the start of a node drag.
          className="wocai-node-run-script nodrag"
          disabled={dirty}
          title={dirty ? 'Save the file first' : `Run ${node.path} as a script run of agent ${agent}`}
          onClick={(event) => {
            event.stopPropagation()
            openRunScript({ agent, path: node.path })
          }}
        >
          Run
        </button>
      )}
      {CAN_SOURCE[node.type] && <Handle type="source" position={Position.Right} />}
    </div>
  )
}
