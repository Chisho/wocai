import { useEffect, useRef, useState } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { StageRunPlan } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { stageFolder } from '../canvas/stages'
import { runCall } from '../runs/runActions'
import { fileChangeSeq, useCanvasStore } from '../store/canvasStore'
import { runsForAgent, useRunStore } from '../store/runStore'
import { formatWhen } from '../time'

/** "a", "a and b", "a to z": the words of the backend's `needed_text`. */
function neededText(folders: string[]): string {
  if (folders.length < 2) return folders[0] ?? ''
  if (folders.length === 2) return `${folders[0]} and ${folders[1]}`
  return `${folders[0]} to ${folders[folders.length - 1]}`
}

/** The one line of the plan: what the stage run would use, or why the
 *  server would refuse it now. */
function planLine(plan: StageRunPlan, now: Date): string {
  if (plan.refusal) return plan.refusal.message
  const last = plan.stages[plan.stages.length - 1]
  if (plan.source === null || last === undefined) return 'First stage: uses only the wired inputs'
  const folders = plan.stages.map((stage) => stage.folder)
  return `Uses the results of ${neededText(folders)} from run ${plan.source} (finished ${formatWhen(last.finished_at, now)})`
}

/**
 * The stage-run pane of a selected stage (Pass 8, SPEC §4): "Run this
 * stage", and from the plan route (a read with no write) the run its
 * earlier results would come from, or why the server would refuse the
 * start, and the warnings. The plan is read again when a run of this agent
 * starts or ends, and when its `agent.json` changes (the plan checks the
 * model); the press goes to the server, which checks again.
 */
export function StageRun({ projectId, stage }: { projectId: string; stage: NodeView }) {
  // A stage's path is `agents/<agent>/workflow/<folder>`.
  const agentPath = stage.path.split('/').slice(0, 2).join('/')
  const slug = agentPath.split('/')[1]
  const folder = stageFolder(stage)
  // A string: only a new run or a new status of a run of this agent (each
  // kind: a script run can change what a stage reads) reads the plan again,
  // not each loop step of a running run.
  const runsKey = useRunStore((s) =>
    runsForAgent(s.runs, agentPath, { kind: 'any' })
      .map((run) => run.run_id + run.status)
      .join(),
  )
  // The `useAgentModel` pattern: only this agent's `agent.json` moves it.
  const settingsSeq = useCanvasStore(fileChangeSeq(`${agentPath}/agent.json`))
  const [plan, setPlan] = useState<StageRunPlan | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  // One start at a time: a second press before the answer would send a
  // second start, which the server refuses for the run the first one started.
  const startingRef = useRef(false)

  useEffect(() => {
    let cancelled = false
    api.getStageRunPlan(projectId, slug, folder).then(
      (next) => {
        if (cancelled) return
        setPlan(next)
        setFailure(null)
      },
      (error: unknown) => {
        if (!cancelled) setFailure(errorMessage(error))
      },
    )
    return () => {
      cancelled = true
    }
  }, [projectId, slug, folder, runsKey, settingsSeq])

  const start = () => {
    if (startingRef.current) return
    startingRef.current = true
    void runCall(api.startStageRun(projectId, slug, folder)).finally(() => {
      startingRef.current = false
    })
  }

  // eslint-disable-next-line react/purity -- read once per render, not stored
  const now = new Date()

  return (
    <section className="stage-run" aria-label="Stage run">
      <button type="button" className="primary" onClick={start}>
        Run this stage
      </button>
      {failure !== null ? (
        <p className="settings-problem">{failure}</p>
      ) : plan === null ? (
        <p className="inspector-loading">Loading…</p>
      ) : (
        <>
          <p className={plan.refusal ? 'settings-problem' : 'settings-hint'}>{planLine(plan, now)}</p>
          {plan.warnings.length > 0 && (
            <ul className="stage-run-warnings">
              {plan.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  )
}
