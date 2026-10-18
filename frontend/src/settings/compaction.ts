import type { Compaction } from '../api/runTypes'
import { TRIGGER_MAX } from './masking'

/**
 * The Compaction block of Settings while it is edited (Pass 7). The numbers
 * are strings, as in `masking.ts`, so a half-typed or blank field stays
 * visible as it is and `compactionProblem` can name it.
 */
export interface CompactionDraft {
  enabled: boolean
  triggerRatio: string
  keepRecent: string
  maxPerAttempt: string
}

/** The highest number of summaries for one stage attempt or turn that the
 *  server accepts. */
export const COMPACTION_MAX_PER_ATTEMPT = 20

export function compactionDraftFrom(compaction: Compaction): CompactionDraft {
  return {
    enabled: compaction.enabled,
    triggerRatio: String(compaction.trigger_ratio),
    keepRecent: String(compaction.keep_recent),
    maxPerAttempt: String(compaction.max_per_attempt),
  }
}

const number = (text: string): number => (text.trim() === '' ? NaN : Number(text.trim()))

/** The first value the server would refuse, as one sentence — `null` when
 *  the draft is valid. Checked also when compaction is off: app.json keeps
 *  the numbers, and a saved document must stay valid. The server checks the
 *  cross-field rule only at save, so a document on disk can break it: this
 *  check shows it, and the user fixes it. `maskingRatio` is the text of the
 *  Masking trigger; when it is not a number, the Masking check names it. */
export function compactionProblem(draft: CompactionDraft, maskingRatio: string): string | null {
  const ratio = number(draft.triggerRatio)
  if (!(ratio > 0 && ratio <= TRIGGER_MAX)) {
    return `"Summarize when the context is this full" must be above 0 and at most ${TRIGGER_MAX}.`
  }
  const masking = number(maskingRatio)
  if (!Number.isNaN(masking) && ratio < masking) {
    return `"Summarize when the context is this full" must be at least "Clear when the context is this full" (${maskingRatio.trim()}).`
  }
  const keep = number(draft.keepRecent)
  if (!Number.isInteger(keep) || keep < 1) {
    return '"Keep the last N steps" must be a whole number, at least 1.'
  }
  const perAttempt = number(draft.maxPerAttempt)
  if (!Number.isInteger(perAttempt) || perAttempt < 1 || perAttempt > COMPACTION_MAX_PER_ATTEMPT) {
    return `"At most N summaries per stage attempt or turn" must be a whole number from 1 to ${COMPACTION_MAX_PER_ATTEMPT}.`
  }
  return null
}

/** The draft as the server stores it. Call it only when `compactionProblem`
 *  gives `null`. */
export function toCompaction(draft: CompactionDraft): Compaction {
  return {
    enabled: draft.enabled,
    trigger_ratio: number(draft.triggerRatio),
    keep_recent: number(draft.keepRecent),
    max_per_attempt: number(draft.maxPerAttempt),
  }
}
