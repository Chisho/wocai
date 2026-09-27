import type { RunView, StageState, StageStatus } from '../api/runTypes'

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

/**
 * The hard-stop sentence for a stage a rail ended (SPEC §11: "a visible
 * spend counter and hard stop"). Chosen by `ended_by`, never by parsing
 * `reason`; the numbers are the stage's own and the run's recorded budget.
 */
export function hardStop(stage: StageState, run: RunView): string | null {
  const budget = run.budget
  if (stage.ended_by === 'budget') {
    const spent = (stage.usage.prompt_tokens + stage.usage.completion_tokens).toLocaleString()
    const cap = budget?.stage_token_budget != null ? ` of ${budget.stage_token_budget.toLocaleString()} tokens (its budget)` : ' tokens and reached its budget'
    return `Hard stop — this stage used ${spent}${cap}. Raise the budget in the agent’s settings, then resume.`
  }
  if (stage.ended_by === 'iterations') {
    const cap = budget?.max_iterations != null ? ` of ${budget.max_iterations}` : ''
    return `Hard stop — this stage made ${stage.iterations}${cap} model calls (its limit). Raise the limit in the agent’s settings, then resume.`
  }
  return null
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

/**
 * How often masking cleared old tool results in a stage (Phase 8D), with
 * the sum of what it cleared for the title — or `null` when it never did.
 * Each clearing is one `MaskRecord` in `stage.masking`, across attempts.
 */
export function maskingSummary(stage: StageState): { text: string; title: string } | null {
  const records = stage.masking
  if (records.length === 0) return null
  const results = records.reduce((sum, record) => sum + record.count, 0)
  const tokens = records.reduce((sum, record) => sum + record.estimated_tokens, 0)
  return {
    text: `Masking: ${records.length} ${records.length === 1 ? 'clearing' : 'clearings'}`,
    title: `Cleared ${results} old tool ${results === 1 ? 'result' : 'results'}, about ${tokens.toLocaleString()} tokens.`,
  }
}
