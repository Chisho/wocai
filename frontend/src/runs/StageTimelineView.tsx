import type { RunView } from '../api/runTypes'
import { spendLabel } from '../store/runStore'
import { CacheRate } from './CacheRate'
import { compactionSummary, hardStop, maskingSummary, stageDuration, stageGlyph } from './stageTimeline'

/**
 * One row per stage: status, folder, attempt, iterations against the limit,
 * spend against the budget, the cache hit rate when known, the masking
 * clearings and the compactions when there were any, duration; the reason under a failed row and
 * the hard-stop sentence when a rail ended it (SPEC §4, §8, §11). Used by
 * the Runs panel and by the agent pane's run list.
 */
export function StageTimeline({ run }: { run: RunView }) {
  // No timer: a running stage's duration is read from the clock once here,
  // at render, and the next `run.changed` frame is what re-renders it.
  // eslint-disable-next-line react/purity -- read once per render, not stored
  const now = Date.now()
  return (
    <ol className="stage-timeline" data-testid="stage-timeline">
      {run.stages.map((stage) => {
        const stop = hardStop(stage, run)
        const masking = maskingSummary(stage)
        const compaction = compactionSummary(stage)
        return (
          <li key={stage.folder} className={`stage-row stage-row-${stage.status}`}>
            <span className="stage-glyph" aria-label={stage.status}>
              {stageGlyph(stage.status)}
            </span>
            <span className="stage-folder">{stage.folder}</span>
            {stage.attempts > 1 && <span className="stage-attempt">attempt {stage.attempts}</span>}
            <span className="stage-iterations" title="model calls, of the run's current limit">
              {stage.iterations}
              {run.budget?.max_iterations != null ? ` / ${run.budget.max_iterations}` : ''} calls
            </span>
            <span className="stage-spend" title="tokens spent, of the run's current budget">
              {spendLabel(stage.usage, stage.usage_known, run.budget?.stage_token_budget)}
            </span>
            <CacheRate usage={stage.usage} usageKnown={stage.usage_known} cacheReported={stage.cache_reported} />
            {masking && (
              <span className="stage-masking" title={masking.title}>
                {masking.text}
              </span>
            )}
            {compaction && (
              <span className="stage-compaction" title={compaction.title}>
                {compaction.text}
              </span>
            )}
            <span className="stage-duration">{stageDuration(stage, now)}</span>
            {stop ? (
              <p className="stage-hard-stop" role="alert">{stop}</p>
            ) : (
              stage.reason && <p className="stage-reason">{stage.reason}</p>
            )}
          </li>
        )
      })}
    </ol>
  )
}
