import type { Author } from '../api/types'
import type { HistoryEntryView } from '../api/historyTypes'

export function authorLabel(author: Author): string {
  switch (author.kind) {
    case 'user':
      return 'You'
    case 'assistant':
      return `Assistant · turn ${author.id}`
    case 'agent_run':
      // The log that a run start's install writes (Phase 8C) is an entry of
      // no run of its own: the backend names it `environment-install`.
      return author.id === 'environment-install' ? 'Environment install' : `Run ${author.id}`
    case 'disk_edit':
      return author.id === 'startup' ? 'Edited while the app was off' : 'Edited on disk'
    default:
      return author.kind
  }
}

/**
 * One `during_runs` entry ("agent/run-id", BUG-028 — a bare run id is
 * unique only within its agent, so two agents live in the same second are
 * otherwise indistinguishable) as a phrase naming both. A value with no
 * slash is shown as itself: a history log a hand edit or an older build
 * left with a bare id is still read, never hidden for not matching.
 */
export function duringRunLabel(id: string): string {
  const slash = id.indexOf('/')
  return slash < 0 ? `run ${id}` : `${id.slice(0, slash)}'s run ${id.slice(slash + 1)}`
}

/**
 * "wrote agents/x/soul.md (You)" — the button tooltip and the row title.
 * A disk edit made while a run was live says so (BUG-020: a script's write
 * outside its workspace looks like an editor's) — naming the agent as well
 * as the run (BUG-028). A partial entry's failure is already in its
 * `summary` (BUG-014), so it is not repeated here.
 */
export function entryLabel(entry: HistoryEntryView): string {
  const during =
    entry.during_runs.length > 0
      ? ` — while ${entry.during_runs.map(duringRunLabel).join(', ')} was running`
      : ''
  return `${entry.summary} (${authorLabel(entry.author)})${during}`
}
