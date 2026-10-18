import type { NodeView } from '../api/types'
import type { Step, TurnView } from '../api/assistantTypes'
import type { CompactionRecord, Prices } from '../api/runTypes'
import { costLabel } from '../money'
import { hitRateLabel } from '../store/runStore'
import { formatDuration } from '../time'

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

/** "950", "2.1k", "18k". */
export function formatTokens(count: number): string {
  if (count < 1_000) return String(count)
  if (count < 10_000) return `${(count / 1_000).toFixed(1)}k`
  return `${Math.round(count / 1_000)}k`
}

/** The meter's line for a turn that compacted: the done compactions only,
 *  `null` at 0 (a failed one changed nothing in the request). */
export function compactedLabel(compactions: CompactionRecord[]): string | null {
  const done = compactions.filter((record) => record.outcome === 'done').length
  return done > 0 ? `Compacted ${done}× in this turn` : null
}

export type FooterTone = 'done' | 'failed' | 'stopped'

/**
 * The one line of a turn that ended (WorkingIndicator.md "Done"): the time,
 * the tokens, the cache hit rate (only when it is known, R13 of Phase 8D)
 * and the cost. A failed or stopped turn says so first.
 */
export function footerLine(turn: TurnView, prices: Prices | null): { tone: FooterTone; text: string } {
  const took = turn.finished_at ? formatDuration(Date.parse(turn.finished_at) - Date.parse(turn.created_at)) : null
  const total = turn.usage.prompt_tokens + turn.usage.completion_tokens
  const facts = [
    turn.usage_known ? `${total.toLocaleString('en-US')} tokens` : 'tokens unknown',
    hitRateLabel(turn.usage, turn.usage_known, turn.cache_reported),
    costLabel(turn.usage, turn.usage_known, prices),
  ].filter((fact): fact is string => fact !== null)
  const after = took ? ` after ${took}` : ''
  switch (turn.status) {
    case 'failed':
      return { tone: 'failed', text: [`Failed${after}: ${turn.reason ?? 'no reason recorded'}`, ...facts].join(' · ') }
    case 'cancelled':
      return { tone: 'stopped', text: [`Stopped${after}`, ...facts].join(' · ') }
    case 'interrupted':
      return { tone: 'stopped', text: [`Interrupted${after}: the backend stopped`, ...facts].join(' · ') }
    default:
      return { tone: 'done', text: [...(took ? [took] : []), ...facts].join(' · ') }
  }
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

/** The paths of the Input nodes `after` holds that `beforeIds` did not (D11):
 *  what an OS-file upload through the composer just added, so it can be
 *  attached by path. Diffs by node id, never by name — `ImportFiles` renames
 *  a file on a `files/` collision, but every node it creates gets a fresh id
 *  (`store/commands/files.py`), so an id absent from `beforeIds` is always a
 *  node this exact upload just created. */
export function newlyImportedPaths(beforeIds: ReadonlySet<string>, after: NodeView[]): string[] {
  return after.filter((node) => node.type === 'input' && !beforeIds.has(node.id)).map((node) => node.path)
}
