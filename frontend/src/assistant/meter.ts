/** From this share of the context window the meter is amber (R6). */
export const AMBER_SHARE = 0.8

export type MeterState =
  | { kind: 'none' }
  | { kind: 'count'; tokens: number }
  | { kind: 'share'; tokens: number; share: number; amber: boolean }

/**
 * R6: `contextTokens` is the `prompt_tokens` of the last request of the last
 * turn; `window` is the `context_window` of the model. With no tokens:
 * nothing. With no window: the count only, no ring and no amber.
 */
export function meterState(contextTokens: number | null, window: number | null): MeterState {
  if (contextTokens === null) return { kind: 'none' }
  if (window === null || window <= 0) return { kind: 'count', tokens: contextTokens }
  const share = contextTokens / window
  return { kind: 'share', tokens: contextTokens, share, amber: share >= AMBER_SHARE }
}
