import type { RunView } from '../api/runTypes'
import { useOpenWindow } from '../windows/useOpenWindow'
import { endedLabel, hardStop, limitText, stageDuration, stageGlyph } from './stageTimeline'

/**
 * One row per stage: status, folder, attempt, duration (its time limit is
 * the title), how it ended when it did not end with finish-stage, and the
 * Copilot session of its latest attempt; the reason under a failed row and
 * the hard-stop sentence when its time limit ended it (SPEC §4, §11,
 * copilot-local design §9.1). No tokens and no cost: Copilot does not
 * report them. Used by the Runs panel and by the agent pane's run list.
 */
export function StageTimeline({ run }: { run: RunView }) {
  const openWindow = useOpenWindow()
  // No timer: a running stage's duration is read from the clock once here,
  // at render, and the next `run.changed` frame is what re-renders it.
  // eslint-disable-next-line react/purity -- read once per render, not stored
  const now = Date.now()
  const folder = `${run.agent_path}/runs/${run.run_id}`
  return (
    <ol className="stage-timeline" data-testid="stage-timeline">
      {run.stages.map((stage) => {
        const stop = hardStop(stage)
        const ended = endedLabel(stage)
        return (
          <li key={stage.folder} className={`stage-row stage-row-${stage.status}`}>
            <span className="stage-glyph" aria-label={stage.status}>
              {stageGlyph(stage.status)}
            </span>
            <span className="stage-folder">{stage.folder}</span>
            {stage.attempts > 1 && <span className="stage-attempt">attempt {stage.attempts}</span>}
            {ended && <span className="stage-ended">{ended}</span>}
            {stage.session_file && (
              <button
                type="button"
                className="link stage-session"
                title={stage.session_file}
                onClick={() => openWindow(`${folder}/${stage.session_file}`)}
              >
                Copilot session
              </button>
            )}
            <span
              className="stage-duration"
              title={stage.time_limit_s !== null ? `time limit ${limitText(stage.time_limit_s)}` : undefined}
            >
              {stageDuration(stage, now)}
            </span>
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
