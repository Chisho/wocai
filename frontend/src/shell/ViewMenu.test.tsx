import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { createRef } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { PanelId } from './layout.ts'
import type { LayoutHandle } from './Layout.tsx'
import { ViewMenu } from './ViewMenu'

afterEach(cleanup)

function renderMenu(open: PanelId[] = ['inspector', 'assistant', 'files', 'console', 'runs', 'environment', 'history']) {
  const layout = createRef<LayoutHandle>()
  const handle: LayoutHandle = {
    openPanel: vi.fn(),
    togglePanel: vi.fn(),
    isOpen: (id) => open.includes(id),
    resetLayout: vi.fn(async () => {}),
  }
  ;(layout as { current: LayoutHandle | null }).current = handle
  render(
    <>
      <ViewMenu layout={layout} />
      <p>outside</p>
    </>,
  )
  return { handle, button: screen.getByRole('button', { name: 'View' }) }
}

describe('ViewMenu', () => {
  it('lists every panel with a check for the open ones, then Reset layout', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    const items = screen.getAllByRole('menuitemcheckbox')
    expect(items.map((item) => [item.textContent, item.getAttribute('aria-checked')])).toEqual([
      ['Palette', 'false'],
      ['Inspector', 'true'],
      ['Assistant', 'true'],
      ['Files', 'true'],
      ['Console', 'true'],
      ['Runs', 'true'],
      ['Environment', 'true'],
      ['History', 'true'],
    ])
    expect(screen.getByRole('menuitem', { name: 'Reset layout' })).toBeTruthy()
    expect(document.activeElement).toBe(items[0])
  })

  it('choosing a panel toggles it, closes the menu and gives focus back to View', () => {
    const { handle, button } = renderMenu()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'History' }))
    expect(handle.togglePanel).toHaveBeenCalledWith('history')
    expect(screen.queryByRole('menu')).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('Reset layout resets the layout', () => {
    const { handle, button } = renderMenu()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Reset layout' }))
    expect(handle.resetLayout).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('menu')).toBeNull()
  })

  it('moves between items with the arrow keys, wrapping at both ends', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    const menu = screen.getByRole('menu')
    fireEvent.keyDown(menu, { key: 'ArrowUp' })
    expect(document.activeElement).toBe(screen.getByRole('menuitem', { name: 'Reset layout' }))
    fireEvent.keyDown(menu, { key: 'ArrowDown' })
    expect(document.activeElement).toBe(screen.getByRole('menuitemcheckbox', { name: 'Palette' }))
    fireEvent.keyDown(menu, { key: 'End' })
    expect(document.activeElement).toBe(screen.getByRole('menuitem', { name: 'Reset layout' }))
  })

  it('closes on Escape and gives focus back to View', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    expect(screen.queryByRole('menu')).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('closes on a press outside it, and stays open on a press inside', () => {
    const { button } = renderMenu()
    fireEvent.click(button)
    fireEvent.pointerDown(screen.getByRole('menuitemcheckbox', { name: 'Runs' }))
    expect(screen.getByRole('menu')).toBeTruthy()
    fireEvent.pointerDown(screen.getByText('outside'))
    expect(screen.queryByRole('menu')).toBeNull()
  })
})
