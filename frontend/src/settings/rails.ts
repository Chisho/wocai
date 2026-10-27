import type { AppSettings } from '../api/runTypes'

type Defaults = AppSettings['defaults']

export type ScriptRailKey = 'script_timeout_s' | 'script_output_cap_bytes'

export type TimeLimitKey = 'stage_time_limit_minutes' | 'turn_time_limit_minutes'

export type HistoryKey =
  | 'history_max_entries'
  | 'history_max_bytes'
  | 'history_blob_cap_bytes'
  | 'history_mirror_cap_bytes'

export type RailKey = ScriptRailKey | TimeLimitKey | HistoryKey

export interface RailField<Key extends RailKey = RailKey> {
  key: Key
  label: string
  hint: string
  /** The highest value the server accepts (`Defaults` in `store/config.py`),
   *  for a rail that has one: the two time limits. Every rail is 1 or more. */
  max?: number
}

export const SCRIPT_FIELDS: readonly RailField<ScriptRailKey>[] = [
  { key: 'script_timeout_s', label: 'Script timeout (s)', hint: 'For each script run.' },
  {
    key: 'script_output_cap_bytes',
    label: 'Script output cap (bytes)',
    hint: 'How much stdout and stderr a script run keeps.',
  },
]

/** The time limits of the Copilot section (copilot-local design §9.1). */
export const TIME_LIMIT_FIELDS: readonly RailField<TimeLimitKey>[] = [
  {
    key: 'stage_time_limit_minutes',
    label: 'Stage time limit (minutes)',
    hint: 'For each stage attempt. An agent can set its own limit.',
    max: 600,
  },
  {
    key: 'turn_time_limit_minutes',
    label: 'Turn time limit (minutes)',
    hint: 'For each Assistant turn.',
    max: 120,
  },
]

export const HISTORY_FIELDS: readonly RailField<HistoryKey>[] = [
  { key: 'history_max_entries', label: 'Max entries', hint: 'The entries a project keeps. The oldest go first.' },
  {
    key: 'history_max_bytes',
    label: 'Max content (bytes)',
    hint: 'The file contents the history of a project keeps, in total.',
  },
  {
    key: 'history_blob_cap_bytes',
    label: 'Per-file capture cap (bytes)',
    hint: 'A larger file is recorded without its content: you cannot undo its change.',
  },
  {
    key: 'history_mirror_cap_bytes',
    label: 'Per-file watcher cap (bytes)',
    hint: 'The file watcher keeps no copy of a larger file.',
  },
]

const FIELDS: readonly RailField[] = [...TIME_LIMIT_FIELDS, ...SCRIPT_FIELDS, ...HISTORY_FIELDS]

/**
 * The rails of the Copilot, Scripts and History sections while they are
 * edited. The numbers are strings, so a blank or half-typed field stays
 * visible as it is and `railsProblem` can name it, instead of turning into 0
 * (`Number('')`).
 */
export type RailsDraft = Record<RailKey, string>

/** What the draft holds for text a number field cannot take ("1e"): the field
 *  reports it as '' with `validity.badInput`, which must not read as blank.
 *  The field itself shows '' (`railText`). */
export const BAD_INPUT = 'not a number'

/** The text for a number field, from the field's own value and validity. */
export function railInput(field: Pick<HTMLInputElement, 'value' | 'validity'>): string {
  return field.validity.badInput ? BAD_INPUT : field.value
}

/** What a number field shows for a draft text. */
export function railText(text: string): string {
  return text === BAD_INPUT ? '' : text
}

export function railsDraftFrom(defaults: Defaults): RailsDraft {
  const draft = {} as RailsDraft
  for (const { key } of FIELDS) draft[key] = String(defaults[key])
  return draft
}

const blank = (text: string): boolean => text.trim() === ''

function problemOf(field: RailField, text: string): string | null {
  const value = blank(text) ? NaN : Number(text.trim())
  if (Number.isInteger(value) && value >= 1 && (field.max === undefined || value <= field.max)) return null
  const rule = field.max === undefined ? 'a whole number, 1 or more' : `a whole number from 1 to ${field.max}`
  return `"${field.label}" needs ${rule}.`
}

/** The first value the server would refuse, as one sentence that names the
 *  field — `null` when every one is valid. */
export function railsProblem(draft: RailsDraft): string | null {
  for (const field of FIELDS) {
    const problem = problemOf(field, draft[field.key])
    if (problem) return problem
  }
  return null
}

/** The draft as the server stores it. Call it only when `railsProblem`
 *  gives `null`. */
export function toRails(draft: RailsDraft): Pick<Defaults, RailKey> {
  const rails: Record<string, number> = {}
  for (const field of FIELDS) rails[field.key] = Number(draft[field.key].trim())
  return rails as Pick<Defaults, RailKey>
}
