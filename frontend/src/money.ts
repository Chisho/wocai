import type { ModelView, Prices, Usage } from './api/runTypes'

const MILLION = 1_000_000

/**
 * What a usage costs in USD (R3), or null when the model entry has no
 * prices. The panels calculate it when they show it; nothing stores it. A
 * cached prompt token costs the cached price (the input price when the entry
 * has none); every other prompt token costs the input price.
 */
export function costOf(
  usage: { prompt_tokens: number; completion_tokens: number; cached_tokens: number },
  prices: Prices | null,
): number | null {
  if (!prices) return null
  const cached = Math.min(usage.cached_tokens, usage.prompt_tokens)
  const fresh = usage.prompt_tokens - cached
  const cachedPrice = prices.cached_input ?? prices.input
  return (fresh * prices.input + cached * cachedPrice + usage.completion_tokens * prices.output) / MILLION
}

/** "—" with no cost, "$0.118" under one dollar, "$12.50" from one dollar. */
export function formatCost(usd: number | null): string {
  if (usd === null) return '—'
  return `$${usd.toFixed(usd < 1 ? 3 : 2)}`
}

/** The prices of the model entry `label`, or null (no such entry, no prices). */
export function pricesFor(models: ModelView[], label: string | null | undefined): Prices | null {
  if (!label) return null
  return models.find((model) => model.label === label)?.prices ?? null
}

/** The cost as a panel shows it: a dash when the provider gave no usage,
 *  because a cost of $0.000 there would not be true. */
export function costLabel(usage: Usage, usageKnown: boolean, prices: Prices | null): string {
  return formatCost(usageKnown ? costOf(usage, prices) : null)
}
