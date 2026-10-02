import { useEffect, type KeyboardEvent, type RefObject } from 'react'

// The keyboard of a menu (Menu.md): the arrow keys, Home and End move,
// Escape closes and gives focus back, Tab closes. An item with
// `aria-disabled="true"` keeps its tooltip and gets no focus.
const ITEM = [
  '[role="menuitem"]:not([aria-disabled="true"])',
  '[role="menuitemradio"]:not([aria-disabled="true"])',
].join(', ')

export function menuItems(menu: HTMLElement | null): HTMLElement[] {
  return Array.from(menu?.querySelectorAll<HTMLElement>(ITEM) ?? [])
}

export function focusFirstItem(menu: HTMLElement | null): void {
  menuItems(menu)[0]?.focus()
}

/**
 * `close(true)`: Escape, so the caller gives focus back to the button that
 * opened the menu. `close(false)`: Tab, and focus goes on as usual. A key
 * that this function uses does not go further, so a document listener
 * (the Esc of the Assistant panel) does not also see it.
 */
export function onMenuKeyDown(
  event: KeyboardEvent<HTMLElement>,
  menu: HTMLElement | null,
  close: (restoreFocus: boolean) => void,
): void {
  const items = menuItems(menu)
  const at = items.indexOf(document.activeElement as HTMLElement)
  const moveTo = (index: number) => items[(index + items.length) % items.length]?.focus()
  switch (event.key) {
    case 'ArrowDown':
      moveTo(at + 1)
      break
    case 'ArrowUp':
      moveTo(at < 0 ? items.length - 1 : at - 1)
      break
    case 'Home':
      moveTo(0)
      break
    case 'End':
      moveTo(items.length - 1)
      break
    case 'Escape':
      close(true)
      break
    case 'Tab':
      close(false)
      return
    default:
      return
  }
  event.preventDefault()
  event.stopPropagation()
}

/** Closes a menu or a popover when the user presses outside it. */
export function useDismiss(ref: RefObject<HTMLElement | null>, open: boolean, onDismiss: () => void): void {
  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: PointerEvent) => {
      if (!ref.current?.contains(event.target as Node)) onDismiss()
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [ref, open, onDismiss])
}
