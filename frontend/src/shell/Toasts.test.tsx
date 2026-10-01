import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { useToastStore } from '../store/toastStore'
import { Toasts } from './Toasts'

beforeEach(() => useToastStore.getState().reset())
afterEach(cleanup)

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
})
