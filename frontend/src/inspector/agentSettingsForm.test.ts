import { describe, expect, it } from 'vitest'

import { modelPatch, parseTimeLimit, timeLimitPatch } from './agentSettingsForm'

describe('modelPatch', () => {
  it('sends only the model', () => {
    const patch = modelPatch('claude-sonnet-4.5')
    expect(patch).toEqual({ model: 'claude-sonnet-4.5' })
    expect(Object.keys(patch)).toEqual(['model'])
  })

  it('clears the model with null, not an empty string', () => {
    expect(modelPatch(null)).toEqual({ model: null })
  })
})

describe('timeLimitPatch', () => {
  it('sends only the time limit', () => {
    expect(timeLimitPatch(30)).toEqual({ time_limit_minutes: 30 })
    expect(Object.keys(timeLimitPatch(null))).toEqual(['time_limit_minutes'])
  })
})

describe('parseTimeLimit', () => {
  it('takes a whole number from 1 to 600, and a blank field as the app default', () => {
    expect(parseTimeLimit(' 45 ')).toBe(45)
    expect(parseTimeLimit('1')).toBe(1)
    expect(parseTimeLimit('600')).toBe(600)
    expect(parseTimeLimit('  ')).toBeNull()
  })

  it('refuses 0, 601, a fraction and text', () => {
    for (const raw of ['0', '601', '2.5', 'ten', '-3']) expect(parseTimeLimit(raw)).toBe('invalid')
  })
})
