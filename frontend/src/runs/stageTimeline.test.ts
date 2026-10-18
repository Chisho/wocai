import { describe, expect, it } from 'vitest'

import type { RunView, StageState } from '../api/runTypes'
import { hardStop, stageGlyph, stageDuration } from './stageTimeline'

const stage = (over: Partial<StageState>): StageState => ({
  folder: '10-extract',
  status: 'pending',
  attempts: 1,
  started_at: null,
  finished_at: null,
  iterations: 0,
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  attempt_cache_reported: false,
  masking: [],
  compactions: [],
  attempt_iterations: 0,
  attempt_usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  outputs: [],
  reason: null,
  ended_by: null,
  ...over,
})

const run = { budget: { stage_token_budget: 200_000, max_iterations: 40 } } as RunView

describe('hardStop', () => {
  it('names the budget rail with both numbers', () => {
    const s = stage({ status: 'failed', ended_by: 'budget', usage: { prompt_tokens: 201_000, completion_tokens: 340, cached_tokens: 0 } })
    expect(hardStop(s, run)).toBe(
      'Hard stop — this stage used 201,340 of 200,000 tokens (its budget). Raise the budget in the agent’s settings, then resume.',
    )
  })
  it('names the iteration rail', () => {
    const s = stage({ status: 'failed', ended_by: 'iterations', iterations: 40 })
    expect(hardStop(s, run)).toBe(
      'Hard stop — this stage made 40 of 40 model calls (its limit). Raise the limit in the agent’s settings, then resume.',
    )
  })
  it('is null for every other ending', () => {
    expect(hardStop(stage({ status: 'failed', ended_by: 'fail_stage' }), run)).toBeNull()
    expect(hardStop(stage({ status: 'finished', ended_by: 'finish_stage' }), run)).toBeNull()
  })
  it('does not invent a denominator when the run has no budget record', () => {
    const s = stage({ status: 'failed', ended_by: 'budget', usage: { prompt_tokens: 5, completion_tokens: 5, cached_tokens: 0 } })
    expect(hardStop(s, { budget: null } as RunView)).toBe(
      'Hard stop — this stage used 10 tokens and reached its budget. Raise the budget in the agent’s settings, then resume.',
    )
  })
})

describe('stageGlyph', () => {
  it('has one glyph per status', () => {
    for (const status of ['pending', 'running', 'finished', 'failed', 'skipped', 'cancelled', 'interrupted'] as const) {
      expect(stageGlyph(status)).not.toBe('')
    }
  })
})

describe('stageDuration', () => {
  it('formats a finished stage from its timestamps', () => {
    expect(stageDuration(stage({ started_at: '2026-09-18T10:00:00Z', finished_at: '2026-09-18T10:01:05Z' }), 0)).toBe('1m 05s')
  })
  it('uses now for a running stage', () => {
    const now = Date.parse('2026-09-18T10:00:30Z')
    expect(stageDuration(stage({ status: 'running', started_at: '2026-09-18T10:00:00Z' }), now)).toBe('30s')
  })
  it('is empty before a stage starts', () => {
    expect(stageDuration(stage({}), 0)).toBe('')
  })
})
