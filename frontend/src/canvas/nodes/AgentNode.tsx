import { Play } from 'lucide-react'
import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent } from 'react'
import { Handle, Position, useUpdateNodeInternals, type NodeProps } from 'reactflow'
import { useShallow } from 'zustand/react/shallow'

import { api } from '../../api/client'
import { errorMessage } from '../../api/errorMessage'
import type { MutationResponse, NodeView } from '../../api/types'
import { fileChangeSeq, useCanvasStore } from '../../store/canvasStore'
import { parseRunPath } from '../../runPath'
import { isLiveRun, runCall } from '../../runs/runActions'
import { latestRun, runsForAgent, stageSummary, useRunStore } from '../../store/runStore'
import { useToastStore } from '../../store/toastStore'
import { OpenInVsCode } from '../../vscode/OpenInVsCode'
import { BROKEN_EDGE_HANDLE } from '../edgeAnchors'
import { nameInRun } from '../outputs'
import { staleSentence } from '../stale'
import { movedOrder, stageOutputsOf, stageRows } from '../stages'
import { useOpenWindow } from '../../windows/useOpenWindow'
import { MissingBadge } from './MissingBadge'
import type { ObjectNodeData } from './ObjectNode'

/**
 * The compound agent node (D1, SPEC §2): one React Flow node per agent, whose
 * ordered stage rows and docked Output rows render here rather than as nodes
 * of their own. `stages` is folder order (`stagesOf`); `outputs` is template
 * order (`outputsOf`) — both derived by Canvas.tsx on every render, never
 * cached on this component. The stage folders with no node come with the
 * agent's own view (`stages_not_on_canvas`).
 */
export interface AgentNodeData extends ObjectNodeData {
  stages: NodeView[]
  outputs: NodeView[]
}

/**
 * One docked Output row (D2/D4): its status, which run it currently shows,
 * and the word "stale" when a later stage run made new results of a stage
 * before the one that made this file (Pass 8, SPEC §7). An Output is `ok`
 * or `placeholder`, never missing. A click selects it for the inspector,
 * the same way clicking any top-level node selects it; `stopPropagation`
 * keeps that click from also selecting the agent card the row lives
 * inside (React Flow's own `onNodeClick` is bound to that outer card). A
 * double-click opens its resolved run file in a file window (D8); a
 * placeholder has none yet.
 *
 * The keyboard path is the same: the row is a Tab stop, Enter selects and
 * opens (the double-click), Space selects only (the click). `nokey` tells
 * React Flow to ignore every key on the row, and the handled keys stop
 * here: Enter or Space must not also select the agent card, and Delete or
 * Backspace must not delete the agent. An Output comes from the output
 * template, so no key removes it from the canvas.
 */
function OutputRow({ output }: { output: NodeView }) {
  const select = useCanvasStore((s) => s.select)
  // A boolean: a selection change re-renders only the rows it touches.
  const selected = useCanvasStore((s) => s.selectedNodeId === output.id)
  const openWindow = useOpenWindow()
  const placeholder = output.status === 'placeholder'
  // From `resolved_path` (`agents/<agent>/runs/<run-id>/<name>`, D2/D3) —
  // never from `path`, which for an Output names the `agent.json` that
  // declares it.
  const runId = output.resolved_path ? (parseRunPath(output.resolved_path)?.runId ?? null) : null
  const name = [
    `Output ${output.label}`,
    placeholder ? 'not produced yet' : null,
    runId ? `run ${runId}` : null,
    output.stale ? 'stale' : null,
  ]
    .filter((part) => part !== null)
    .join(', ')

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault()
      event.stopPropagation()
      select(output.id)
      if (output.resolved_path) openWindow(output.resolved_path)
    } else if (event.key === ' ') {
      event.preventDefault()
      event.stopPropagation()
      select(output.id)
    } else if (event.key === 'Delete' || event.key === 'Backspace') {
      event.stopPropagation()
    }
  }

  return (
    <div
      data-testid={`node-${output.id}`}
      data-node-type="output"
      className={`wf-stage-row nodrag nokey${placeholder ? ' wocai-node-placeholder' : ''}`}
      role="button"
      tabIndex={0}
      aria-label={name}
      aria-current={selected ? 'true' : undefined}
      title={output.description || undefined}
      onClick={(event) => {
        event.stopPropagation()
        select(output.id)
      }}
      onDoubleClick={(event) => {
        event.stopPropagation()
        if (output.resolved_path) openWindow(output.resolved_path)
      }}
      onKeyDown={onKeyDown}
    >
      <Handle type="source" position={Position.Right} id={output.id} className="wf-stage-handle" />
      <span className="wf-stage-name">{output.label}</span>
      {placeholder && <span className="wocai-node-hint">not produced yet</span>}
      {runId && (
        // SPEC §2: which run this Output currently shows.
        <span className="wocai-node-hint" title="The newest successful run that made this file">
          run {runId}
        </span>
      )}
      {output.stale && (
        <span className="wocai-node-stale" title={staleSentence(output.stale)}>
          stale
        </span>
      )}
    </div>
  )
}

/**
 * What one stage declared through `finish_stage` in the newest workflow run
 * that ran it (D4): each is openable (the same read-only file pane every
 * other run link uses, SPEC §4) and promotable to the output template with
 * one click, unless it is there already.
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
 * Why a stage run cannot start from a stage row now, or null when it can
 * (the server checks again and says why it refuses). An agent with no model
 * runs with the default Copilot model, so only a live run blocks it.
 */
function stageRunBlocked(live: boolean): string | null {
  return live ? 'A run of this agent is in progress.' : null
}

/** The title of up and down on a row whose folder is not in `stage_folders`. */
const NO_FOLDER_TO_MOVE = 'This stage cannot move: no folder has this exact name on the disk.'

/**
 * A stage folder with no stage node (`stages_not_on_canvas`). A run executes
 * it, so the agent's list shows it (SPEC §12: the canvas never lies). It has
 * no handle and no selection: there is no node to wire or to select until
 * "Add to canvas" gives it one. `nokey` keeps Delete or Backspace on one of
 * its buttons from reaching React Flow, which deletes the selected agent.
 */
function StageFolderRow({
  folder,
  running,
  onPlace,
  onDelete,
}: {
  folder: string
  running: boolean
  onPlace: () => void
  onDelete: () => void
}) {
  return (
    <div
      data-testid={`stage-folder-${folder}`}
      className={`wf-stage-row wocai-node-placeholder nodrag nokey${running ? ' wf-stage-row-running' : ''}`}
    >
      <span className="wf-stage-name" title={folder}>
        {folder}
      </span>
      {running && <span className="wf-stage-state">running</span>}
      <span className="wocai-node-hint">Not on canvas</span>
      <span className="wf-row-actions">
        <button
          type="button"
          aria-label={`Add stage folder ${folder} to the canvas`}
          onClick={(event) => {
            event.stopPropagation()
            onPlace()
          }}
        >
          Add to canvas
        </button>
        <button
          type="button"
          aria-label={`Delete stage folder ${folder}`}
          onClick={(event) => {
            event.stopPropagation()
            onDelete()
          }}
        >
          ×
        </button>
      </span>
    </div>
  )
}

/**
 * An agent's stage rows, in the order a run executes them: one row for each
 * stage node and one for each stage folder with no node (`StageFolderRow`). A
 * stage node's row can run one stage alone (Pass 8), reorder, insert, remove,
 * be the drop target for a Script dragged onto one stage specifically
 * (BUG-003), show the stage's own declared outputs from the newest workflow
 * run that ran it (D4), and click-to-select (SPEC §4) — a stage row is never
 * a top-level React Flow node, so this is what makes a stage's `rules.md`
 * reachable from the inspector at all.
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
  // The agent's workflow runs, newest first. Compared item by item: a
  // run.changed frame of another agent re-renders nothing here.
  const runs = useRunStore(useShallow((s) => runsForAgent(s.runs, agent.path)))
  const [dragOverStageId, setDragOverStageId] = useState<string | null>(null)
  // One promote at a time: a second click before the answer would add the
  // same name again, and the server refuses a name that is in the template.
  // The ref refuses a double click before the disabled state has rendered.
  const [promoting, setPromoting] = useState(false)
  const promotingRef = useRef(false)
  // One stage-run start at a time: a second press before the answer would
  // send a second start, which the server refuses with "already has a run
  // in progress" for the run that the first press started.
  const startingRef = useRef(false)
  // One "Add to canvas" per folder at a time: the second click would get a
  // refusal, because the first gave the folder its node.
  const placingRef = useRef(new Set<string>())
  const rows = stageRows(stages, agent.stages_not_on_canvas)
  // A folder row that becomes a stage row, or rows of any kind that swap
  // places, do not change the size of the card, so React Flow does not
  // measure it again by itself. Without this it does not know the new place
  // of a row's handle. The key is the sequence of the rows, of both kinds.
  const updateNodeInternals = useUpdateNodeInternals()
  const rowSequence = rows.map((row) => row.stage?.id ?? row.folder).join('\n')
  useEffect(() => updateNodeInternals(agent.id), [updateNodeInternals, agent.id, rowSequence])

  if (!projectId) return null
  const slug = agent.path.split('/')[1]
  const live = runs.find(isLiveRun)
  const runningFolder = live?.stages.find((s) => s.status === 'running')?.folder ?? null
  const runBlocked = stageRunBlocked(live !== undefined)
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
      .updateAgentSettings(projectId, slug, { append_output: { name, description: '' } })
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

  const reorder = (order: string[] | null) => {
    if (order) submit(api.reorderStages(projectId, slug, order))
  }

  const insertAfter = (afterNumber: number) => {
    const name = window.prompt('New stage name:')
    if (!name) return
    submit(api.createStage(projectId, slug, name, afterNumber))
  }

  const placeStage = (folder: string) => {
    if (placingRef.current.has(folder)) return
    placingRef.current.add(folder)
    submit(api.placeStage(projectId, slug, folder).finally(() => placingRef.current.delete(folder)))
  }

  const removeStage = (folder: string) => {
    if (!window.confirm(`Delete stage "${folder}"? Undo restores it, except a file above the history limit.`)) return
    submit(api.deleteStage(projectId, slug, folder))
  }

  return (
    <ol className="wf-stages">
      {rows.length === 0 && <li className="wf-empty">no stages yet</li>}
      {rows.map((row, index) => {
        const { folder, stage } = row
        const running = folder === runningFolder
        const insert = index < rows.length - 1 && (
          <button
            type="button"
            className="wf-insert nodrag"
            title="Insert a stage here"
            onClick={(event) => {
              event.stopPropagation()
              insertAfter(row.number)
            }}
          >
            +
          </button>
        )
        if (stage === null) {
          return (
            <li key={`folder:${folder}`} className="wf-stage-row-wrapper">
              <StageFolderRow
                folder={folder}
                running={running}
                onPlace={() => placeStage(folder)}
                onDelete={() => removeStage(folder)}
              />
              {insert}
            </li>
          )
        }
        const missing = stage.status === 'missing'
        const stageOutputs = stageOutputsOf(stage, runs)
        const orderUp = movedOrder(agent.stage_folders, folder, -1)
        const orderDown = movedOrder(agent.stage_folders, folder, 1)
        const moveBlocked = agent.stage_folders.includes(folder) ? undefined : NO_FOLDER_TO_MOVE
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
                <button
                  type="button"
                  aria-label={`Run stage ${folder} alone`}
                  title={runBlocked ?? 'Run this stage alone, from the results of the newest run that has the earlier stages'}
                  disabled={runBlocked !== null}
                  onClick={(event) => {
                    event.stopPropagation()
                    if (startingRef.current) return
                    startingRef.current = true
                    void runCall(api.startStageRun(projectId, slug, folder)).finally(() => {
                      startingRef.current = false
                    })
                  }}
                >
                  <Play className="wc-icon sm" aria-hidden="true" strokeWidth={1.5} />
                </button>
                {/* D12: the stage's own folder — stopPropagation keeps a
                    click on the link from also selecting the stage row, the
                    way every other embedded control here already does. */}
                <span onClick={(event) => event.stopPropagation()}>
                  <OpenInVsCode projectId={projectId} relpath={stage.path} label="VS Code" />
                </span>
                <button
                  type="button"
                  aria-label={`Move ${stage.label} up`}
                  title={moveBlocked}
                  disabled={orderUp === null}
                  onClick={(event) => {
                    event.stopPropagation()
                    reorder(orderUp)
                  }}
                >
                  ▲
                </button>
                <button
                  type="button"
                  aria-label={`Move ${stage.label} down`}
                  title={moveBlocked}
                  disabled={orderDown === null}
                  onClick={(event) => {
                    event.stopPropagation()
                    reorder(orderDown)
                  }}
                >
                  ▼
                </button>
                <button
                  type="button"
                  aria-label={`Delete ${stage.label}`}
                  onClick={(event) => {
                    event.stopPropagation()
                    removeStage(folder)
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
            {insert}
          </li>
        )
      })}
    </ol>
  )
}

/**
 * The agent's Copilot model (`agent.json`'s `model`, SPEC §2) for the
 * header. Fetched at mount, independently of the inspector's own
 * `AgentSettings` (the same "each pane fetches its own slice" pattern
 * `AgentSettings` uses), and again whenever a `file.changed` names this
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

/**
 * What the server could not read for this agent (SPEC §12: the canvas never
 * lies). Said in words, never by colour alone; the full reason is the hover
 * title when it is too long for the card.
 */
function AgentError({ head, reason }: { head: string; reason: string }) {
  return (
    <div className="wf-agent-error" role="note" title={reason}>
      <span className="wf-agent-error-head">{head}</span>
      <span className="wf-agent-error-text">{reason}</span>
    </div>
  )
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
        <span className="wf-agent-model" title="the Copilot model of this agent">
          {model === undefined ? '' : model === null ? 'default model' : model}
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
        // cause is the run's `reason` — the agent's fail-stage message, a
        // time limit, a Copilot error or an infrastructure error. It can be long, so the
        // card shows the headline and the full text is the hover title.
        <div className="wocai-node-flag" title={run.reason ?? 'no cause recorded'}>
          run failed
        </div>
      )}
      <AgentStages agent={node} stages={stages} outputs={outputs} />
      {node.stages_error && <AgentError head="Workflow error" reason={node.stages_error} />}
      {node.template_error ? (
        // The agent's `agent.json` does not parse or validate, so the server
        // derived no Outputs from it. It says so where the Outputs would be.
        <AgentError head="Outputs unavailable" reason={node.template_error} />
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
