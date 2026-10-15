import type { AppSettings } from '../api/runTypes'

type Defaults = AppSettings['defaults']

export type RunRailKey =
  | 'stage_token_budget'
  | 'max_iterations'
  | 'script_timeout_s'
  | 'script_memory_cap_mb'
  | 'script_output_cap_bytes'

export type HistoryKey =
  | 'history_max_entries'
  | 'history_max_bytes'
  | 'history_blob_cap_bytes'
  | 'history_mirror_cap_bytes'

export type RailKey = RunRailKey | HistoryKey

export interface RailField<Key extends RailKey = RailKey> {
  key: Key
  label: string
  hint: string
  /** The lowest value the server accepts (`Defaults` in `store/config.py`):
   *  0 for the script memory cap, 1 for every other rail. */
  min: 0 | 1
  /** A blank field is "no limit" and is stored as null. Only the two loop rails. */
  optional?: boolean
}

export const RUN_FIELDS: readonly RailField<RunRailKey>[] = [
  {
    key: 'stage_token_budget',
    label: 'Stage token budget',
    hint: 'The prompt and completion tokens one stage can use before the run stops. Blank: no limit.',
    min: 1,
    optional: true,
  },
  {
    key: 'max_iterations',
    label: 'Max loop iterations',
    hint: 'The model calls one stage can make before the run stops. Blank: no limit.',
    min: 1,
    optional: true,
  },
  { key: 'script_timeout_s', label: 'Script timeout (s)', hint: 'For each script run.', min: 1 },
  { key: 'script_memory_cap_mb', label: 'Script memory cap (MB)', hint: 'For each script run. 0: no cap.', min: 0 },
  {
    key: 'script_output_cap_bytes',
    label: 'Script output cap (bytes)',
    hint: 'How much stdout and stderr goes back to the loop.',
    min: 1,
  },
]

export const HISTORY_FIELDS: readonly RailField<HistoryKey>[] = [
  { key: 'history_max_entries', label: 'Max entries', hint: 'The entries a project keeps. The oldest go first.', min: 1 },
  {
    key: 'history_max_bytes',
    label: 'Max content (bytes)',
    hint: 'The file contents the history of a project keeps, in total.',
    min: 1,
  },
  {
    key: 'history_blob_cap_bytes',
    label: 'Per-file capture cap (bytes)',
    hint: 'A larger file is recorded without its content: you cannot undo its change.',
    min: 1,
  },
  {
    key: 'history_mirror_cap_bytes',
    label: 'Per-file watcher cap (bytes)',
    hint: 'The file watcher keeps no copy of a larger file.',
    min: 1,
  },
]

const FIELDS: readonly RailField[] = [...RUN_FIELDS, ...HISTORY_FIELDS]

/**
 * The rails of Run defaults and History while they are edited. The numbers
 * are strings, so a blank or half-typed field stays visible as it is and
 * `railsProblem` can name it, instead of turning into 0 (`Number('')`).
 */
export type RailsDraft = Record<RailKey, string>

/** What the draft holds for text a number field cannot take ("1e"): the field
 *  reports it as '' with `validity.badInput`, which must not read as blank
 *  ("no limit"). The field itself shows '' (`railText`). */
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
  for (const { key } of FIELDS) draft[key] = String(defaults[key] ?? '')
  return draft
}

const blank = (text: string): boolean => text.trim() === ''

function problemOf(field: RailField, text: string): string | null {
  if (field.optional && blank(text)) return null
  const value = blank(text) ? NaN : Number(text.trim())
  if (Number.isInteger(value) && value >= field.min) return null
  const rule = `needs a whole number, ${field.min} or more`
  return `"${field.label}" ${rule}${field.optional ? ', or no value for no limit' : ''}.`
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
  const rails: Record<string, number | null> = {}
  for (const field of FIELDS) {
    rails[field.key] = field.optional && blank(draft[field.key]) ? null : Number(draft[field.key].trim())
  }
  return rails as Pick<Defaults, RailKey>
}
