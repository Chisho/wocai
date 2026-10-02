import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { TOAST_AUTO_DISMISS_MS, TOAST_LIMIT, useToastStore } from './toastStore'

beforeEach(() => {
  vi.useFakeTimers()
  useToastStore.getState().reset()
})

afterEach(() => vi.useRealTimers())

describe('toastStore', () => {
  it('pushes a toast with the given kind and message', () => {
    useToastStore.getState().push({ kind: 'error', message: 'could not save' })
    expect(useToastStore.getState().toasts).toMatchObject([{ kind: 'error', message: 'could not save' }])
  })

  it('gives every toast a distinct id', () => {
    useToastStore.getState().push({ kind: 'error', message: 'a' })
    useToastStore.getState().push({ kind: 'info', message: 'b' })
    const [first, second] = useToastStore.getState().toasts
    expect(first.id).not.toBe(second.id)
  })

  it('dismisses a named toast, leaving the others', () => {
    useToastStore.getState().push({ kind: 'error', message: 'a' })
    useToastStore.getState().push({ kind: 'error', message: 'b' })
    const [first, second] = useToastStore.getState().toasts
    useToastStore.getState().dismiss(first.id)
    expect(useToastStore.getState().toasts).toEqual([second])
  })

  it('auto-dismisses after the timeout', () => {
    useToastStore.getState().push({ kind: 'info', message: 'a' })
    expect(useToastStore.getState().toasts).toHaveLength(1)
    vi.advanceTimersByTime(TOAST_AUTO_DISMISS_MS)
    expect(useToastStore.getState().toasts).toHaveLength(0)
  })

  it('keeps an error until it is closed', () => {
    useToastStore.getState().push({ kind: 'error', message: 'a' })
    vi.advanceTimersByTime(TOAST_AUTO_DISMISS_MS * 10)
    expect(useToastStore.getState().toasts).toHaveLength(1)
    const [{ id }] = useToastStore.getState().toasts
    useToastStore.getState().hold(id)
    useToastStore.getState().release(id)
    vi.advanceTimersByTime(TOAST_AUTO_DISMISS_MS * 10)
    expect(useToastStore.getState().toasts).toHaveLength(1)
  })

  it('stops the timer while the pointer is over the toast and starts it again after', () => {
    useToastStore.getState().push({ kind: 'info', message: 'a' })
    const [{ id }] = useToastStore.getState().toasts
    vi.advanceTimersByTime(TOAST_AUTO_DISMISS_MS - 1)
    useToastStore.getState().hold(id)
    vi.advanceTimersByTime(TOAST_AUTO_DISMISS_MS * 10)
    expect(useToastStore.getState().toasts).toHaveLength(1)
    useToastStore.getState().release(id)
    vi.advanceTimersByTime(TOAST_AUTO_DISMISS_MS - 1)
    expect(useToastStore.getState().toasts).toHaveLength(1)
    vi.advanceTimersByTime(1)
    expect(useToastStore.getState().toasts).toHaveLength(0)
  })

  it('dismissing an id twice (a manual click after the timer already fired) is a no-op', () => {
    useToastStore.getState().push({ kind: 'info', message: 'a' })
    const [{ id }] = useToastStore.getState().toasts
    vi.advanceTimersByTime(TOAST_AUTO_DISMISS_MS)
    expect(() => useToastStore.getState().dismiss(id)).not.toThrow()
    expect(useToastStore.getState().toasts).toHaveLength(0)
  })

  it('caps the visible list, dropping the oldest first', () => {
    for (let i = 0; i < TOAST_LIMIT + 2; i += 1) {
      useToastStore.getState().push({ kind: 'error', message: `m${i}` })
    }
    const messages = useToastStore.getState().toasts.map((t) => t.message)
    expect(messages).toHaveLength(TOAST_LIMIT)
    expect(messages).toEqual([`m2`, `m3`, `m4`, `m5`])
  })
})
