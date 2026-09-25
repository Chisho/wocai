import { ApiError } from './client'

/**
 * The whole of what the server said about a refusal, for a toast or an
 * inline message: the envelope's `message`, plus its `detail` when there is
 * one — the server sends it when the message alone is not actionable (which
 * agents still reference a model, which upstream file must be produced
 * first, which field of a template it refused). Anything that is not an
 * `Error` at all gets `fallback`.
 */
export function errorMessage(failure: unknown, fallback = 'Something went wrong'): string {
  if (failure instanceof ApiError && failure.detail) return `${failure.message} — ${failure.detail}`
  return failure instanceof Error ? failure.message : fallback
}
