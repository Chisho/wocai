import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from 'react'
import ReactFlow, {
  Background,
  BackgroundVariant,
  Controls,
  ReactFlowProvider,
  getNodesBounds,
  useNodesInitialized,
  useReactFlow,
  useStoreApi,
  type Connection,
  type Edge as RFEdge,
  type Node as RFNode,
  type NodeTypes,
} from 'reactflow'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { MutationResponse, NodeType, NodeView } from '../api/types'
import { currentTextSize } from '../design/appearance'
import { scopeOf } from '../files/fileScopes'
import { checkImportCaps, collectDroppedFiles, FILE_DRAG_TYPE, renamedMessage } from '../files/transfer'
import { primaryFilePath } from '../inspector/displayPath'
import { useCanvasStore } from '../store/canvasStore'
import { liveAgentKey, useRunStore } from '../store/runStore'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'
import { MinimizedFilesTray } from '../windows/MinimizedFilesTray'
import { useOpenWindow } from '../windows/useOpenWindow'
import { resolveEdgeEndpoints, undrawableEdges } from './edgeAnchors'
import { edgeTypeFor } from './edgeRules'
import { FIT_VIEW_OPTIONS, openMinZoom, openingViewport, shouldFitView } from './fitOnOpen'
import { AgentNode, type AgentNodeData } from './nodes/AgentNode'
import { ObjectNode, type ObjectNodeData } from './nodes/ObjectNode'
import { outputsOf } from './outputs'
import { CHILD_OFFSET } from './paletteItems'
import { PaletteCapsule } from './PaletteCapsule'
import { samePosition } from './positions'
import { stagesOf } from './stages'
import { UndrawableEdges } from './UndrawableEdges'

const NODE_TYPES: NodeTypes = { object: ObjectNode, agent: AgentNode }

// React Flow's error 002 ("a new nodeTypes or edgeTypes object") is a false
// alarm during the mount: `NODE_TYPES` is a module constant, and in
// development StrictMode runs React Flow's `useMemo` twice on mount, so it
// compares the type keys with themselves. After the mount, 002 is a real
// alarm and shows. Every other message goes to the console in development
// only, in React Flow's own format, as its default handler does.
function flowErrorGate() {
  let mounted = false
  return {
    setMounted(value: boolean) {
      mounted = value
    },
    onError(code: string, message: string) {
      if (code === '002' && !mounted) return
      if (import.meta.env.DEV) console.warn(`[React Flow]: ${message} Help: https://reactflow.dev/error#${code}`)
    },
  }
}

// The two shapes a rendered top-level node's `data` ever takes (D1): an
// agent's compound card carries its stages and docked Outputs, an
// input/script card carries only itself. Both share `.node`, which is all
// the two generic call sites below (a node-delete confirmation, the drop
// target hit test) ever read.
type CanvasNodeData = ObjectNodeData | AgentNodeData

/**
 * Resolves a React Flow connection endpoint back to its domain NodeView.
 * Stage and Output rows aren't top-level React Flow nodes (see stages.ts /
 * outputs.ts) — an `attach` edge's endpoint on a stage, or a `chain` edge's
 * endpoint on an Output, shows up as a handle id on the owning agent node, so
 * the handle id is checked first.
 */
function resolveNode(nodes: NodeView[], id: string | null, handleId?: string | null): NodeView | undefined {
  if (!id) return undefined
  if (handleId) {
    const viaHandle = nodes.find((node) => node.id === handleId)
    if (viaHandle) return viaHandle
  }
  return nodes.find((node) => node.id === id)
}

function CanvasInner({ projectId }: { projectId: string }) {
  const nodes = useCanvasStore((s) => s.nodes)
  const edges = useCanvasStore((s) => s.edges)
  const dragPositions = useCanvasStore((s) => s.dragPositions)
  const setDragPosition = useCanvasStore((s) => s.setDragPosition)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const select = useCanvasStore((s) => s.select)
  const openWindow = useOpenWindow()
  const pushToast = useToastStore((s) => s.push)
  const rf = useReactFlow()
  // The handler is set before <ReactFlow> first renders: the false alarm comes
  // from that render, ahead of any effect and of React Flow's own `onError`
  // prop, which is applied in an effect. It drops 002 until the mount effect
  // has run. StrictMode's simulated unmount puts React Flow's default handler
  // back in development; the effect sets ours again.
  const flowStore = useStoreApi()
  const [gate] = useState(() => {
    const gate = flowErrorGate()
    flowStore.setState({ onError: gate.onError })
    return gate
  })
  useEffect(() => {
    flowStore.setState({ onError: gate.onError })
    gate.setMounted(true)
    return () => gate.setMounted(false)
  }, [flowStore, gate])
  // Which agents run right now, as one string (see `liveAgentKey`): edges
  // into them animate (D13). A string keeps every other run.changed frame
  // from re-rendering the canvas.
  const liveAgents = useRunStore((s) => liveAgentKey(s.runs))

  // "Show on canvas" from the Files panel: select the node and bring its
  // top-level node into view. The request is cleared when it is used: a
  // second request for the same node moves the view again, and a canvas
  // that mounts later does not.
  const reveal = useCanvasStore((s) => s.reveal)
  const clearReveal = useCanvasStore((s) => s.clearReveal)
  useEffect(() => {
    if (!reveal) return
    rf.fitView({ nodes: [{ id: reveal }], duration: 200, maxZoom: 1.2, padding: 0.4 })
    clearReveal()
  }, [reveal, rf, clearReveal])

  const flowNodes = useMemo<RFNode<CanvasNodeData>[]>(
    () =>
      nodes
        // Stage and Output rows render inside their owning agent node, never
        // as separate React Flow nodes (D1/D2).
        .filter((node) => node.type !== 'stage' && node.type !== 'output')
        .map((node) => {
          const position = dragPositions[node.id] ?? node.position ?? { x: 0, y: 0 }
          if (node.type === 'agent') {
            return {
              id: node.id,
              type: 'agent',
              position,
              data: { node, stages: stagesOf(nodes, node.id), outputs: outputsOf(nodes, node.id) },
            }
          }
          return { id: node.id, type: 'object', position, data: { node } }
        }),
    [nodes, dragPositions],
  )

  // Maps a stage's or an Output's node id to its owning agent's node id, so
  // an `attach` edge (Script -> Stage) or a `chain` edge (Output -> Agent)
  // draws onto the agent node's rendered handle for that row instead of a
  // node that doesn't exist in the flow's node array.
  const rowOwner = useMemo(() => {
    const map = new Map<string, string>()
    for (const node of nodes) {
      if ((node.type === 'stage' || node.type === 'output') && node.parent) map.set(node.id, node.parent)
    }
    return map
  }, [nodes])

  // The ids React Flow actually renders a node for (input/agent/script) —
  // `resolveEdgeAnchor` needs this to tell "a real node" apart from "a row"
  // and from "neither" (a broken chain edge, SPEC §12/D2).
  const nodeIds = useMemo(
    () => new Set(nodes.filter((node) => node.type !== 'stage' && node.type !== 'output').map((node) => node.id)),
    [nodes],
  )

  const flowEdges = useMemo<RFEdge[]>(() => {
    const live = new Set(liveAgents ? liveAgents.split('\n') : [])
    const liveNodeIds = new Set(nodes.filter((node) => node.type === 'agent' && live.has(node.path)).map((node) => node.id))
    return edges
      .map((edge): RFEdge | null => {
        const endpoints = resolveEdgeEndpoints(edge, nodeIds, rowOwner)
        // Both endpoints gone entirely (not just their rows — their agents
        // too): there is nowhere left on the canvas to draw this edge. It is
        // listed in the `UndrawableEdges` banner instead (BUG-030).
        if (!endpoints) return null
        const broken = edge.status === 'missing'
        return {
          id: edge.id,
          source: endpoints.source.nodeId,
          sourceHandle: endpoints.source.handleId,
          target: endpoints.target.nodeId,
          targetHandle: endpoints.target.handleId,
          label: edge.type,
          // Coloured by type (D13). A chain edge whose Output left the
          // template renders visibly broken, and stays deletable rather
          // than repaired (SPEC §12, D2) — never animated, so it reads as
          // broken even into a running agent.
          className: `wocai-edge wocai-edge-${edge.type}${broken ? ' wocai-edge-broken' : ''}`,
          animated: !broken && liveNodeIds.has(endpoints.target.nodeId),
        }
      })
      .filter((edge): edge is RFEdge => edge !== null)
  }, [edges, nodes, nodeIds, rowOwner, liveAgents])

  const lostEdges = useMemo(() => undrawableEdges(edges, nodeIds, rowOwner), [edges, nodeIds, rowOwner])

  // Fit the nodes into the visible panel once per opened project, after
  // dockview has given the panel its real size (TASK-059 fix round 1), at a
  // zoom that keeps node text readable (`openingViewport`). The shell
  // unmounts whenever the user goes back to the picker, so a ref here is
  // "once per opened project".
  const paneRef = useRef<HTMLElement | null>(null)
  const fitted = useRef(false)
  const [paneSize, setPaneSize] = useState({ width: 0, height: 0 })
  const nodesMeasured = useNodesInitialized()
  const paletteMode = useShellStore((s) => s.paletteMode)
  const setCanvasCenter = useShellStore((s) => s.setCanvasCenter)

  // Where Enter in the Palette adds an object (R21): the pane's center, in
  // flow coordinates at the moment it is asked.
  useEffect(() => {
    setCanvasCenter(() => {
      const box = paneRef.current?.getBoundingClientRect()
      if (!box) return { x: 0, y: 0 }
      return rf.screenToFlowPosition({ x: box.left + box.width / 2, y: box.top + box.height / 2 })
    })
    return () => setCanvasCenter(null)
  }, [rf, setCanvasCenter])

  useEffect(() => {
    const pane = paneRef.current
    if (!pane) return
    const observer = new ResizeObserver((entries) => {
      const box = entries[0]?.contentRect
      if (box) setPaneSize({ width: box.width, height: box.height })
    })
    observer.observe(pane)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const state = { fitted: fitted.current, ...paneSize, nodeCount: flowNodes.length, nodesMeasured }
    if (!shouldFitView(state)) return
    fitted.current = true
    rf.setViewport(openingViewport(getNodesBounds(rf.getNodes()), paneSize, openMinZoom(currentTextSize())))
  }, [paneSize, flowNodes.length, nodesMeasured, rf])

  const submit = useCallback(
    (promise: Promise<MutationResponse>) => {
      promise
        .then((res) => replaceFromServer(res.project))
        .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
    },
    [replaceFromServer, pushToast],
  )

  const onNodeDrag = useCallback(
    (_event: unknown, node: RFNode) => setDragPosition(node.id, node.position),
    [setDragPosition],
  )

  const onNodeDragStop = useCallback(
    (_event: unknown, node: RFNode) => {
      const current = nodes.find((n) => n.id === node.id)
      if (samePosition(current?.position ?? null, node.position)) {
        // React Flow fires this on a plain click too (a click is a
        // zero-distance drag) — an unguarded PATCH here would rewrite
        // canvas.json byte-for-byte, broadcast a WebSocket event to every
        // subscriber, and, once Phase 4's history log lands, record a
        // phantom undo entry for a mere selection. Skip the no-op call.
        //
        // onNodeDrag (fired first) may already have set a local
        // dragPositions entry equal to this same, unchanged position.
        // Deliberately NOT force-pruning it here (e.g. by replaying the
        // current view through replaceFromServer): that would give
        // dragPositions a new object reference, which recomputes
        // flowNodes and feeds ReactFlow a new `nodes` array — and
        // ReactFlow's controlled-mode resync then wipes its own
        // internally tracked `node.selected` flag, because our node
        // objects never carry a `selected` field. Verified live: doing
        // that turns click-then-Backspace-delete into a no-op, since the
        // selection is gone again before the key press lands. The stale
        // entry is harmless left alone — it holds exactly the value
        // `node.position` already has, so `dragPositions[id] ??
        // node.position` in flowNodes renders identically whether or not
        // it lingers — and it gets pruned for free the next time this
        // project receives any real update (another mutation, or a
        // reconnect resync), both of which already run
        // pruneDragPositions as part of replaceFromServer.
        return
      }
      submit(api.patchNode(projectId, node.id, { position: node.position }))
    },
    [nodes, projectId, submit],
  )

  // SPEC §4: "click to select/inspect" — the inspector panel is a pure
  // projection of `selectedNodeId`; this is the only place that sets it.
  const onNodeClick = useCallback((_event: unknown, node: RFNode) => select(node.id), [select])
  const onPaneClick = useCallback(() => select(null), [select])

  // SPEC §4/D8: a double-click opens the node's own file in a floating
  // window. Only input/agent/script ever reach this (Canvas.tsx keeps stage
  // and Output rows off the top-level flow entirely, D1/D2) — `AgentNode.tsx`
  // wires the same open for its stage rows, docked Outputs and stage outputs,
  // which double-click here can never reach.
  const onNodeDoubleClick = useCallback(
    (_event: unknown, node: RFNode<CanvasNodeData>) => {
      const path = primaryFilePath(node.data.node)
      if (path) openWindow(path)
    },
    [openWindow],
  )

  const onConnect = useCallback(
    (params: Connection) => {
      const source = resolveNode(nodes, params.source, params.sourceHandle)
      const target = resolveNode(nodes, params.target, params.targetHandle)
      if (!source || !target) return
      const type = edgeTypeFor(source.type, target.type)
      if (!type) return
      submit(api.connect(projectId, source.id, target.id, type))
    },
    [nodes, projectId, submit],
  )

  // A convenience only — illegal wires cannot even be drawn, but the server
  // validates every edge regardless (SPEC §12).
  const isValidConnection = useCallback(
    (params: Connection) => {
      const source = resolveNode(nodes, params.source, params.sourceHandle)
      const target = resolveNode(nodes, params.target, params.targetHandle)
      if (!source || !target) return false
      return edgeTypeFor(source.type, target.type) !== null
    },
    [nodes],
  )

  const onEdgesDelete = useCallback(
    (deleted: RFEdge[]) => {
      if (deleted.length === 0) return
      const noun = deleted.length === 1 ? 'this connection' : `these ${deleted.length} connections`
      if (!window.confirm(`Remove ${noun}?`)) return
      Promise.all(deleted.map((edge) => api.disconnect(projectId, edge.id)))
        .then((responses) => {
          const last = responses.at(-1)
          if (last) replaceFromServer(last.project)
        })
        .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
    },
    [projectId, replaceFromServer, pushToast],
  )

  const onNodesDelete = useCallback(
    (deleted: RFNode<CanvasNodeData>[]) => {
      if (deleted.length === 0) return

      // Stage and Output rows are never top-level React Flow nodes (D1/D2),
      // so `deleted` here only ever holds input/agent/script nodes — no
      // workflow node exists to strand an agent by removing it on its own.
      const names = deleted.map((node) => `"${node.data.node.label}"`).join(', ')
      // A confirmation for a node that owns children must say what goes with
      // it — deleting an Agent takes every stage and docked Output with it.
      const alsoGoes = deleted.some((node) => node.data.node.type === 'agent')
        ? ' This takes every stage and Output with it.'
        : ''
      // Removing a node from the canvas is non-destructive by default — the
      // backing file stays on disk (it's the store's own default: RemoveNode's
      // delete_backing defaults to false). Deleting the file too is a second,
      // explicit opt-in, never bundled into the first confirmation.
      if (!window.confirm(`Remove ${names} from the canvas?${alsoGoes} The file(s) stay on disk.`)) return
      const alsoDeleteFiles = window.confirm(
        `Also permanently delete the backing file(s) for ${names}? This cannot be undone.`,
      )
      Promise.all(deleted.map((node) => api.removeNode(projectId, node.id, alsoDeleteFiles)))
        .then((responses) => {
          const last = responses.at(-1)
          if (last) replaceFromServer(last.project)
        })
        .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
    },
    [projectId, replaceFromServer, pushToast],
  )

  const onDragOver = useCallback((event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    event.dataTransfer.dropEffect = 'copy'
  }, [])

  const onDrop = useCallback(
    (event: DragEvent<HTMLDivElement>) => {
      event.preventDefault()
      const position = rf.screenToFlowPosition({ x: event.clientX, y: event.clientY })

      // Files or folders from the desktop: they go into files/, and each
      // file gets an Input node (SPEC §4, R9). `collectDroppedFiles` reads
      // the drop before it waits, as the browser empties it after this event.
      if (event.dataTransfer.files.length > 0) {
        collectDroppedFiles(event.dataTransfer)
          .then((uploads) => {
            const refusal = checkImportCaps(uploads)
            if (refusal) {
              pushToast({ kind: 'error', message: refusal })
              return
            }
            return api.importFiles(projectId, uploads, { place: position }).then((res) => {
              replaceFromServer(res.project)
              const renamed = renamedMessage(res.renamed)
              if (renamed) pushToast({ kind: 'info', message: renamed })
            })
          })
          .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
        return
      }

      // A file from the Files panel: a file under files/ gets an Input node.
      const filePath = event.dataTransfer.getData(FILE_DRAG_TYPE)
      if (filePath) {
        if (scopeOf(filePath) !== 'inputs') {
          pushToast({ kind: 'error', message: 'Only a file under files/ can become an Input node.' })
          return
        }
        submit(api.placeFile(projectId, filePath, position))
        return
      }

      const kind = event.dataTransfer.getData('application/wocai-object') as NodeType | ''
      if (!kind) return
      const hit = rf.getIntersectingNodes({ x: position.x, y: position.y, width: 1, height: 1 }, true)[0] as
        | RFNode<CanvasNodeData>
        | undefined
      const target = hit?.data.node

      if (kind === 'agent') {
        const name = window.prompt('Agent name:')
        if (!name) return
        submit(api.createAgent(projectId, name, position))
        return
      }

      if (kind === 'stage') {
        // A stage is a row of its agent's own node now (D1) — dropped onto
        // the agent card itself, not a separate workflow node.
        if (!target || target.type !== 'agent') {
          pushToast({ kind: 'error', message: 'Drop a Stage onto an Agent node.' })
          return
        }
        const name = window.prompt('Stage name:')
        if (!name) return
        submit(api.createStage(projectId, target.path.split('/')[1], name))
        return
      }

      if (kind === 'script') {
        if (!hit || !target || target.type !== 'agent') {
          pushToast({ kind: 'error', message: 'Drop a Script onto an Agent node.' })
          return
        }
        const name = window.prompt('Script name:')
        if (!name) return
        const at = { x: hit.position.x + CHILD_OFFSET.x, y: hit.position.y + CHILD_OFFSET.y }
        // A script dropped on an Agent is a workspace script — the one place
        // outside a stage an agent can run it from (BUG-008).
        submit(api.createScript(projectId, `${target.path}/workspace`, name, at))
        return
      }

      // 'input' has no standalone creation call in v1 — the palette marks it
      // non-draggable, so this branch is unreachable via the palette itself;
      // kept as a safe no-op rather than assuming so. An Output is never
      // created from the canvas at all (D2): its only source is the output
      // template, edited through the agent's settings.
    },
    [rf, projectId, submit, pushToast, replaceFromServer],
  )

  return (
    // `tabIndex={-1}`: focusable by script only — where focus lands when the
    // last file window closes (`FileWindow.tsx`), never a Tab stop.
    <main ref={paneRef} className="canvas" data-testid="canvas" tabIndex={-1} onDrop={onDrop} onDragOver={onDragOver}>
      <ReactFlow
        nodes={flowNodes}
        edges={flowEdges}
        nodeTypes={NODE_TYPES}
        onNodeDrag={onNodeDrag}
        onNodeDragStop={onNodeDragStop}
        onNodeClick={onNodeClick}
        onNodeDoubleClick={onNodeDoubleClick}
        onPaneClick={onPaneClick}
        onConnect={onConnect}
        isValidConnection={isValidConnection}
        onNodesDelete={onNodesDelete}
        onEdgesDelete={onEdgesDelete}
        deleteKeyCode={['Backspace', 'Delete']}
      >
        {/* Colours come from app.css (`.react-flow__background`), not props. */}
        <Background variant={BackgroundVariant.Dots} gap={22} size={1.6} />
        <Controls fitViewOptions={FIT_VIEW_OPTIONS} />
      </ReactFlow>
      {/* The top-left corner is the collapsed Palette's (Palette.md). */}
      {paletteMode === 'collapsed' && <PaletteCapsule projectId={projectId} />}
      {/* A plain child of this panel (not a portal): it moves and resizes with
          the canvas panel, docked to its bottom-left corner, right of the zoom
          controls (D8). */}
      <MinimizedFilesTray />
      <UndrawableEdges projectId={projectId} edges={lostEdges} />
    </main>
  )
}

export function Canvas({ projectId }: { projectId: string }) {
  return (
    <ReactFlowProvider>
      <CanvasInner projectId={projectId} />
    </ReactFlowProvider>
  )
}
