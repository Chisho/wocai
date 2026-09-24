import { useState, type RefObject } from 'react'

import { PANEL_IDS, PANEL_LABELS } from './layout.ts'
import type { LayoutHandle } from './Layout.tsx'

/**
 * The header menu naming every panel the shell knows (D7). The canvas is
 * never listed — it is locked at the centre and cannot be closed, so there
 * is nothing to "reopen" for it. Choosing an already-open panel simply
 * focuses it; choosing a closed one reopens it in its default position.
 */
export function ViewMenu({ layout }: { layout: RefObject<LayoutHandle | null> }) {
  const [open, setOpen] = useState(false)

  return (
    <div className="view-menu">
      <button type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        View
      </button>
      {open && (
        <ul className="view-menu-list" role="menu">
          {PANEL_IDS.map((id) => (
            <li key={id} role="none">
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  layout.current?.openPanel(id)
                  setOpen(false)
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
