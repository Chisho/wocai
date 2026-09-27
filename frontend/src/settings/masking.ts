import type { Masking } from '../api/runTypes'

/**
 * The Masking block of Settings while it is edited (Phase 8D, R12). The
 * numbers are strings, so a half-typed or blank field stays visible as it
 * is and `maskingProblem` can name it, instead of turning into 0 or NaN.
 */
export interface MaskingDraft {
  enabled: boolean
  triggerRatio: string
  keepRecent: string
  minClearTokens: string
}

/** The ratio range the form accepts. The server takes (0, 0.95]; below
 *  0.05, masking would clear on almost every call and break the cache. */
export const TRIGGER_MIN = 0.05
export const TRIGGER_MAX = 0.95

export function maskingDraftFrom(masking: Masking): MaskingDraft {
  return {
    enabled: masking.enabled,
    triggerRatio: String(masking.trigger_ratio),
    keepRecent: String(masking.keep_recent),
    minClearTokens: String(masking.min_clear_tokens),
  }
}

const number = (text: string): number => (text.trim() === '' ? NaN : Number(text.trim()))

/** The first value the server would refuse, as one sentence — `null` when
 *  the draft is valid. Checked also when masking is off: app.json keeps the
 *  numbers, and a saved document must stay valid. */
export function maskingProblem(draft: MaskingDraft): string | null {
  const ratio = number(draft.triggerRatio)
  if (!(ratio >= TRIGGER_MIN && ratio <= TRIGGER_MAX)) {
    return `"Clear when the context is this full" must be between ${TRIGGER_MIN} and ${TRIGGER_MAX}.`
  }
  const keep = number(draft.keepRecent)
  if (!Number.isInteger(keep) || keep < 1) {
    return '"Keep the last N results" must be a whole number, at least 1.'
  }
  const tokens = number(draft.minClearTokens)
  if (!Number.isInteger(tokens) || tokens < 0) {
    return '"Clear only when at least this many tokens can go" must be a whole number, 0 or more.'
  }
  return null
}

/** The draft as the server stores it. Call it only when `maskingProblem`
 *  gives `null`. */
export function toMasking(draft: MaskingDraft): Masking {
  return {
    enabled: draft.enabled,
    trigger_ratio: number(draft.triggerRatio),
    keep_recent: number(draft.keepRecent),
    min_clear_tokens: number(draft.minClearTokens),
  }
}
