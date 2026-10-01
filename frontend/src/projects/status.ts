import type { ProjectStatus } from '../api/types'
import type { DotTone } from '../runs/runStatus'
import { formatDay, formatDuration } from '../time'

/** "20" of the stage folder "20-extract". */
const stageNumber = (stage: string | null): string | null => (stage ? stage.split('-')[0] : null)

/**
 * The status line of a project (R14, ProjectSwitcher.md): the most
 * important fact first. A running run comes before the Assistant; the
 * Assistant comes before an ended run.
 */
export function statusLine(status: ProjectStatus, now: Date): string {
  if (status.kind === 'running') {
    const took = status.started_at ? ` · ${formatDuration(now.getTime() - Date.parse(status.started_at))}` : ''
    if (status.run_kind === 'script') return `Running a script${took}`
    const number = stageNumber(status.stage)
    if (!number) return `Running${took}`
    const position =
      status.stage_index !== null && status.stage_count !== null ? ` (${status.stage_index} of ${status.stage_count})` : ''
    return `Running · stage ${number}${position}${took}`
  }
  if (status.assistant_working) return 'Assistant is working…'
  const when = status.ended_at ?? status.started_at
  const day = when ? ` · ${formatDay(when, now)}` : ''
  const number = stageNumber(status.stage)
  switch (status.kind) {
    case 'failed':
      if (number) return `Failed at stage ${number}`
      return status.run_kind === 'script' ? `Script run failed${day}` : `Failed${day}`
    case 'interrupted':
      return number ? `Interrupted at stage ${number}` : `Interrupted${day}`
    case 'cancelled':
      return `Cancelled${day}`
    case 'finished':
      return `Finished${day}`
    default:
      return 'No runs yet'
  }
}

/** The state dot of a project; a word goes with it (`statusLine`). */
export function statusTone(status: ProjectStatus): DotTone {
  if (status.kind === 'running' || status.assistant_working) return 'running'
  switch (status.kind) {
    case 'failed':
      return 'danger'
    case 'finished':
      return 'success'
    case 'cancelled':
    case 'interrupted':
      return 'warning'
    default:
      return 'idle'
  }
}

/** The color of the status line: the accent while it runs, the danger
 *  color when it failed, else the secondary text. */
export function statusTextTone(status: ProjectStatus): 'running' | 'failed' | '' {
  if (status.kind === 'running' || status.assistant_working) return 'running'
  return status.kind === 'failed' ? 'failed' : ''
}
