import { useEffect, useRef, useState, type KeyboardEvent, type RefObject } from 'react'

import { PANEL_IDS, PANEL_LABELS } from './layout.ts'
import type { LayoutHandle } from './Layout.tsx'

/**
 * The header menu naming every panel the shell knows (D7). The canvas is
 * never listed — it is locked at the centre and cannot be closed, so there
 * is nothing to "reopen" for it. Choosing an already-open panel simply
 * focuses it; choosing a closed one reopens it in its default position.
 *
 * Keyboard (WAI-ARIA menu button): opening moves focus to the first item,
 * the arrow keys, Home and End move between items, Escape closes and hands
 * focus back to the button. A press anywhere outside closes it too.
 */
export function ViewMenu({ layout }: { layout: RefObject<LayoutHandle | null> }) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const listRef = useRef<HTMLUListElement>(null)

  useEffect(() => {
    if (!open) return
    listRef.current?.querySelector('button')?.focus()
    const onPointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [open])

  const onMenuKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    const items = Array.from(listRef.current?.querySelectorAll('button') ?? [])
    const at = items.indexOf(document.activeElement as HTMLButtonElement)
    const moveTo = (index: number) => items[(index + items.length) % items.length]?.focus()
    switch (event.key) {
      case 'Escape':
        setOpen(false)
        buttonRef.current?.focus()
        break
      case 'ArrowDown':
        moveTo(at + 1)
        break
      case 'ArrowUp':
        moveTo(at - 1)
        break
      case 'Home':
        moveTo(0)
        break
      case 'End':
        moveTo(items.length - 1)
        break
      case 'Tab':
        // Focus leaves the menu the normal way; the menu goes with it.
        setOpen(false)
        return
      default:
        return
    }
    event.preventDefault()
  }

  return (
    <div className="view-menu" ref={rootRef}>
      <button
        type="button"
        ref={buttonRef}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        View
      </button>
      {open && (
        <ul className="view-menu-list" role="menu" aria-label="Panels" ref={listRef} onKeyDown={onMenuKeyDown}>
          {PANEL_IDS.map((id) => (
            <li key={id} role="none">
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  layout.current?.openPanel(id)
                  setOpen(false)
                  // The item is about to unmount: focus goes back to the
                  // button (WAI-ARIA menu button), not to <body>.
                  buttonRef.current?.focus()
                }}
              >
                {PANEL_LABELS[id]}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
