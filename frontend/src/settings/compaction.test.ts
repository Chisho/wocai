import { describe, expect, it } from 'vitest'

import type { Compaction } from '../api/runTypes'
import { COMPACTION_MAX_PER_ATTEMPT, compactionDraftFrom, compactionProblem, toCompaction, type CompactionDraft } from './compaction'

const STORED: Compaction = { enabled: true, trigger_ratio: 0.8, keep_recent: 4, max_per_attempt: 3 }

const draft = (overrides: Partial<CompactionDraft> = {}): CompactionDraft => ({
  ...compactionDraftFrom(STORED),
  ...overrides,
})

describe('the compaction draft', () => {
  it('round-trips the stored compaction settings', () => {
    expect(compactionDraftFrom(STORED)).toEqual({
      enabled: true,
      triggerRatio: '0.8',
      keepRecent: '4',
      maxPerAttempt: '3',
    })
    expect(compactionProblem(compactionDraftFrom(STORED), '0.6')).toBeNull()
    expect(toCompaction(compactionDraftFrom(STORED))).toEqual(STORED)
  })

  it('sends numbers, not strings, and keeps the switch', () => {
    expect(toCompaction(draft({ enabled: false, triggerRatio: ' 0.9 ', keepRecent: '2', maxPerAttempt: '20' }))).toEqual({
      enabled: false,
      trigger_ratio: 0.9,
      keep_recent: 2,
      max_per_attempt: 20,
    })
    expect(COMPACTION_MAX_PER_ATTEMPT).toBe(20)
  })

  it.each(['0', '0.96', '', 'x'])('refuses a trigger of %j', (value) => {
    expect(compactionProblem(draft({ triggerRatio: value }), '0.6')).toBe(
      '"Summarize when the context is this full" must be above 0 and at most 0.95.',
    )
  })

  it('refuses a compaction trigger below the masking trigger and names both fields', () => {
    expect(compactionProblem(draft({ triggerRatio: '0.7' }), '0.75')).toBe(
      '"Summarize when the context is this full" must be at least "Clear when the context is this full" (0.75).',
    )
    expect(compactionProblem(draft({ triggerRatio: '0.75' }), '0.75')).toBeNull()
  })

  it('does not compare with a masking trigger that is not a number: masking names that one', () => {
    expect(compactionProblem(draft(), '')).toBeNull()
  })

  it.each(['0', '-1', '1.5', '', 'few'])('refuses %j steps to keep', (value) => {
    expect(compactionProblem(draft({ keepRecent: value }), '0.6')).toBe(
      '"Keep the last N steps" must be a whole number, at least 1.',
    )
  })

  it.each(['0', '21', '1.5', '', 'many'])('refuses %j summaries per attempt', (value) => {
    expect(compactionProblem(draft({ maxPerAttempt: value }), '0.6')).toBe(
      '"At most N summaries per stage attempt or turn" must be a whole number from 1 to 20.',
    )
  })

  it('checks the numbers also when compaction is off', () => {
    expect(compactionProblem(draft({ enabled: false, keepRecent: '0' }), '0.6')).not.toBeNull()
    expect(compactionProblem(draft({ enabled: false, triggerRatio: '0.5' }), '0.6')).not.toBeNull()
  })
})
