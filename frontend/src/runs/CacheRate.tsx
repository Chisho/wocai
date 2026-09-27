import type { Usage } from '../api/runTypes'
import { hitRateLabel } from '../store/runStore'

/**
 * The cache hit rate beside a spend ("82% cached"), or nothing at all when
 * `hitRateLabel` says the rate is not known. The title gives the two counts
 * and says why the percent can be low: a call that reports no cache field
 * counts as not cached.
 */
export function CacheRate({
  usage,
  usageKnown,
  cacheReported,
}: {
  usage: Usage
  usageKnown: boolean
  cacheReported: boolean
}) {
  const label = hitRateLabel(usage, usageKnown, cacheReported)
  if (!label) return null
  return (
    <span
      className="cache-rate"
      title={
        `${usage.cached_tokens.toLocaleString()} of ${usage.prompt_tokens.toLocaleString()} prompt tokens ` +
        'came from the provider’s cache. A call that reports no cache counts as not cached.'
      }
    >
      {label}
    </span>
  )
}
