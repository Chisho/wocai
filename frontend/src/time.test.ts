import { describe, expect, it } from 'vitest'

import { formatClock, formatDateTime, formatDay, formatDuration, formatWhen } from './time'

// Local times, so the tests do not depend on the time zone of the machine.
const at = (y: number, m: number, d: number, h = 0, min = 0, s = 0) => new Date(y, m - 1, d, h, min, s)
const now = at(2026, 10, 1, 15, 30)

describe('time', () => {
  it('formatClock gives hours, minutes and seconds', () => {
    expect(formatClock(at(2026, 10, 1, 9, 5, 7).toISOString())).toBe('09:05:07')
    expect(formatClock('not a time')).toBe('')
  })

  it('formatDay says Today, Yesterday, or the date', () => {
    expect(formatDay(at(2026, 10, 1, 8).toISOString(), now)).toBe('Today')
    expect(formatDay(at(2026, 9, 30, 17, 48).toISOString(), now)).toBe('Yesterday')
    expect(formatDay(at(2026, 9, 12).toISOString(), now)).toBe('12 Sep')
    expect(formatDay(at(2025, 9, 12).toISOString(), now)).toBe('12 Sep 2025')
  })

  it('formatWhen adds the time today and yesterday', () => {
    expect(formatWhen(at(2026, 10, 1, 10, 42).toISOString(), now)).toBe('10:42')
    expect(formatWhen(at(2026, 9, 30, 17, 48).toISOString(), now)).toBe('Yesterday 17:48')
    expect(formatWhen(at(2026, 9, 12, 17, 48).toISOString(), now)).toBe('12 Sep')
  })

  it('formatDateTime gives the day and the time, with the year only in another year', () => {
    expect(formatDateTime(at(2026, 10, 1, 9, 5).toISOString(), now)).toBe('1 Oct 09:05')
    expect(formatDateTime(at(2026, 9, 30, 17, 48).toISOString(), now)).toBe('30 Sep 17:48')
    expect(formatDateTime(at(2025, 10, 24, 9, 15).toISOString(), now)).toBe('24 Oct 2025 09:15')
    expect(formatDateTime(at(2026, 10, 1, 0, 0).toISOString(), now)).toBe('1 Oct 00:00')
    expect(formatDateTime('not a time', now)).toBe('')
  })

  it('formatDuration gives seconds, then minutes, then hours', () => {
    expect(formatDuration(-5)).toBe('0 s')
    expect(formatDuration(12_400)).toBe('12 s')
    expect(formatDuration(65_000)).toBe('1 min')
    expect(formatDuration(3_600_000)).toBe('1 h')
    expect(formatDuration(3_900_000)).toBe('1 h 5 min')
  })
})
