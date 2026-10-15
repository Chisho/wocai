import { PanelLeftClose } from 'lucide-react'

import { useShellStore } from '../store/shellStore'
import { PALETTE_ITEMS, startPaletteDrag, usePaletteActions } from './paletteItems'

/**
 * The Palette, expanded (Palette.md): the panel left of the canvas, one row
 * for each object with its icon, name and hint. Agent, Stage and Script rows
 * drag onto the canvas; Enter adds the object (R21). "Collapse palette"
 * goes back to the capsule on the canvas.
 */
export function Palette({ projectId }: { projectId: string }) {
  const setPaletteMode = useShellStore((s) => s.setPaletteMode)
  const { activate, reasonFor, inputRef, onFiles } = usePaletteActions(projectId)

  return (
    <aside className="palette" aria-label="Palette">
      <div className="palette-head">
        <span className="palette-title">Objects</span>
        <button
          type="button"
          className="wc-icon-btn"
          aria-label="Collapse palette"
          title="Collapse palette"
          onClick={() => setPaletteMode('collapsed')}
        >
          <PanelLeftClose aria-hidden="true" />
        </button>
      </div>
      <ul className="palette-list">
        {PALETTE_ITEMS.map((item) => {
          const reason = reasonFor(item.kind)
          const Icon = item.icon
          return (
            <li key={item.kind}>
              <button
                type="button"
                className="palette-row"
                data-kind={item.kind}
                data-testid={`palette-row-${item.kind}`}
                draggable={item.draggable}
                onDragStart={item.draggable ? (event) => startPaletteDrag(event, item.kind) : undefined}
                aria-disabled={reason ? 'true' : undefined}
                title={reason ?? undefined}
                onClick={() => activate(item.kind)}
              >
                <Icon className={`palette-icon-${item.kind}`} aria-hidden="true" />
                <span className="palette-row-text">
                  <span className="palette-row-label">{item.label}</span>
                  <span className="palette-row-hint">{item.hint}</span>
                </span>
              </button>
            </li>
          )
        })}
      </ul>
      <input ref={inputRef} type="file" multiple hidden data-testid="palette-row-files" onChange={onFiles} />
    </aside>
  )
}
