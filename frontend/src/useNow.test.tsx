import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { useNow } from './useNow'

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(2026, 9, 1, 12, 0, 0))
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

it('reads the time again at once when it becomes active', () => {
  const { result, rerender } = renderHook(({ active }) => useNow(30_000, active), { initialProps: { active: false } })
  const mounted = result.current
  // An inactive clock has no timer, so it does not move.
  act(() => {
    vi.advanceTimersByTime(10 * 60_000)
  })
  expect(result.current).toBe(mounted)
  rerender({ active: true })
  expect(result.current).toBe(mounted + 10 * 60_000)
})

it('keeps the interval while active, and stops when inactive', () => {
  const { result, rerender } = renderHook(({ active }) => useNow(1_000, active), { initialProps: { active: true } })
  const start = result.current
  act(() => {
    vi.advanceTimersByTime(3_000)
  })
  expect(result.current).toBe(start + 3_000)
  rerender({ active: false })
  const stopped = result.current
  act(() => {
    vi.advanceTimersByTime(5_000)
  })
  expect(result.current).toBe(stopped)
})
