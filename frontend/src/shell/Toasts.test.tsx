import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { TOAST_AUTO_DISMISS_MS, useToastStore } from '../store/toastStore'
import { Toasts } from './Toasts'

beforeEach(() => useToastStore.getState().reset())
afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

describe('Toasts (Toast.md)', () => {
  it('renders an error as a floating .wc-toast with role alert, and an info as role status', () => {
    render(<Toasts />)
    act(() => {
      useToastStore.getState().push({ kind: 'error', message: 'The save failed.' })
      useToastStore.getState().push({ kind: 'info', message: 'Imported 1 file into files/.' })
    })
    const error = screen.getByRole('alert')
    expect(error.className).toMatch(/\bwc-toast\b/)
    expect(error.className).toMatch(/\bwc-float\b/)
    expect(error.className).toMatch(/\berror\b/)
    expect(error.textContent).toContain('The save failed.')
    expect(screen.getByRole('status').textContent).toContain('Imported 1 file into files/.')
  })

  it('dismisses a toast with its button', () => {
    render(<Toasts />)
    act(() => useToastStore.getState().push({ kind: 'info', message: 'Done.' }))
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
    expect(screen.queryByText('Done.')).toBeNull()
  })

  it('stops the timer of a toast while the pointer is over it', () => {
    vi.useFakeTimers()
    render(<Toasts />)
    act(() => useToastStore.getState().push({ kind: 'info', message: 'Done.' }))
    const toast = screen.getByRole('status')
    fireEvent.pointerEnter(toast)
    act(() => {
      vi.advanceTimersByTime(TOAST_AUTO_DISMISS_MS * 2)
    })
    expect(screen.getByText('Done.')).toBeTruthy()
    fireEvent.pointerLeave(toast)
    act(() => {
      vi.advanceTimersByTime(TOAST_AUTO_DISMISS_MS)
    })
    expect(screen.queryByText('Done.')).toBeNull()
  })
})
