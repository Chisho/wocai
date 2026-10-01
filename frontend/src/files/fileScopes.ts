import { parseRunPath } from '../runPath'

/**
 * The two scopes of the Files panel (SPEC §4). Inputs: the files that the
 * user brought into the project. Workflow: what the agents and the app use —
 * rules, scripts, scratch files, run records and the environment. A file in
 * another top-level folder does not show (R13).
 */
export type Scope = 'inputs' | 'workflow'

export const scopeRoots: Record<Scope, string[]> = {
  inputs: ['files'],
  workflow: ['agents', 'environment'],
}

export const SCOPE_LABELS: Record<Scope, string> = { inputs: 'Inputs', workflow: 'Workflow' }

/** The mark of each scope, and the name of its filter. */
export const MARK_LABELS: Record<Scope, string> = { inputs: 'Not on canvas', workflow: 'Not declared' }

/** The scope of `path`, or null for a path outside the two scopes. */
export function scopeOf(path: string): Scope | null {
  const head = path.split('/')[0]
  if (scopeRoots.inputs.includes(head)) return 'inputs'
  if (scopeRoots.workflow.includes(head)) return 'workflow'
  return null
}

export function isScopeRoot(path: string): boolean {
  return scopeRoots.inputs.includes(path) || scopeRoots.workflow.includes(path)
}

/**
 * True when an import can write into the folder `path` (R9): `files` and
 * its sub-folders, and the `workspace` or `workflow` folder of an agent and
 * their sub-folders. The server applies the same rule
 * (`assert_import_target`); this only disables Import where it would fail.
 */
export function canImportInto(path: string): boolean {
  const parts = path.split('/')
  if (parts.some((part) => part === '')) return false
  if (parts[0] === 'files') return true
  return parts.length >= 3 && parts[0] === 'agents' && (parts[2] === 'workspace' || parts[2] === 'workflow')
}

/**
 * True when a file of another project can be imported (R9): a file under
 * `files/`, under the `workspace/` of an agent, or in a run folder, but not
 * the `run.json` of a run. The server applies the same rule
 * (`assert_import_source`).
 */
export function isImportSource(path: string): boolean {
  const parts = path.split('/')
  if (parts.some((part) => part === '')) return false
  if (parts[0] === 'files') return parts.length >= 2
  if (parts[0] !== 'agents' || parts.length < 4) return false
  if (parts[2] === 'workspace') return true
  return parts[2] === 'runs' && parts.length >= 5 && parts[parts.length - 1] !== 'run.json'
}

/**
 * True for a run folder and for each path in it (`agents/<a>/runs/<r>/…`):
 * the record of a run. Its files open read-only. A user does not rename or
 * delete them one by one; the Runs panel deletes a run as a whole.
 */
export function isRecord(path: string): boolean {
  return parseRunPath(path) !== null
}

/** Each folder from the top of `folder` down to it, for the breadcrumb. */
export function crumbs(folder: string): { name: string; path: string }[] {
  const parts = folder.split('/').filter(Boolean)
  return parts.map((name, index) => ({ name, path: parts.slice(0, index + 1).join('/') }))
}
