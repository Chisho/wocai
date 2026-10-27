import type { TurnView } from '../api/assistantTypes'

export type WorkingState = 'waiting' | 'working' | 'done'

/** R7: Waiting (Copilot thinks), Working (a tool call runs), Done. */
export function workingState(turn: TurnView): WorkingState {
  if (turn.status !== 'running') return 'done'
  return turn.steps.at(-1)?.kind === 'tool_call' ? 'working' : 'waiting'
}

/** The words of the step line: "Thinking…" while Copilot thinks, and
 *  "Calling `tool`…" while one of its tools runs. The tool is the name that
 *  Copilot gives (`copilot/events.py`); the verb comes from the current
 *  step, never from a list of random words. */
export function stepWords(turn: TurnView): { lead: string; target: string | null } {
  const last = turn.steps.at(-1)
  if (!last || last.kind !== 'tool_call') return { lead: 'Thinking', target: null }
  return { lead: 'Calling', target: last.tool ?? last.text.split(' ', 1)[0] }
}
