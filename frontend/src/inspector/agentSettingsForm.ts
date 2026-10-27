import type { AgentSettingsView } from '../api/runTypes'

/**
 * The PATCH bodies of the agent pane (D2's partial-merge design:
 * `UpdateAgentSettings` only touches the fields present in the body). Each
 * one carries its own field alone — never `outputs` — so an edit here must
 * not resend, and so risk clobbering, an output template or another field
 * that changed elsewhere (the Assistant, VS Code, another pane) since this
 * pane last loaded.
 */

/** The Copilot model of the agent's stages; null is the app default. */
export function modelPatch(model: string | null): Partial<AgentSettingsView> {
  return { model }
}

/** The time limit of one stage attempt, in minutes; null is the app default. */
export function timeLimitPatch(minutes: number | null): Partial<AgentSettingsView> {
  return { time_limit_minutes: minutes }
}

/** The highest stage time limit the server accepts (`AgentSettings` in
 *  `store/commands/agents.py`). */
export const TIME_LIMIT_MAX_MINUTES = 600

/** A typed time limit as minutes: null for a blank field, a number from 1
 *  to 600, or `'invalid'` for anything else. */
export function parseTimeLimit(raw: string): number | null | 'invalid' {
  const trimmed = raw.trim()
  if (trimmed === '') return null
  const value = Number(trimmed)
  return Number.isInteger(value) && value >= 1 && value <= TIME_LIMIT_MAX_MINUTES ? value : 'invalid'
}
