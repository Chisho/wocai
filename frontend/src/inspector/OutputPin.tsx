import { useEffect, useMemo } from 'react'

import { api } from '../api/client'
import type { NodeView } from '../api/types'
import { nameInRun } from '../canvas/outputs'
import { useCanvasStore } from '../store/canvasStore'
import { runsForAgent, useRunStore } from '../store/runStore'
import { useToastStore } from '../store/toastStore'

/**
 * SPEC §2: "an Output node points at the file from the run the user has
 * pinned (default: latest successful run)". The candidates are the owning
 * agent's runs that declared a file of this name; a failed run's partial
 * output may be pinned on purpose, to look at it.
 *
 * `node.path` for a derived Output is the `agent.json` that declares its
 * template entry, not a run file (D2), so the agent's own path is that
 * file's directory (`node.parent` is a node id, not a path); the entry's
 * name is `label` (the server sets `label = name` for an Output).
 */
export function OutputPin({ projectId, node }: { projectId: string; node: NodeView }) {
  const runs = useRunStore((s) => s.runs)
  const upsertRun = useRunStore((s) => s.upsertRun)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const [agentPath, name] = useMemo(() => {
    const parts = node.path.split('/') // agents/<agent>/agent.json
    return [`${parts[0]}/${parts[1]}`, node.label]
  }, [node.path, node.label])
  const slug = agentPath.split('/')[1]

  // AgentSettings upserts its agent's runs when its own pane mounts, but this
  // pane can mount alone (an output node selected without its agent) — so it
  // fetches the same slice itself, the same pattern.
  useEffect(() => {
    let cancelled = false
    api
      .listAgentRuns(projectId, slug)
      .then((result) => {
        if (!cancelled) result.runs.forEach(upsertRun)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [projectId, slug, upsertRun])

  const candidates = useMemo(
    () =>
      // Exact match on the template name, not a suffix check (BUG fixed by
      // TASK-054): a plain `.endsWith` would also match a nested output that
      // merely ends with this flat name (e.g. `x/report.md` for `report.md`).
      runsForAgent(runs, agentPath).filter((run) =>
        run.stages.some((s) => s.outputs.some((out) => nameInRun(out) === name)),
      ),
    [runs, agentPath, name],
  )
  const pin = (runId: string | null) => {
    api
      .pinOutput(projectId, node.id, runId)
      .then((res) => replaceFromServer(res.project))
      .catch((failure) =>
        pushToast({ kind: 'error', message: failure instanceof Error ? failure.message : 'Could not pin' }),
      )
  }
  return (
    <div className="output-pin">
      <p className="settings-hint">
        {node.pin ? `Pinned to run ${node.pin}.` : 'Follows the latest successful run.'}
      </p>
      <ul className="settings-list">
        {candidates.map((run) => (
          <li key={run.run_id} className="settings-readonly-row">
            <code>{run.run_id}</code>
            <span className={`run-status run-status-${run.status}`}>{run.status}</span>
            <button type="button" disabled={node.pin === run.run_id} onClick={() => pin(run.run_id)}>
              Pin to this run
            </button>
          </li>
        ))}
      </ul>
      {node.pin && (
        <button type="button" onClick={() => pin(null)}>
          Unpin — follow the latest successful run
        </button>
      )}
    </div>
  )
}
