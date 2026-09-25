import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { createRef } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { LayoutHandle } from './Layout.tsx'
import { ViewMenu } from './ViewMenu'

afterEach(cleanup)

function renderMenu() {
  const layout = createRef<LayoutHandle>()
  const openPanel = vi.fn()
  ;(layout as { current: LayoutHandle | null }).current = { openPanel }
  render(
    <>
      <ViewMenu layout={layout} />
      <p>outside</p>
    </>,
  )
  return { openPanel, button: screen.getByRole('button', { name: 'View' }) }
}

describe('ViewMenu', () => {
  it('opens with focus on the first item, and choosing an item opens that panel and closes the menu', () => {
    const { openPanel, button } = renderMenu()
    fireEvent.click(button)
    expect(document.activeElement).toBe(screen.getByRole('menuitem', { name: 'Palette' }))

    fireEvent.click(screen.getByRole('menuitem', { name: 'History' }))
    expect(openPanel).toHaveBeenCalledWith('history')
    expect(screen.queryByRole('menu')).toBeNull()
    // Focus does not fall to <body> with the item that held it.
    expect(document.activeElement).toBe(button)
  })

  it('moves between items with the arrow keys, wrapping at both ends', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    const menu = screen.getByRole('menu')

    fireEvent.keyDown(menu, { key: 'ArrowUp' })
    expect(document.activeElement).toBe(screen.getByRole('menuitem', { name: 'History' }))
    fireEvent.keyDown(menu, { key: 'ArrowDown' })
    expect(document.activeElement).toBe(screen.getByRole('menuitem', { name: 'Palette' }))
    fireEvent.keyDown(menu, { key: 'End' })
    expect(document.activeElement).toBe(screen.getByRole('menuitem', { name: 'History' }))
  })

  it('closes on Escape and gives focus back to the View button', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    expect(screen.queryByRole('menu')).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('closes on a press outside it, and stays open on a press inside', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    fireEvent.pointerDown(screen.getByRole('menuitem', { name: 'Runs' }))
    expect(screen.getByRole('menu')).toBeTruthy()

    fireEvent.pointerDown(screen.getByText('outside'))
    expect(screen.queryByRole('menu')).toBeNull()
  })
})
