import { describe, expect, it } from 'vitest'

import type { Masking } from '../api/runTypes'
import { maskingDraftFrom, maskingProblem, toMasking, type MaskingDraft } from './masking'

const STORED: Masking = { enabled: true, trigger_ratio: 0.6, keep_recent: 5, min_clear_tokens: 20_000 }

const draft = (overrides: Partial<MaskingDraft> = {}): MaskingDraft => ({
  ...maskingDraftFrom(STORED),
  ...overrides,
})

describe('the masking draft', () => {
  it('round-trips the stored settings unchanged', () => {
    expect(maskingProblem(maskingDraftFrom(STORED))).toBeNull()
    expect(toMasking(maskingDraftFrom(STORED))).toEqual(STORED)
  })

  it('holds the numbers as strings while they are edited', () => {
    expect(maskingDraftFrom(STORED)).toEqual({
      enabled: true,
      triggerRatio: '0.6',
      keepRecent: '5',
      minClearTokens: '20000',
    })
  })

  it('sends numbers, not strings, and keeps the switch', () => {
    expect(toMasking(draft({ enabled: false, triggerRatio: ' 0.75 ', keepRecent: '8', minClearTokens: '0' }))).toEqual({
      enabled: false,
      trigger_ratio: 0.75,
      keep_recent: 8,
      min_clear_tokens: 0,
    })
  })

  it('accepts the ratio range the server accepts: above 0, at most 0.95', () => {
    for (const value of ['0.01', '0.04', '0.05', '0.95']) {
      expect(maskingProblem(draft({ triggerRatio: value }))).toBeNull()
    }
  })

  it.each(['0', '-0.1', '0.96', '1', '', 'full'])('refuses the ratio %j', (value) => {
    expect(maskingProblem(draft({ triggerRatio: value }))).toMatch(/above 0 and at most 0\.95/)
  })

  it.each(['0', '-1', '2.5', '', 'few'])('refuses %j results to keep', (value) => {
    expect(maskingProblem(draft({ keepRecent: value }))).toMatch(/at least 1/)
  })

  it.each(['-1', '0.5', '', 'many'])('refuses %j tokens to clear', (value) => {
    expect(maskingProblem(draft({ minClearTokens: value }))).toMatch(/0 or more/)
  })

  it('checks the numbers also when masking is off, so a saved document is always valid', () => {
    expect(maskingProblem(draft({ enabled: false, keepRecent: '0' }))).not.toBeNull()
  })
})
