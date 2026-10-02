import { describe, expect, it } from 'vitest'

import type { ModelView } from './api/runTypes'
import { costLabel, costOf, formatCost, pricesFor } from './money'

const usage = { prompt_tokens: 1_000_000, completion_tokens: 100_000, cached_tokens: 500_000 }

describe('money (R3)', () => {
  it('prices the fresh and the cached prompt tokens and the completion tokens', () => {
    // 0.5 M fresh at $1, 0.5 M cached at $0.10, 0.1 M out at $2.
    expect(costOf(usage, { input: 1, cached_input: 0.1, output: 2 })).toBeCloseTo(0.75, 10)
  })

  it('uses the input price for cached tokens when the entry has no cached price', () => {
    expect(costOf(usage, { input: 1, cached_input: null, output: 2 })).toBeCloseTo(1.2, 10)
  })

  it('has no cost without prices', () => {
    expect(costOf(usage, null)).toBeNull()
  })

  it('formats a cost: three decimals under one dollar, two from one dollar, a dash for none', () => {
    expect(formatCost(null)).toBe('—')
    expect(formatCost(0.1184)).toBe('$0.118')
    expect(formatCost(1)).toBe('$1.00')
    expect(formatCost(12.5)).toBe('$12.50')
  })

  it('finds the prices of a model entry, and shows a dash when the usage is not known', () => {
    const models = [{ label: 'm', prices: { input: 1, cached_input: null, output: 2 } } as ModelView]
    expect(pricesFor(models, 'm')).toEqual({ input: 1, cached_input: null, output: 2 })
    expect(pricesFor(models, 'other')).toBeNull()
    expect(costLabel(usage, false, pricesFor(models, 'm'))).toBe('—')
  })
})
