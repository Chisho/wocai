import { useState } from 'react'
import { ChevronDown, ChevronRight, Folder } from 'lucide-react'

import { SCOPE_LABELS, scopeRoots } from './fileScopes'
import { useFolderListing } from './useFolderListing'

/**
 * The folder tree on the left of the Files panel (FileManager.md): the
 * Inputs scope, a separator, the Workflow scope. A folder shows its
 * sub-folders when it is open, or when the current folder is in it.
 */
export function FileTree({
  projectId,
  folder,
  onOpenFolder,
}: {
  projectId: string
  folder: string
  onOpenFolder: (folder: string) => void
}) {
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set(['files', 'agents']))
  const toggle = (path: string) =>
    setOpen((current) => {
      const next = new Set(current)
      if (next.has(path)) next.delete(path)
      else next.add(path)
      return next
    })
  const isOpen = (path: string) => open.has(path) || folder.startsWith(`${path}/`)
  const node = (path: string) => (
    <TreeNode
      key={path}
      projectId={projectId}
      path={path}
      depth={0}
      current={folder}
      isOpen={isOpen}
      onToggle={toggle}
      onOpenFolder={onOpenFolder}
    />
  )
  return (
    <nav className="wc-files-tree" aria-label="Folders">
      <div className="wc-tree-label">{SCOPE_LABELS.inputs}</div>
      <ul>{scopeRoots.inputs.map(node)}</ul>
      <div className="wc-tree-sep" role="separator" />
      <div className="wc-tree-label">{SCOPE_LABELS.workflow}</div>
      <ul>{scopeRoots.workflow.map(node)}</ul>
    </nav>
  )
}

interface TreeProps {
  projectId: string
  path: string
  depth: number
  current: string
  isOpen: (path: string) => boolean
  onToggle: (path: string) => void
  onOpenFolder: (folder: string) => void
}

function TreeNode(props: TreeProps) {
  const { path, depth, current, isOpen, onToggle, onOpenFolder } = props
  const expanded = isOpen(path)
  const name = path.slice(path.lastIndexOf('/') + 1)
  const Chevron = expanded ? ChevronDown : ChevronRight
  return (
    <li>
      <div className="wc-list-row wc-tree-row" aria-current={current === path ? 'true' : undefined} style={{ paddingLeft: 4 + depth * 12 }}>
        <button
          type="button"
          className="wc-tree-toggle"
          aria-expanded={expanded}
          aria-label={`${expanded ? 'Close' : 'Open'} the folder ${name}`}
          title={`${expanded ? 'Close' : 'Open'} the folder ${name}`}
          onClick={() => onToggle(path)}
        >
          <Chevron className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
        </button>
        <button type="button" className="wc-tree-name" title={path} onClick={() => onOpenFolder(path)}>
          <Folder className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
          <span>{name}</span>
        </button>
      </div>
      {expanded && <TreeChildren {...props} />}
    </li>
  )
}

function TreeChildren(props: TreeProps) {
  const { listing } = useFolderListing(props.projectId, props.path)
  const folders = listing?.entries.filter((entry) => entry.kind === 'dir') ?? []
  if (folders.length === 0) return null
  return (
    <ul>
      {folders.map((entry) => (
        <TreeNode key={entry.path} {...props} path={entry.path} depth={props.depth + 1} />
      ))}
    </ul>
  )
}
