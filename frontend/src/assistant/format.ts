import type { NodeView } from '../api/types'
import type { Step, TurnView } from '../api/assistantTypes'
import { hitRateLabel, spendLabel } from '../store/runStore'

/** One line per step, as the panel lists them while a turn works. */
export function stepLabel(step: Step): string {
  if (step.kind === 'tool_result') return `${step.is_error ? '✗' : '✓'} ${step.text}`
  return step.text
}

/** The collapsed face of a tool-call/tool-result card (TASK-057): the tool's
 *  name plus one word of outcome — expanding a card is what reveals the
 *  arguments or result text `stepLabel` already carries in full. */
export function toolCardSummary(step: Step): string {
  const name = step.tool ?? 'tool'
  return step.kind === 'tool_result' ? `${name} — ${step.is_error ? 'error' : 'ok'}` : name
}

export function turnStatusLabel(turn: TurnView): string {
  const head =
    turn.status === 'running' ? 'working'
    : turn.status === 'finished' ? 'done'
    : turn.status === 'failed' ? `failed: ${turn.reason ?? 'no reason recorded'}`
    : turn.status === 'interrupted' ? 'interrupted'
    : 'cancelled'
  const cached = hitRateLabel(turn.usage, turn.usage_known, turn.cache_reported)
  return (
    `${head} · ${turn.iterations} iterations · ${spendLabel(turn.usage, turn.usage_known)}` +
    (cached ? ` · ${cached}` : '')
  )
}

/** A turn may carry at most this many attachments (D11) — mirrors the
 *  backend's `ATTACHMENTS_CAP` (`assistant/service.py`), checked here too so
 *  the composer never lets the user build a request the server would refuse. */
export const ATTACHMENTS_CAP = 20

/** What the composer says when attaching `adding` more paths would cross the
 *  cap given `current` already held — `null` when it would not. */
export function attachmentCapMessage(current: number, adding: number): string | null {
  if (current >= ATTACHMENTS_CAP) {
    return `A turn may carry at most ${ATTACHMENTS_CAP} attachments.`
  }
  if (current + adding > ATTACHMENTS_CAP) {
    const room = ATTACHMENTS_CAP - current
    return `A turn may carry at most ${ATTACHMENTS_CAP} attachments; only ${room} of ${adding} were added.`
  }
  return null
}

/** What the composer says when uploading `adding` new files would cross the
 *  cap given `current` already attached (fix round 1, Important 2) — `null`
 *  when the whole batch fits. Unlike `attachmentCapMessage` (which describes
 *  `addAttachments`' slice-to-what-fits behavior for a path that costs
 *  nothing to attach), this always refuses the *whole* batch — an upload
 *  writes to disk, creates a canvas node and a history entry per file, so a
 *  partial import would still have done all of that for a file the turn was
 *  never going to carry — and the message says so, never "N were added". */
export function uploadCapMessage(current: number, adding: number): string | null {
  if (current + adding <= ATTACHMENTS_CAP) return null
  return `A turn may carry at most ${ATTACHMENTS_CAP} attachments (${current} already attached); ` +
    `none of these ${adding} were uploaded.`
}

/** Store-owned at the project root (`canvas.json`, its write-temp file,
 *  `history/`, `assistant/`) — never a sane thing to attach to a turn, and
 *  showing them in the attach picker only invites confusion (fix round 1,
 *  Minor). A folder or file by one of these names anywhere else in the tree
 *  is not store-owned and is left alone; this only ever filters the root. */
const STORE_OWNED_AT_ROOT: ReadonlySet<string> = new Set([
  'canvas.json',
  '.canvas.json.tmp',
  'history',
  'assistant',
])

/** The attach picker's listing for `dir`, with the project's own internals
 *  hidden at the root. */
export function visibleAttachEntries(dir: string, entries: string[]): string[] {
  if (dir !== '') return entries
  return entries.filter((entry) => !STORE_OWNED_AT_ROOT.has(entry.endsWith('/') ? entry.slice(0, -1) : entry))
}

/** The paths of the Input nodes `after` holds that `beforeIds` did not (D11):
 *  what an OS-file upload through the composer just added, so it can be
 *  attached by path. Diffs by node id, never by name — `ImportFiles` renames
 *  a file on a `files/` collision, but every node it creates gets a fresh id
 *  (`store/commands/files.py`), so an id absent from `beforeIds` is always a
 *  node this exact upload just created. */
export function newlyImportedPaths(beforeIds: ReadonlySet<string>, after: NodeView[]): string[] {
  return after.filter((node) => node.type === 'input' && !beforeIds.has(node.id)).map((node) => node.path)
}
