import { useEffect } from 'react'

import { api } from '../api/client'
import type { RunView } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { staleSentence } from '../canvas/stale'
import { parseRunPath } from '../runPath'
import { useRunStore } from '../store/runStore'
import { formatWhen } from '../time'

/** Which run the Output shows, and what kind of run it is. */
function shownLine(run: RunView, now: Date): string {
  const kind = run.stage_run ? `stage run of ${run.stage_run.stage}` : 'agent run'
  const finished = run.finished_at ? `, finished ${formatWhen(run.finished_at, now)}` : ''
  return `Shows the file of run ${run.run_id} (${kind}${finished})`
}

/**
 * The inspector pane of an Output (SPEC §2, Pass 8): which run's file it
 * shows — the newest successful agent run, or a newer successful stage run
 * that made the file — or that no such run has it yet, and the stale
 * sentence when it applies. The server resolves the file; this pane only
 * names the run.
 *
 * `node.path` for a derived Output is the `agent.json` that declares its
 * template entry (D2), so the agent's slug is its second part.
 */
export function OutputInfo({ projectId, node }: { projectId: string; node: NodeView }) {
  const upsertRun = useRunStore((s) => s.upsertRun)
  const slug = node.path.split('/')[1]
  const runId = node.resolved_path ? (parseRunPath(node.resolved_path)?.runId ?? null) : null
  const run = useRunStore((s) => (runId ? s.runs[runId] : undefined))

  // AgentSettings upserts its agent's runs when its own pane mounts, but this
  // pane can mount alone (an Output selected without its agent), so it reads
  // the same slice itself.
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

  // eslint-disable-next-line react/purity -- read once per render, not stored
  const now = new Date()

  return (
    <div className="output-info">
      {!node.resolved_path ? (
        // SPEC §2: a pre-run Output is a legitimate placeholder, not an
        // error — there is nothing on disk to read yet.
        <div className="inspector-placeholder">
          Not produced yet. This Output shows the file of the newest successful agent run, or of a newer successful
          stage run that made it. That run has no file of this name.
        </div>
      ) : (
        run && <p className="settings-hint">{shownLine(run, now)}</p>
      )}
      {node.stale && <p className="inspector-stale">{staleSentence(node.stale)}</p>}
    </div>
  )
}
