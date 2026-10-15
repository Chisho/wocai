import { useRef, useState, type KeyboardEvent } from 'react'
import { PanelLeftOpen } from 'lucide-react'

import { nextIndex } from '../design/roving'
import { useShellStore } from '../store/shellStore'
import { PALETTE_ITEMS, startPaletteDrag, usePaletteActions } from './paletteItems'

/**
 * The Palette, collapsed (Palette.md): a capsule in the canvas's top-left
 * corner — "Expand palette", a separator, then one icon for each object in
 * its type colour, its name and hint as the tooltip and the name. One
 * toolbar: one Tab stop, the arrow keys move. Drag an icon onto the canvas
 * or onto an agent, as from the panel; Enter adds the object (R21).
 */
export function PaletteCapsule({ projectId }: { projectId: string }) {
  const setPaletteMode = useShellStore((s) => s.setPaletteMode)
  const { activate, reasonFor, inputRef, onFiles } = usePaletteActions(projectId)
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  const [focusAt, setFocusAt] = useState(0)

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const next = nextIndex(event.key, focusAt, PALETTE_ITEMS.length + 1)
    if (next === null) return
    event.preventDefault()
    setFocusAt(next)
    buttons.current[next]?.focus()
  }

  return (
    <div className="palette-capsule" role="toolbar" aria-label="Palette" onKeyDown={onKeyDown}>
      <button
        ref={(element) => {
          buttons.current[0] = element
        }}
        type="button"
        className="wc-icon-btn"
        aria-label="Expand palette"
        title="Expand palette"
        tabIndex={focusAt === 0 ? 0 : -1}
        onFocus={() => setFocusAt(0)}
        onClick={() => setPaletteMode('expanded')}
      >
        <PanelLeftOpen aria-hidden="true" />
      </button>
      <span className="palette-capsule-sep" aria-hidden="true" />
      {PALETTE_ITEMS.map((item, position) => {
        const index = position + 1
        const reason = reasonFor(item.kind)
        const tip = `${item.label}: ${item.hint}${reason ? ` ${reason}` : ''}`
        const Icon = item.icon
        return (
          <button
            key={item.kind}
            ref={(element) => {
              buttons.current[index] = element
            }}
            type="button"
            className="wc-icon-btn"
            data-kind={item.kind}
            data-testid={`palette-${item.kind}`}
            draggable={item.draggable}
            onDragStart={item.draggable ? (event) => startPaletteDrag(event, item.kind) : undefined}
            aria-label={tip}
            title={tip}
            aria-disabled={reason ? 'true' : undefined}
            tabIndex={focusAt === index ? 0 : -1}
            onFocus={() => setFocusAt(index)}
            onClick={() => activate(item.kind)}
          >
            <Icon className={`palette-icon-${item.kind}`} aria-hidden="true" />
          </button>
        )
      })}
      <input ref={inputRef} type="file" multiple hidden data-testid="palette-files" onChange={onFiles} />
    </div>
  )
}
