import { describe, expect, it } from 'vitest'

import type { RunView, StageCompaction, StageState } from '../api/runTypes'
import { compactionFailureWords, compactionSummary, hardStop, stageGlyph, stageDuration } from './stageTimeline'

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

const compaction = (over: Partial<StageCompaction>): StageCompaction => ({
  attempt: 1,
  iteration: 6,
  trigger: 'estimate',
  messages: 42,
  span_tokens: 9_000,
  summary_tokens: 1_800,
  usage: { prompt_tokens: 9_100, completion_tokens: 1_800, cached_tokens: 0 },
  usage_reported: true,
  cache_reported: false,
  outcome: 'done',
  failure: null,
  ...over,
})

describe('compactionFailureWords', () => {
  it('gives the words of the backend for each code', () => {
    expect(compactionFailureWords('model_error:rate_limit')).toBe('the summary call failed (rate_limit)')
    expect(compactionFailureWords('cut')).toBe('the summary was cut at the output limit')
    expect(compactionFailureWords('stopped')).toBe('the provider stopped the summary call')
    expect(compactionFailureWords('empty')).toBe('the summary was empty')
    expect(compactionFailureWords('too_long')).toBe('the summary was longer than half of the messages that it replaces')
  })
})

describe('compactionSummary', () => {
  it('counts the done compactions of a stage and names the failures in the title', () => {
    const summary = compactionSummary(
      stage({
        compactions: [
          compaction({}),
          compaction({ messages: 10, summary_tokens: 1_200 }),
          compaction({ outcome: 'failed', failure: 'empty', summary_tokens: 0 }),
          compaction({ outcome: 'failed', failure: 'cut', summary_tokens: 0 }),
        ],
      }),
    )
    expect(summary).toEqual({
      text: 'Compacted 2×',
      title:
        '2 summaries replaced 52 messages, about 3,000 summary tokens in all. 2 failed: the summary was empty; the summary was cut at the output limit.',
    })
  })

  it('uses the singular for one summary, and one failure', () => {
    const summary = compactionSummary(
      stage({ compactions: [compaction({ messages: 1, summary_tokens: 1 }), compaction({ outcome: 'failed', failure: 'stopped' })] }),
    )
    expect(summary?.title).toBe('1 summary replaced 1 message, about 1 summary token in all. 1 failed: the provider stopped the summary call.')
  })

  it('says "Compaction failed" when every compaction failed, and nothing with none', () => {
    const failed = compactionSummary(stage({ compactions: [compaction({ outcome: 'failed', failure: 'model_error:timeout' })] }))
    expect(failed?.text).toBe('Compaction failed')
    expect(failed?.title).toBe('1 failed: the summary call failed (timeout).')
    expect(compactionSummary(stage({}))).toBeNull()
  })
})
