import { Trash2 } from 'lucide-react'
import { useMemo, useState, type KeyboardEvent } from 'react'

import { api } from '../api/client'
import type { RunView } from '../api/runTypes'
import { ROVING_ATTR, useRovingList } from '../design/useRovingList'
import { costLabel, pricesFor } from '../money'
import { useAppStore } from '../store/appStore'
import { spendLabel, stageSummary, useRunStore } from '../store/runStore'
import { formatDuration, formatWhen } from '../time'
import { splitPath } from '../windows/paths'
import { CacheRate } from './CacheRate'
import { RunLinks } from './RunLinks'
import { canResume, deleteRun, isLiveRun, runCall } from './runActions'
import { runTone, runWord, stageRunBadge, stageRunSource } from './runStatus'
import { ScriptDetail } from './ScriptDetail'
import { StageTimeline } from './StageTimelineView'

const newestFirst = (a: RunView, b: RunView) => (a.created_at < b.created_at ? 1 : -1)

/**
 * The runs of the project (SPEC §4): newest first, each with its state,
 * cost and time; under the list, the selected run (the newest one at first):
 * its stage timeline or its script, Cancel and Resume (agent and stage
 * runs); a stage run also names its source run. Delete
 * is on each run: in its row and in its detail.
 * It reads `run.changed` state from the store and never tails `run.log`;
 * the Console does that.
 */
export function RunsPanel({ projectId }: { projectId: string }) {
  const runs = useRunStore((s) => s.runs)
  const models = useAppStore((s) => s.models)
  const ordered = useMemo(() => Object.values(runs).sort(newestFirst), [runs])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const selected = (selectedId !== null ? runs[selectedId] : undefined) ?? ordered[0]
  const roving = useRovingList(
    ordered.map((run) => run.run_id),
    (runId) => runId === selected?.run_id,
  )
  // No timer: the next run.changed frame renders the times again.
  // eslint-disable-next-line react/purity -- read once per render, not stored
  const now = Date.now()

  if (ordered.length === 0) {
    return (
      <section className="wc-runs" aria-label="Runs" data-testid="runs-panel">
        <p className="wc-files-empty">No runs yet.</p>
      </section>
    )
  }

  // The Delete key on a run is the keyboard path to the row's Delete button,
  // which is not a Tab stop of its own: the list is one Tab stop.
  const onRowKey = (event: KeyboardEvent<HTMLButtonElement>, run: RunView) => {
    if (event.key !== 'Delete') return
    event.preventDefault()
    // The canvas deletes its selected node on Delete: the key stays here,
    // also for a live run, which cannot be deleted.
    event.stopPropagation()
    if (isLiveRun(run)) return
    deleteRun(projectId, run)
  }

  return (
    <section className="wc-runs" aria-label="Runs" data-testid="runs-panel">
      {/* A list of rows, not a listbox: a row holds a select button and a
          Delete button, and an option may hold no button. */}
      <ul className="wc-list wc-runs-list nokey" aria-label="Runs" {...roving.listProps}>
        {ordered.map((run) => (
          <li key={run.run_id} className="wc-list-row">
            <button
              type="button"
              className="wc-run-select"
              {...{ [ROVING_ATTR]: run.run_id }}
              tabIndex={roving.tabIndexOf(run.run_id)}
              aria-current={run.run_id === selected?.run_id ? 'true' : undefined}
              aria-keyshortcuts="Delete"
              onClick={() => setSelectedId(run.run_id)}
              onKeyDown={(event) => onRowKey(event, run)}
            >
              <span className={`wc-dot ${runTone(run.status)}`} aria-hidden="true" />
              <span className="wc-name">{run.agent}</span>
              {run.kind === 'script' && <span className="wc-badge">script</span>}
              {run.stage_run && <span className="wc-badge">{stageRunBadge(run.stage_run)}</span>}
              <span className={`wc-run-word ${run.status}`}>{runWord(run.status)}</span>
              <span className="wc-meta wc-run-where">{run.script ? splitPath(run.script.path).name : stageSummary(run)}</span>
              <span className="wc-meta" title="The cost, from the prices of the model">
                {costLabel(run.usage, run.usage_known, pricesFor(models, run.model.label))}
              </span>
              <span className="wc-meta">{formatWhen(run.created_at, new Date(now))}</span>
            </button>
            <span className="wc-row-actions">
              <button
                type="button"
                className="wc-icon-btn"
                tabIndex={-1}
                aria-label={`Delete run ${run.run_id}`}
                disabled={isLiveRun(run)}
                title={isLiveRun(run) ? 'Cancel the run before you delete it.' : 'Delete the run and its folder (or press Delete on the run)'}
                onClick={() => deleteRun(projectId, run)}
              >
                <Trash2 className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
              </button>
            </span>
          </li>
        ))}
      </ul>
      {selected && <RunDetail projectId={projectId} run={selected} now={now} />}
    </section>
  )
}

function RunDetail({ projectId, run, now }: { projectId: string; run: RunView; now: number }) {
  const live = isLiveRun(run)
  const end = run.finished_at ? Date.parse(run.finished_at) : now
  return (
    <div className="wc-run-detail" aria-label={`Run ${run.run_id}`}>
      <div className="wc-run-detail-head">
        <code>{run.run_id}</code>
        <span className="wc-meta">{formatDuration(end - Date.parse(run.created_at))}</span>
        {/* A budget is per stage (SPEC §11): the run total has no denominator. */}
        <span className="run-spend">{spendLabel(run.usage, run.usage_known)}</span>
        <CacheRate usage={run.usage} usageKnown={run.usage_known} cacheReported={run.cache_reported} />
        <span className="wc-spacer" />
        {live && (
          <button type="button" className="wc-btn" onClick={() => runCall(api.cancelRun(projectId, run.agent, run.run_id))}>
            Cancel
          </button>
        )}
        {canResume(run) && (
          <button type="button" className="wc-btn" onClick={() => runCall(api.resumeRun(projectId, run.agent, run.run_id))}>
            Resume
          </button>
        )}
        <button
          type="button"
          className="wc-btn danger"
          disabled={live}
          title={live ? 'Cancel the run before you delete it.' : 'Delete the run and its folder'}
          onClick={() => deleteRun(projectId, run)}
        >
          Delete
        </button>
      </div>
      {run.stage_run && <p className="wc-run-source">{stageRunSource(run.stage_run)}</p>}
      {run.reason && <p className="wc-run-reason">{run.reason}</p>}
      {run.script ? <ScriptDetail script={run.script} /> : <StageTimeline run={run} />}
      <RunLinks projectId={projectId} run={run} />
    </div>
  )
}
