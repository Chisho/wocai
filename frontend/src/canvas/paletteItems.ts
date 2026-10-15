import { useCallback, useRef, type ChangeEvent, type DragEvent } from 'react'
import { Bot, FileCode, FileInput, Layers, type LucideIcon } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { MutationResponse, NodeView, XY } from '../api/types'
import { filesToUploads } from '../files/transfer'
import { useCanvasStore } from '../store/canvasStore'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'

export type PaletteKind = 'input' | 'agent' | 'stage' | 'script'

export interface PaletteItem {
  kind: PaletteKind
  label: string
  hint: string
  icon: LucideIcon
  draggable: boolean
}

/**
 * The objects a user adds by hand (SPEC §2, Palette.md), in the palette's
 * order, for both modes of the Palette. Input is not draggable: files come
 * from the computer (a drop on the canvas, or the file picker). A Workflow
 * is never a node (D1) and an Output never comes from the canvas (D2), so
 * neither is here.
 */
export const PALETTE_ITEMS: readonly PaletteItem[] = [
  { kind: 'input', label: 'Input', hint: 'Drop files on the canvas, or click to choose files.', icon: FileInput, draggable: false },
  { kind: 'agent', label: 'Agent', hint: 'Drag onto empty canvas.', icon: Bot, draggable: true },
  { kind: 'stage', label: 'Stage', hint: 'Drag onto an Agent node.', icon: Layers, draggable: true },
  { kind: 'script', label: 'Script', hint: 'Drag onto an Agent node.', icon: FileCode, draggable: true },
]

/** A Script added to an Agent goes this far from the agent's position: a
 *  node made exactly on top of another cannot be wired before it is moved. */
export const CHILD_OFFSET: XY = { x: 200, y: 60 }

export function startPaletteDrag(event: DragEvent<HTMLElement>, kind: PaletteKind): void {
  event.dataTransfer.setData('application/wocai-object', kind)
  // A second entry with no value: `getData` is unreadable during `dragover`
  // in every major browser (only `.types` is), so a drop target that must
  // know which object hovers it (a stage row wants a Script) reads this.
  event.dataTransfer.setData(`application/wocai-object-kind:${kind}`, '')
  event.dataTransfer.effectAllowed = 'copy'
}

/** The selected node when it is an agent, else null. */
export function selectedAgentOf(state: { nodes: NodeView[]; selectedNodeId: string | null }): NodeView | null {
  const node = state.nodes.find((candidate) => candidate.id === state.selectedNodeId)
  return node?.type === 'agent' ? node : null
}

/** Why Enter cannot add `kind` now, or null when it can (R21). */
export function reasonFor(kind: PaletteKind, agent: NodeView | null): string | null {
  if ((kind === 'stage' || kind === 'script') && agent === null) {
    return 'To add it with Enter, select an agent first. You can also drag it onto an agent.'
  }
  return null
}

/**
 * Enter (or a click) on a Palette object (R21): Agent at the canvas center;
 * Stage and Script to the selected agent; Input opens the file picker and
 * imports the files with Input nodes at the canvas center. Every add goes
 * through the same routes as a drop on the canvas.
 */
export function usePaletteActions(projectId: string) {
  const agent = useCanvasStore(selectedAgentOf)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const inputRef = useRef<HTMLInputElement>(null)

  const submit = useCallback(
    (promise: Promise<MutationResponse>) => {
      promise
        .then((res) => replaceFromServer(res.project))
        .catch((failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }))
    },
    [replaceFromServer, pushToast],
  )

  const center = (): XY => useShellStore.getState().canvasCenter?.() ?? { x: 0, y: 0 }

  const activate = (kind: PaletteKind) => {
    if (reasonFor(kind, agent)) return
    if (kind === 'input') {
      inputRef.current?.click()
      return
    }
    const name = window.prompt(`${PALETTE_ITEMS.find((item) => item.kind === kind)?.label} name:`)
    if (!name) return
    if (kind === 'agent') submit(api.createAgent(projectId, name, center()))
    if (kind === 'stage' && agent) submit(api.createStage(projectId, agent.path.split('/')[1], name))
    if (kind === 'script' && agent) {
      const at = { x: (agent.position?.x ?? 0) + CHILD_OFFSET.x, y: (agent.position?.y ?? 0) + CHILD_OFFSET.y }
      submit(api.createScript(projectId, `${agent.path}/workspace`, name, at))
    }
  }

  const onFiles = (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files ?? [])
    event.target.value = ''
    if (files.length > 0) submit(api.importFiles(projectId, filesToUploads(files), { place: center() }))
  }

  return { activate, reasonFor: (kind: PaletteKind) => reasonFor(kind, agent), inputRef, onFiles }
}
