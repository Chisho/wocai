import { useEffect, useRef, useState, type KeyboardEvent, type RefObject } from 'react'
import { Check, PanelsTopLeft } from 'lucide-react'

import { PANEL_IDS, PANEL_LABELS, type PanelId } from './layout.ts'
import type { LayoutHandle } from './Layout.tsx'

/**
 * The toolbar's View menu (Menu.md): every panel with a check when it is
 * open — choosing one closes or opens it; the Palette's check means
 * "expanded" — then "Reset layout". The canvas is not listed: it is the
 * fixed centre card.
 *
 * Keyboard (WAI-ARIA menu button): opening moves focus to the first item;
 * the arrow keys, Home and End move; Escape closes and gives focus back to
 * the button. A press outside closes it too.
 */
export function ViewMenu({ layout }: { layout: RefObject<LayoutHandle | null> }) {
  const [open, setOpen] = useState(false)
  // Which panels are open, read when the menu opens.
  const [shown, setShown] = useState<ReadonlySet<PanelId>>(new Set())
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

  const toggleMenu = () => {
    if (!open) setShown(new Set(PANEL_IDS.filter((id) => layout.current?.isOpen(id))))
    setOpen(!open)
  }

  // The item is about to unmount: focus goes back to the button, not to <body>.
  const choose = (action: () => void) => {
    action()
    setOpen(false)
    buttonRef.current?.focus()
  }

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
        className="wc-icon-btn"
        aria-label="View"
        title="View: show or hide panels"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={toggleMenu}
      >
        <PanelsTopLeft aria-hidden="true" />
      </button>
      {open && (
        <ul className="wc-menu wc-float" role="menu" aria-label="Panels" ref={listRef} onKeyDown={onMenuKeyDown}>
          {PANEL_IDS.map((id) => (
            <li key={id} role="none">
              <button
                type="button"
                role="menuitemcheckbox"
                aria-checked={shown.has(id)}
                className="wc-menu-item"
                onClick={() => choose(() => layout.current?.togglePanel(id))}
              >
                {shown.has(id) ? <Check className="wc-check" aria-hidden="true" /> : <span className="wc-check" aria-hidden="true" />}
                {PANEL_LABELS[id]}
              </button>
            </li>
          ))}
          <li role="separator" className="wc-menu-sep" />
          <li role="none">
            <button
              type="button"
              role="menuitem"
              className="wc-menu-item"
              onClick={() => choose(() => void layout.current?.resetLayout())}
            >
              <span className="wc-check" aria-hidden="true" />
              Reset layout
            </button>
          </li>
        </ul>
      )}
    </div>
  )
}
