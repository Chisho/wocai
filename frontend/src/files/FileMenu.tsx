import { useCallback, useEffect, useRef, type ReactNode } from 'react'
import { ArrowUpRight, Crosshair, ExternalLink, FolderOpen, Pencil, PackagePlus, Trash2 } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { MutationResponse } from '../api/types'
import { parseRunPath } from '../runPath'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { focusFirstItem, onMenuKeyDown, useDismiss } from '../ui/menu'
import { vscodeUrl } from '../vscode'
import { splitPath } from '../windows/paths'
import { useOpenWindow } from '../windows/useOpenWindow'
import { fileNodeFor, nodeForPath } from './canvasLinks'
import { canImportInto, isRecord } from './fileScopes'
import { useFilesStore } from './filesStore'

export interface MenuTarget {
  path: string
  kind: 'file' | 'dir'
  /** Where the menu opens, in window coordinates. */
  x: number
  y: number
}

const RECORD = 'The files of a run are records. Delete the run in the Runs panel.'
const FOLDER = 'You cannot rename or delete a folder here.'
const RENAME_SCOPE = 'A file can be renamed only in files/, or in the workspace or workflow folder of an agent.'
const RENAME_RULES = 'The rules.md of a stage has a fixed name.'
const DELETE_AGENT_FILE = 'The agent.json and the soul.md of an agent cannot be deleted here. Delete the agent instead.'
const DELETE_RULES = 'The rules.md of a stage cannot be deleted here. Delete the stage instead.'
const DELETE_ENVIRONMENT = 'The Environment panel manages the files of the environment.'
const MENU_WIDTH = 240
const MENU_HEIGHT = 260

/** The `rules.md` of a stage: `agents/<a>/workflow/<stage>/rules.md`. */
function isStageRules(path: string): boolean {
  const parts = path.split('/')
  return parts.length === 5 && parts[0] === 'agents' && parts[2] === 'workflow' && parts[4] === 'rules.md'
}

/** `agents/<a>/agent.json` and `agents/<a>/soul.md`: the agent's own files. */
function isAgentFile(path: string): boolean {
  const parts = path.split('/')
  return parts.length === 3 && parts[0] === 'agents' && (parts[2] === 'agent.json' || parts[2] === 'soul.md')
}

/** Why Delete is off for a file with a fixed name, or null. */
function deleteBlockReason(path: string): string | null {
  if (isAgentFile(path)) return DELETE_AGENT_FILE
  if (isStageRules(path)) return DELETE_RULES
  if (path.startsWith('environment/')) return DELETE_ENVIRONMENT
  return null
}

/**
 * The menu of one file or folder in the Files panel (FileManager.md):
 * Open, Open in VS Code, Show on canvas, Rename, Promote to output
 * template, Delete. Each edit goes through the API, and a user's edit is
 * undoable (one history entry each).
 */
export function FileMenu({
  projectId,
  target,
  onClose,
  onDeleted,
}: {
  projectId: string
  target: MenuTarget
  /** `true` when focus must go back to the item that opened the menu. */
  onClose: (restoreFocus: boolean) => void
  /** The server deleted the file: the panel moves the focus off its tile. */
  onDeleted: (path: string) => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const nodes = useCanvasStore((s) => s.nodes)
  const notDeclared = useCanvasStore((s) => s.notDeclared)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const revealNode = useCanvasStore((s) => s.revealNode)
  const runtime = useAppStore((s) => s.runtime)
  const pushToast = useToastStore((s) => s.push)
  const openFolder = useFilesStore((s) => s.openFolder)
  const openWindow = useOpenWindow()
  const dismiss = useCallback(() => onClose(false), [onClose])
  useDismiss(ref, true, dismiss)
  useEffect(() => focusFirstItem(ref.current), [])

  const { path, kind } = target
  const { folder, name } = splitPath(path)
  const record = isRecord(path)
  const node = kind === 'file' ? nodeForPath(nodes, path) : undefined
  const fileNode = kind === 'file' ? fileNodeFor(nodes, path) : undefined
  const run = parseRunPath(path)
  const promotable = kind === 'file' && run !== null && run.rest.length > 0 && notDeclared.includes(path)
  const editBlocked = kind === 'dir' ? FOLDER : record ? RECORD : null
  const deleteBlocked = editBlocked ?? deleteBlockReason(path)
  const renameBlocked = editBlocked ?? (isStageRules(path) ? RENAME_RULES : canImportInto(folder) ? null : RENAME_SCOPE)
  const vscode = runtime?.container_name
    ? vscodeUrl({ containerName: runtime.container_name, projectsRoot: runtime.projects_root }, projectId, path, kind === 'dir' ? 'folder' : 'file')
    : null

  const submit = (call: Promise<MutationResponse>, onDone?: () => void) => {
    onClose(false)
    call
      .then((res) => {
        replaceFromServer(res.project)
        onDone?.()
      })
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  const open = () => {
    onClose(false)
    if (kind === 'dir') openFolder(path)
    else openWindow(path)
  }

  const rename = () => {
    const next = window.prompt(`New name for ${name}:`, name)?.trim()
    if (!next || next === name) return
    if (next.includes('/')) {
      pushToast({ kind: 'error', message: 'A name cannot hold "/".' })
      return
    }
    submit(api.moveFile(projectId, path, folder ? `${folder}/${next}` : next))
  }

  // A file that a node shows goes with its node, in one history entry (D5).
  const remove = () => {
    const question = fileNode
      ? `Delete ${name}? Its ${fileNode.type === 'input' ? 'Input' : 'Script'} node goes too. You can undo this.`
      : `Delete ${name}? You can undo this.`
    if (!window.confirm(question)) return
    submit(fileNode ? api.removeNode(projectId, fileNode.id, true) : api.deleteFile(projectId, path), () => onDeleted(path))
  }

  const promote = () => {
    if (!run) return
    submit(api.updateAgentSettings(projectId, run.agent, { append_output: { name: run.rest.join('/'), description: '', pin: null } }))
  }

  const show = () => {
    if (!node) return
    onClose(false)
    revealNode(node.id)
  }

  const left = Math.max(0, Math.min(target.x, window.innerWidth - MENU_WIDTH))
  const top = Math.max(0, Math.min(target.y, window.innerHeight - MENU_HEIGHT))

  return (
    <div
      ref={ref}
      className="wc-menu wc-float wc-file-menu"
      role="menu"
      aria-label={`Actions for ${name}`}
      style={{ left, top }}
      onKeyDown={(event) => onMenuKeyDown(event, ref.current, onClose)}
    >
      <Item icon={<FolderOpen className="wc-icon" aria-hidden="true" strokeWidth={1.5} />} label="Open" onSelect={open} />
      {vscode ? (
        <a className="wc-menu-item" role="menuitem" href={vscode} onClick={() => onClose(false)}>
          <ExternalLink className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
          Open in VS Code
        </a>
      ) : (
        <Item
          icon={<ExternalLink className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
          label="Open in VS Code"
          disabled="Open in VS Code needs the app to run in Docker"
          onSelect={() => undefined}
        />
      )}
      {kind === 'file' && (
        <Item
          icon={<Crosshair className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
          label="Show on canvas"
          disabled={node ? null : 'No node shows this file.'}
          onSelect={show}
        />
      )}
      <Item
        icon={<Pencil className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
        label="Rename…"
        disabled={renameBlocked}
        onSelect={rename}
      />
      {promotable && (
        <Item
          icon={<PackagePlus className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
          label="Promote to output template"
          onSelect={promote}
        />
      )}
      <div className="wc-menu-sep" role="separator" />
      <Item
        icon={<Trash2 className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
        label="Delete"
        danger
        disabled={deleteBlocked}
        onSelect={remove}
      />
      {record && kind === 'file' && (
        <p className="wc-menu-label">
          <ArrowUpRight className="wc-icon sm" aria-hidden="true" strokeWidth={1.5} /> Opens read-only
        </p>
      )}
    </div>
  )
}

function Item({
  icon,
  label,
  disabled = null,
  danger = false,
  onSelect,
}: {
  icon: ReactNode
  label: string
  /** The reason the item is disabled, as its tooltip; null when it works. */
  disabled?: string | null
  danger?: boolean
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      role="menuitem"
      className={`wc-menu-item${danger ? ' danger' : ''}`}
      aria-disabled={disabled ? 'true' : undefined}
      title={disabled ?? undefined}
      onClick={() => {
        if (!disabled) onSelect()
      }}
    >
      {icon}
      {label}
    </button>
  )
}
