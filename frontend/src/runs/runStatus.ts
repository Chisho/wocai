import type { RunView, StageRunRecord } from '../api/runTypes'

/** The tone of a state dot (ListRow.md, StateIndicators.md). */
export type DotTone = 'running' | 'success' | 'danger' | 'warning' | 'idle'

const WORDS: Record<RunView['status'], string> = {
  pending: 'Starting',
  running: 'Running',
  finished: 'Finished',
  failed: 'Failed',
  cancelled: 'Cancelled',
  interrupted: 'Interrupted',
}

const TONES: Record<RunView['status'], DotTone> = {
  pending: 'running',
  running: 'running',
  finished: 'success',
  failed: 'danger',
  cancelled: 'warning',
  interrupted: 'warning',
}

/** The word that goes with a dot: a color is never the only sign. */
export const runWord = (status: RunView['status']): string => WORDS[status]

export const runTone = (status: RunView['status']): DotTone => TONES[status]

/** The badge of a stage run (Pass 8): which stage ran alone. */
export const stageRunBadge = (record: StageRunRecord): string => `stage ${record.stage}`

/** The detail line of a stage run: the run its earlier results came from. */
export const stageRunSource = (record: StageRunRecord): string =>
  record.source ? `Source: run ${record.source}` : 'No earlier stage'
