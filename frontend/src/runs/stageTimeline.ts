import type { EndedBy, StageState, StageStatus } from '../api/runTypes'

const GLYPH: Record<StageStatus, string> = {
  pending: '○',
  running: '◐',
  finished: '●',
  failed: '✕',
  skipped: '–',
  cancelled: '⊘',
  interrupted: '‖',
}

export function stageGlyph(status: StageStatus): string {
  return GLYPH[status]
}

/** The label of how a stage ended (copilot-local design §8.2), chosen by
 *  `ended_by`, never by parsing `reason`. A stage that ended with
 *  finish-stage, and a stage that has not ended, get none. */
const ENDED_LABELS: Readonly<Record<EndedBy, string | null>> = {
  finish_stage: null,
  fail_stage: 'Ended with fail-stage',
  no_result: 'Ended without finish-stage',
  copilot_error: 'Copilot error',
  time_limit: 'Time limit',
  internal_error: 'Internal error',
  cancelled: 'Stopped',
}

export function endedLabel(stage: StageState): string | null {
  return stage.ended_by === null ? null : ENDED_LABELS[stage.ended_by]
}

/** A time limit in words, as the backend writes it (`limit_text` in
 *  `copilot/events.py`): minutes when it is whole minutes, else seconds. */
export function limitText(seconds: number): string {
  return seconds % 60 === 0 ? `${seconds / 60} min` : `${seconds} s`
}

/**
 * The hard-stop sentence for a stage that its time limit ended (SPEC §11:
 * "a visible hard stop"). Chosen by `ended_by`, never by parsing `reason`;
 * the limit is the stage's own record of its latest attempt.
 */
export function hardStop(stage: StageState): string | null {
  if (stage.ended_by !== 'time_limit') return null
  const limit = stage.time_limit_s !== null ? ` of ${limitText(stage.time_limit_s)}` : ''
  return `Hard stop — this stage passed its time limit${limit}. Raise the time limit in the agent’s settings, then resume.`
}

/** "1m 05s" — from the stage's timestamps, or from `now` while it runs. */
export function stageDuration(stage: StageState, now: number): string {
  if (!stage.started_at) return ''
  const end = stage.finished_at ? Date.parse(stage.finished_at) : now
  const seconds = Math.max(0, Math.round((end - Date.parse(stage.started_at)) / 1000))
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  return minutes > 0 ? `${minutes}m ${String(rest).padStart(2, '0')}s` : `${rest}s`
}
