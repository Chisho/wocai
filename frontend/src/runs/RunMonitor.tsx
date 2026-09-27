import { useMemo, useState } from 'react'

import { api } from '../api/client'
import type { RunView } from '../api/runTypes'
import { spendLabel, stageSummary, useRunStore } from '../store/runStore'
import { useToastStore } from '../store/toastStore'
import { RunLinks } from './RunLinks'
import { StageTimeline } from './StageTimelineView'

const LIVE = new Set<RunView['status']>(['pending', 'running'])
const RECENT_LIMIT = 4

/** The command line of a script run, as one line: the path and its
 *  arguments, an argument with a space in quotes. */
function commandLine(script: NonNullable<RunView['script']>): string {
  return [script.path, ...script.args.map((arg) => (/\s/.test(arg) || arg === '' ? JSON.stringify(arg) : arg))].join(' ')
}

/** How a script run ended, in words: the exit code when it exited. */
function scriptEnd(script: NonNullable<RunView['script']>): string {
  const took = script.duration_s !== null ? ` after ${script.duration_s.toFixed(1)} s` : ''
  switch (script.ended) {
    case null:
      return 'running'
    case 'exit':
      return `exit code ${script.exit_code ?? '?'}${took}`
    case 'timeout':
      return `stopped at the time limit${took}`
    case 'killed':
      // The script exited, but a process it started was still running.
      return `exit code ${script.exit_code ?? '?'}, a process it started was killed${took}`
    case 'cancelled':
      return `cancelled${took}`
    case 'infrastructure':
      return 'the worker did not answer'
  }
}

/** A script run's detail (Phase 8C), in place of the stage list: what ran,
 *  how it ended, and how many files it made. */
function ScriptDetail({ script }: { script: NonNullable<RunView['script']> }) {
  return (
    <div className="run-script-detail" data-testid="run-script-detail">
      <code>{commandLine(script)}</code>
      <span>{scriptEnd(script)}</span>
      {script.made.length > 0 && (
        <span>
          made {script.made.length}
          {script.made_truncated ? '+' : ''} file{script.made.length === 1 ? '' : 's'}
        </span>
      )}
    </div>
  )
}

/**
 * The strip along the bottom of the canvas (SPEC §4): active runs, the stage
 * each is on, per-stage progress, token spend. Hidden entirely when the
 * project has no runs at all, so an untouched project pays nothing for it.
 *
 * It reads `run.changed` state out of the store — it never tails `run.log`.
 */
export function RunMonitor({ projectId }: { projectId: string }) {
  const runs = useRunStore((s) => s.runs)
  const upsertRun = useRunStore((s) => s.upsertRun)
  const pushToast = useToastStore((s) => s.push)
  const [collapsed, setCollapsed] = useState(false)
  // The rows a user clicked away from their default (SPEC §4): a live run
  // starts expanded, a finished one starts collapsed; a click flips that
  // one row, so re-clicking returns it to the default rather than getting
  // stuck the other way once the run's own status later changes.
  const [toggled, setToggled] = useState<Set<string>>(new Set())
  const isExpanded = (run: RunView) => toggled.has(run.run_id) !== LIVE.has(run.status)
  const toggle = (runId: string) =>
    setToggled((current) => {
      const next = new Set(current)
      if (next.has(runId)) next.delete(runId)
      else next.add(runId)
      return next
    })

  const { live, recent } = useMemo(() => {
    const all = Object.values(runs).sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
    return {
      live: all.filter((run) => LIVE.has(run.status)),
      recent: all.filter((run) => !LIVE.has(run.status)).slice(0, RECENT_LIMIT),
    }
  }, [runs])

  if (live.length === 0 && recent.length === 0) return null

  const failed = recent.filter((run) => run.status === 'failed').length
  const summary =
    `${live.length} running` + (failed > 0 ? ` · ${failed} failed` : '') + ` · ${recent.length} recent`

  return (
    <section className="run-monitor" aria-label="Run monitor">
      <button
        type="button"
        className="run-monitor-bar"
        aria-expanded={!collapsed}
        onClick={() => setCollapsed(!collapsed)}
      >
        {/* The dockview tab already says "Runs". */}
        <span className="run-monitor-summary">{summary}</span>
        <span aria-hidden="true">{collapsed ? '▴' : '▾'}</span>
      </button>

      {!collapsed && (
        <ul className="run-monitor-list">
          {[...live, ...recent].map((run) => {
            const expanded = isExpanded(run)
            return (
              <li key={run.run_id} className={`run-row run-row-${run.status}`}>
                <div className="run-row-line">
                  <button type="button" className="link run-row-agent" onClick={() => toggle(run.run_id)}>
                    {run.agent}
                  </button>
                  {run.kind === 'script' && <span className="run-kind-badge">script</span>}
                  <span className={`run-status run-status-${run.status}`}>{run.status}</span>
                  {run.script ? (
                    <span className="run-row-stage" title={commandLine(run.script)}>
                      {run.script.path}
                    </span>
                  ) : (
                    <span className="run-row-stage">{stageSummary(run)}</span>
                  )}
                  {/* A run's own budget is per stage, not for the run as a
                      whole (SPEC §11) — no denominator here. */}
                  <span className="run-spend">{spendLabel(run.usage, run.usage_known)}</span>
                  {/* The cause travels with the run, so the strip can state it
                      without anyone opening the report first. */}
                  {run.reason && (
                    <span className="run-row-reason" title={run.reason}>
                      {run.reason}
                    </span>
                  )}
                  {LIVE.has(run.status) && (
                    <button
                      type="button"
                      onClick={() => {
                        api
                          .cancelRun(projectId, run.agent, run.run_id)
                          .then(upsertRun)
                          // A cancel that fails leaves the run exactly as the
                          // server still reports it — the next run.changed
                          // frame is the truth either way — but the user still
                          // pressed a button that did nothing, so say why.
                          .catch((failure: Error) => pushToast({ kind: 'error', message: failure.message }))
                      }}
                    >
                      Cancel
                    </button>
                  )}
                </div>
                {expanded && (
                  <>
                    {run.script ? <ScriptDetail script={run.script} /> : <StageTimeline run={run} />}
                    <RunLinks projectId={projectId} run={run} />
                  </>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
