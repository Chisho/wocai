import type { DragEvent } from 'react'

import type { NodeType } from '../api/types'

interface PaletteItem {
  type: NodeType
  label: string
  hint: string
  draggable: boolean
}

// Agent, Stage and Script have a drop-time creation call; an Input's only
// creation path in v1 is dropping real files from the host OS onto the
// canvas (Task 15), so it stays visible for legibility but is not draggable
// here. A Workflow is never a node of its own (D1) and an Output is never
// created from the canvas (D2): the output template is edited through the
// agent's settings (the inspector's minimal list editor today, TASK-054's
// `OutputsEditor` later) — so neither appears in this palette at all.
const ITEMS: PaletteItem[] = [
  { type: 'input', label: 'Input', hint: "Drop files from your computer onto the canvas — that's what creates an Input.", draggable: false },
  { type: 'agent', label: 'Agent', hint: 'Drag onto empty canvas.', draggable: true },
  { type: 'stage', label: 'Stage', hint: 'Drag onto an Agent node.', draggable: true },
  { type: 'script', label: 'Script', hint: 'Drag onto an Agent node.', draggable: true },
]

export function Palette() {
  const onDragStart = (event: DragEvent<HTMLLIElement>, type: NodeType) => {
    event.dataTransfer.setData('application/wocai-object', type)
    // A second, kind-specific entry with no value of its own: `getData` is
    // unreadable during `dragover` in every major browser (only `.types`,
    // the list of MIME type names, is), so a drop target that needs to know
    // *which* object is hovering it — a stage row wants a Script, nothing
    // else — before the actual drop has nothing else to check against.
    event.dataTransfer.setData(`application/wocai-object-kind:${type}`, '')
    event.dataTransfer.effectAllowed = 'copy'
  }

  return (
    <aside className="palette">
      <h2>Objects</h2>
      <ul className="palette-list">
        {ITEMS.map((item) => (
          <li
            key={item.type}
            data-testid={`palette-${item.type}`}
            draggable={item.draggable}
            onDragStart={item.draggable ? (event) => onDragStart(event, item.type) : undefined}
            title={item.hint}
            className={`palette-item palette-item-${item.type}${item.draggable ? '' : ' palette-item-disabled'}`}
          >
            <span className="palette-item-label">{item.label}</span>
            <span className="palette-item-hint">{item.hint}</span>
          </li>
        ))}
      </ul>
    </aside>
  )
}
