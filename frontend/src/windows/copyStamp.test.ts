import { describe, expect, it } from 'vitest'

import { localStamp } from './copyStamp'

describe('localStamp', () => {
  it('makes the stamp from the local time', () => {
    expect(localStamp(new Date(2026, 9, 25, 14, 32))).toBe('2026-10-25-1432')
  })

  it('pads month, day, hour and minute', () => {
    expect(localStamp(new Date(2026, 0, 5, 3, 7))).toBe('2026-01-05-0307')
  })
})
