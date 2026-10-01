import type { TurnView } from '../api/assistantTypes'

export type WorkingState = 'waiting' | 'working' | 'done'

/** R7: Waiting (the model thinks), Working (a tool call runs), Done. */
export function workingState(turn: TurnView): WorkingState {
  if (turn.status !== 'running') return 'done'
  return turn.steps.at(-1)?.kind === 'tool_call' ? 'working' : 'waiting'
}

const VERBS: Record<string, string> = {
  read_file: 'Reading',
  list_files: 'Listing',
  run_script: 'Running',
  write_file: 'Saving',
}

/** The file name of the main argument of a call: its `path`, else its
 *  `agent`. The text of a step is cut at 200 characters, so the JSON can be
 *  cut; then the `"path"` is found by a pattern. */
function mainArgument(args: string): string | null {
  let value: unknown = null
  try {
    const parsed = JSON.parse(args) as Record<string, unknown>
    value = parsed.path ?? parsed.agent ?? null
  } catch {
    value = /"path"\s*:\s*"([^"]*)"/.exec(args)?.[1] ?? null
  }
  if (typeof value !== 'string' || value === '') return null
  return value.slice(value.lastIndexOf('/') + 1)
}

/** The words of the step line: "Thinking…", "Reading `x`…", "Running `x`…",
 *  "Calling `tool`…". The verb comes from the current step, never from a
 *  list of random words. */
export function stepWords(turn: TurnView): { lead: string; target: string | null } {
  const last = turn.steps.at(-1)
  if (!last || last.kind !== 'tool_call') return { lead: 'Thinking', target: null }
  const tool = last.tool ?? last.text.split(' ', 1)[0]
  if (tool === 'sync_environment') return { lead: 'Syncing the environment', target: null }
  const lead = VERBS[tool]
  if (!lead) return { lead: 'Calling', target: tool }
  return { lead, target: mainArgument(last.text.slice(tool.length).trim()) }
}
