import { useEffect, useRef, useState, type DragEvent } from 'react'
import { Handle, Position, type NodeProps } from 'reactflow'

import { api } from '../../api/client'
import { errorMessage } from '../../api/errorMessage'
import type { MutationResponse, NodeView } from '../../api/types'
import { fileChangeSeq, useCanvasStore } from '../../store/canvasStore'
import { latestRun, stageSummary, useRunStore } from '../../store/runStore'
import { useToastStore } from '../../store/toastStore'
import { OpenInVsCode } from '../../vscode/OpenInVsCode'
import { BROKEN_EDGE_HANDLE } from '../edgeAnchors'
import { nameInRun, templateFromOutputNodes } from '../outputs'
import { stageFolder, stageNumber, stageOutputsOf } from '../stages'
import { useOpenWindow } from '../../windows/useOpenWindow'
import { MissingBadge } from './MissingBadge'
import type { ObjectNodeData } from './ObjectNode'

/**
 * The compound agent node (D1, SPEC §2): one React Flow node per agent, whose
 * ordered stage rows and docked Output rows render here rather than as nodes
 * of their own. `stages` is folder order (`stagesOf`); `outputs` is template
 * order (`outputsOf`) — both derived by Canvas.tsx on every render, never
 * cached on this component.
 */
export interface AgentNodeData extends ObjectNodeData {
  stages: NodeView[]
  outputs: NodeView[]
}

/**
 * The run id a resolved Output currently shows, parsed from `resolved_path`
 * (`agents/<agent>/runs/<run-id>/<file>`, D2/D3) — never from `path`, which
 * for an Output names the `agent.json` that declares it, not a run file.
 */
function runOf(resolvedPath: string | null): string | null {
  if (!resolvedPath) return null
  const parts = resolvedPath.split('/')
  return parts.length === 5 && parts[2] === 'runs' ? parts[3] : null
}

/**
 * One docked Output row (D2/D4): its status, its pin, and which run it
 * currently shows. A click selects it for the inspector's `OutputPin` — the
 * same way clicking any top-level node selects it — `stopPropagation` keeps
 * that click from also selecting the agent card the row lives inside (React
 * Flow's own `onNodeClick` is bound to that outer card). A double-click opens
 * its resolved run file in a file window (D8); a placeholder has none yet.
 */
function OutputRow({ output }: { output: NodeView }) {
  const select = useCanvasStore((s) => s.select)
  const openWindow = useOpenWindow()
  const missing = output.status === 'missing'
  const placeholder = output.status === 'placeholder'
  const runId = runOf(output.resolved_path)

  return (
    <div
      data-testid={`node-${output.id}`}
      data-node-type="output"
      className={`wf-stage-row nodrag${missing ? ' wocai-node-missing' : ''}${placeholder ? ' wocai-node-placeholder' : ''}`}
      title={output.description || undefined}
      onClick={(event) => {
        event.stopPropagation()
        select(output.id)
      }}
      onDoubleClick={(event) => {
        event.stopPropagation()
        if (output.resolved_path) openWindow(output.resolved_path)
      }}
    >
      <Handle type="source" position={Position.Right} id={output.id} className="wf-stage-handle" />
      <span className="wf-stage-name">{output.label}</span>
      {missing && <MissingBadge />}
      {placeholder && <span className="wocai-node-hint">not produced yet</span>}
      {runId && (
        // SPEC §2: which run this Output currently shows, and whether that is
        // a pin (📌) or just the latest successful run (the default).
        <span
          className="wocai-node-hint"
          title={output.pin ? `pinned to run ${output.pin}` : 'latest successful run'}
        >
          {output.pin ? '📌 ' : ''}run {runId}
        </span>
      )}
    </div>
  )
}

/**
 * What one stage declared through `finish_stage` in the agent's latest run
 * (D4): each is openable (the same read-only file pane every other run link
 * uses, SPEC §4) and promotable to the output template with one click, unless
 * it is there already.
 */
function StageOutputRow({
  path,
  templateNames,
  blocked,
  onPromote,
}: {
  path: string
  templateNames: ReadonlySet<string>
  /** Why no promote may be sent now — a promote still in flight, or an
   *  `agent.json` the server cannot read — or null when one may. */
  blocked: string | null
  onPromote: (path: string) => void
}) {
  const openWindow = useOpenWindow()
  const name = nameInRun(path)
  const alreadyTemplated = name !== null && templateNames.has(name.toLowerCase())

  return (
    <li className="wf-stage-output">
      <button
        type="button"
        className="link wf-stage-output-name"
        title={path}
        onClick={(event) => {
          event.stopPropagation()
          openWindow(path)
        }}
      >
        {name ?? path}
      </button>
      {name && (
        <button
          type="button"
          className="wf-stage-output-promote"
          disabled={alreadyTemplated || blocked !== null}
          title={alreadyTemplated ? 'Already in the output template' : (blocked ?? 'Add to the output template')}
          onClick={(event) => {
            event.stopPropagation()
            onPromote(path)
          }}
        >
          {alreadyTemplated ? 'in template' : '+ template'}
        </button>
      )}
    </li>
  )
}

// Kept in lockstep with the marker Palette.tsx's onDragStart writes.
const SCRIPT_DRAG_MARKER = 'application/wocai-object-kind:script'

/**
 * An agent's stage rows: reorder, insert, remove, the drop target for a
 * Script dragged onto one stage specifically (BUG-003), each stage's own
 * declared outputs from the latest run (D4), and click-to-select (SPEC §4) —
 * a stage row is never a top-level React Flow node, so this is what makes a
 * stage's `rules.md` reachable from the inspector at all.
 */
function AgentStages({
  agent,
  stages,
  outputs,
}: {
  agent: NodeView
  stages: NodeView[]
  outputs: NodeView[]
}) {
  const projectId = useCanvasStore((s) => s.projectId)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const select = useCanvasStore((s) => s.select)
  const openWindow = useOpenWindow()
  const pushToast = useToastStore((s) => s.push)
  const run = useRunStore((s) => latestRun(s.runs, agent.path))
  const [dragOverStageId, setDragOverStageId] = useState<string | null>(null)
  // One promote at a time: each sends the whole template, so a second one
  // sent before the first's answer would drop the first's entry. The ref
  // refuses a double click before the disabled state has rendered.
  const [promoting, setPromoting] = useState(false)
  const promotingRef = useRef(false)

  if (!projectId) return null
  const slug = agent.path.split('/')[1]
  const runningFolder = run?.stages.find((s) => s.status === 'running')?.folder ?? null
  const templateNames = new Set(outputs.map((output) => output.label.toLowerCase()))

  const submit = (promise: Promise<MutationResponse>) => {
    promise
      .then((res) => replaceFromServer(res.project))
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  const promote = (path: string) => {
    const name = nameInRun(path)
    if (!name || promotingRef.current || agent.template_error) return
    promotingRef.current = true
    setPromoting(true)
    api
      .updateAgentSettings(projectId, slug, {
        outputs: [...templateFromOutputNodes(outputs), { name, description: '', pin: null }],
      })
      .then((res) => replaceFromServer(res.project))
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
      .finally(() => {
        promotingRef.current = false
        setPromoting(false)
      })
  }
  const promoteBlocked = agent.template_error
    ? 'Fix agent.json first: the output template cannot be read'
    : promoting
      ? 'Adding to the output template…'
      : null

  // Stage rows aren't React Flow nodes of their own — a Script dropped here
  // goes straight into that stage's own `scripts/` folder rather than
  // `agents/<agent>/`. `dataTransfer.getData` is unreadable during
  // `dragover`, so `.types` (via the kind-specific marker Palette.tsx also
  // writes) is the only way to tell a Script apart from another drag before
  // the drop actually lands.
  const onStageDragOver = (event: DragEvent<HTMLDivElement>, stageId: string) => {
    if (!event.dataTransfer.types.includes(SCRIPT_DRAG_MARKER)) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'copy'
    setDragOverStageId(stageId)
  }

  const onStageDragLeave = (stageId: string) => {
    setDragOverStageId((current) => (current === stageId ? null : current))
  }

  const onStageDrop = (event: DragEvent<HTMLDivElement>, stage: NodeView, index: number) => {
    // Stop this drop from also reaching Canvas.tsx's pane-level onDrop —
    // without it, the same drop would additionally be interpreted there (and,
    // since it never hits the intersecting-node check, rejected with "Drop a
    // Script onto an Agent node.").
    event.stopPropagation()
    setDragOverStageId(null)
    const kind = event.dataTransfer.getData('application/wocai-object')
    if (kind !== 'script') return
    event.preventDefault()
    const name = window.prompt('Script name:')
    if (!name) return
    const base = agent.position ?? { x: 0, y: 0 }
    const at = { x: base.x + 200, y: base.y + 60 + index * 40 }
    submit(api.createScript(projectId, `${stage.path}/scripts`, name, at))
  }

  const move = (from: number, to: number) => {
    const order = stages.map((stage) => stage.label)
    ;[order[from], order[to]] = [order[to], order[from]]
    submit(api.reorderStages(projectId, slug, order))
  }

  const insertAfter = (afterStage: NodeView) => {
    const name = window.prompt('New stage name:')
    if (!name) return
    submit(api.createStage(projectId, slug, name, stageNumber(afterStage)))
  }

  const removeStage = (folder: string) => {
    if (!window.confirm(`Delete stage "${folder}"? This cannot be undone.`)) return
    submit(api.deleteStage(projectId, slug, folder))
  }

  return (
    <ol className="wf-stages">
      {stages.length === 0 && <li className="wf-empty">no stages yet</li>}
      {stages.map((stage, index) => {
        const missing = stage.status === 'missing'
        const running = runningFolder !== null && stageFolder(stage) === runningFolder
        const stageOutputs = stageOutputsOf(stage, run)
        return (
          <li key={stage.id} className="wf-stage-row-wrapper">
            <div
              data-testid={`node-${stage.id}`}
              data-node-type="stage"
              className={`wf-stage-row nodrag${dragOverStageId === stage.id ? ' wf-stage-row-dragover' : ''}${running ? ' wf-stage-row-running' : ''}${missing ? ' wocai-node-missing' : ''}`}
              onClick={(event) => {
                event.stopPropagation()
                select(stage.id)
              }}
              onDoubleClick={(event) => {
                event.stopPropagation()
                openWindow(`${stage.path}/rules.md`)
              }}
              onDragOver={(event) => onStageDragOver(event, stage.id)}
              onDragLeave={() => onStageDragLeave(stage.id)}
              onDrop={(event) => onStageDrop(event, stage, index)}
            >
              <Handle type="target" position={Position.Left} id={stage.id} className="wf-stage-handle" />
              <span className="wf-stage-name" title={stage.path}>
                {stage.label}
              </span>
              {running && <span className="wf-stage-state">running</span>}
              {missing && <MissingBadge />}
              {/* Secondary actions: revealed on hover, on keyboard focus and
                  on the selected node (D13/A7) — hidden by opacity only, so
                  every one of them stays in the Tab order. */}
              <span className="wf-row-actions">
                {/* D12: the stage's own folder, always enabled — stopPropagation
                    keeps a click inside it (including the ask-once host-path
                    dialog's own fields) from also selecting the stage row the
                    way every other embedded control here already does. */}
                <span onClick={(event) => event.stopPropagation()}>
                  <OpenInVsCode projectId={projectId} relpath={stage.path} label="VS Code" />
                </span>
                <button
                  type="button"
                  aria-label={`Move ${stage.label} up`}
                  disabled={index === 0}
                  onClick={(event) => {
                    event.stopPropagation()
                    move(index, index - 1)
                  }}
                >
                  ▲
                </button>
                <button
                  type="button"
                  aria-label={`Move ${stage.label} down`}
                  disabled={index === stages.length - 1}
                  onClick={(event) => {
                    event.stopPropagation()
                    move(index, index + 1)
                  }}
                >
                  ▼
                </button>
                <button
                  type="button"
                  aria-label={`Delete ${stage.label}`}
                  onClick={(event) => {
                    event.stopPropagation()
                    removeStage(stage.label)
                  }}
                >
                  ×
                </button>
              </span>
            </div>
            {stageOutputs.length > 0 && (
              <ul className="wf-stage-outputs">
                {stageOutputs.map((path) => (
                  <StageOutputRow
                    key={path}
                    path={path}
                    templateNames={templateNames}
                    blocked={promoteBlocked}
                    onPromote={promote}
                  />
                ))}
              </ul>
            )}
            {index < stages.length - 1 && (
              <button
                type="button"
                className="wf-insert nodrag"
                title="Insert a stage here"
                onClick={(event) => {
                  event.stopPropagation()
                  insertAfter(stage)
                }}
              >
                +
              </button>
            )}
          </li>
        )
      })}
    </ol>
  )
}

/**
 * The agent's configured model (`agent.json`'s `model`, SPEC §2) for the
 * header. Fetched at mount, independently of the inspector's own
 * `AgentSettings` (the same "each pane fetches its own slice" pattern
 * `OutputPin` already uses), and again whenever a `file.changed` names this
 * agent's `agent.json` (the watcher or the Assistant rewrote it). The
 * selector reads only that path's counter, so the frames a run sends for its
 * own files do not re-render every agent node.
 */
function useAgentModel(projectId: string | null, agentPath: string): string | null | undefined {
  const changeSeq = useCanvasStore(fileChangeSeq(`${agentPath}/agent.json`))
  const [model, setModel] = useState<string | null | undefined>(undefined)
  const slug = agentPath.split('/')[1]

  useEffect(() => {
    if (!projectId) return
    let cancelled = false
    api
      .getAgentSettings(projectId, slug)
      .then((settings) => {
        if (!cancelled) setModel(settings.model)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [projectId, slug, changeSeq])

  return model
}

export function AgentNode({ data }: NodeProps<AgentNodeData>) {
  const { node, stages, outputs } = data
  const projectId = useCanvasStore((s) => s.projectId)
  // The store says which absence it is (SPEC §2/§12): `missing` is a real
  // problem — the backing file was expected and is gone. An Output's own
  // `placeholder`/`missing` status renders on its row (OutputRow above), not
  // here.
  const missing = node.status === 'missing'
  const model = useAgentModel(projectId, node.path)

  // Selecting the RunView object itself, rather than anything derived from
  // it, is what keeps this node cheap: the reference changes only when this
  // agent's own run changed, so a `run.changed` frame for another agent —
  // and they arrive on every loop iteration — re-renders nothing here.
  const run = useRunStore((s) => latestRun(s.runs, node.path))
  const running = run !== undefined && (run.status === 'running' || run.status === 'pending')
  const failed = run !== undefined && run.status === 'failed'

  return (
    <div
      data-testid={`node-${node.id}`}
      data-node-type={node.type}
      className={`wocai-node wocai-node-agent wf-node${missing ? ' wocai-node-missing' : ''}${running ? ' wocai-node-running' : ''}${failed ? ' wocai-node-failed' : ''}`}
    >
      <Handle type="target" position={Position.Left} />
      <div className="wf-agent-header">
        <div className="wocai-node-badge">agent</div>
        <div className="wocai-node-label" title={node.path}>
          {node.label}
        </div>
        <span className="wf-agent-model" title="the model configured for this agent">
          {model === undefined ? '' : model === null ? 'no model' : model}
        </span>
        <span className="wf-row-actions">
          <OpenInVsCode projectId={projectId ?? ''} relpath={node.path} label="VS Code" />
        </span>
      </div>
      {missing && <MissingBadge />}
      {run && running && (
        <div className="wocai-node-run" title={`run ${run.run_id}`}>
          {stageSummary(run)}
        </div>
      )}
      {run && failed && (
        // SPEC §5/§12: a failed run turns the node red *with the cause*. The
        // cause is the run's `reason` — the agent's fail_stage message, a
        // budget breach or an infrastructure error. It can be long, so the
        // card shows the headline and the full text is the hover title.
        <div className="wocai-node-flag" title={run.reason ?? 'no cause recorded'}>
          run failed
        </div>
      )}
      <AgentStages agent={node} stages={stages} outputs={outputs} />
      {node.template_error ? (
        // The agent's `agent.json` does not parse or validate, so the server
        // derived no Outputs from it (SPEC §12: the canvas never lies). Said
        // in words where the Outputs would be, never by colour alone; the
        // full reason is the hover title when it is too long for the card.
        <div className="wf-template-error" role="note" title={node.template_error}>
          <span className="wf-template-error-head">Outputs unavailable</span>
          <span className="wf-template-error-text">{node.template_error}</span>
        </div>
      ) : outputs.length > 0 && (
        <ol className="wf-stages">
          {outputs.map((output) => (
            <li key={output.id} className="wf-stage-row-wrapper">
              <OutputRow output={output} />
            </li>
          ))}
        </ol>
      )}
      {/* Invisible and always present (SPEC §12/D2): the one real anchor a
          broken chain edge — an Output whose template entry left, so no row
          of its own renders a handle any more — draws itself onto instead of
          vanishing. See edgeAnchors.ts for why React Flow needs this to
          exist at all. */}
      <Handle type="source" position={Position.Right} id={BROKEN_EDGE_HANDLE} className="wocai-broken-edge-handle" />
    </div>
  )
}
